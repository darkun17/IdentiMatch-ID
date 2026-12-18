from contextlib import contextmanager
from dataclasses import dataclass
from io import BytesIO
import base64
import math
import queue
import threading
import warnings
import cv2
import numpy as np
from PIL import Image, ImageOps, UnidentifiedImageError
from .config import ROOT, Settings


class VisionError(Exception):
    def __init__(self, code: str):
        self.code = code
        super().__init__(code)


@dataclass
class Face:
    embedding: np.ndarray
    quality: dict
    preview: str


@dataclass
class Observation:
    yaw: float
    blink_left: float
    blink_right: float
    smile: float = 0.0
    pitch_deg: float = 0.0
    roll_deg: float = 0.0
    yaw_deg: float = 0.0
    has_pose_3d: bool = False


@dataclass
class _EngineSlot:
    detector: object
    recognizer: object
    landmarker: object


def decode(data: bytes, s: Settings) -> np.ndarray:
    if not data or len(data) > s.max_image_bytes:
        raise VisionError('IMAGE_SIZE_INVALID')
    try:
        with warnings.catch_warnings():
            warnings.simplefilter('error', Image.DecompressionBombWarning)
            with Image.open(BytesIO(data)) as im:
                if im.format not in ('JPEG', 'PNG', 'WEBP') or getattr(im, 'n_frames', 1) != 1:
                    raise VisionError('IMAGE_FORMAT_INVALID')
                if im.width * im.height > s.max_image_pixels or min(im.size) < 32:
                    raise VisionError('IMAGE_SIZE_INVALID')
                transposed = ImageOps.exif_transpose(im)
                if transposed.mode in ('RGBA', 'LA') or (
                    transposed.mode == 'P' and 'transparency' in transposed.info
                ):
                    rgba = transposed.convert('RGBA')
                    bg = Image.new('RGB', rgba.size, (245, 247, 250))
                    bg.paste(rgba, mask=rgba.getchannel('A'))
                    rgb = np.asarray(bg)
                else:
                    rgb = np.asarray(transposed.convert('RGB'))
        return cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR)
    except (
        OSError,
        ValueError,
        UnidentifiedImageError,
        Image.DecompressionBombError,
        Image.DecompressionBombWarning,
    ) as exc:
        raise VisionError('IMAGE_FORMAT_INVALID') from exc


def cosine(a: np.ndarray, b: np.ndarray) -> float:
    a = a.ravel()
    b = b.ravel()
    norm = float(np.linalg.norm(a) * np.linalg.norm(b))
    if norm <= 0 or not np.isfinite(norm):
        raise VisionError('EMBEDDING_INVALID')
    score = float(np.dot(a, b) / norm)
    if not np.isfinite(score):
        raise VisionError('EMBEDDING_INVALID')
    return float(np.clip(score, -1.0, 1.0))


def jpeg_data(img: np.ndarray) -> str:
    ok, buf = cv2.imencode('.jpg', img, [cv2.IMWRITE_JPEG_QUALITY, 86])
    if not ok:
        raise VisionError('IMAGE_ENCODE_FAILED')
    return 'data:image/jpeg;base64,' + base64.b64encode(buf).decode('ascii')


def crop_preview(img: np.ndarray, x: float, y: float, fw: float, fh: float, pad: float = 0.22) -> np.ndarray:
    """Return a clean padded portrait crop for UI display without altering analysis ROIs."""
    h, w = img.shape[:2]
    px = fw * pad
    py_top = fh * (pad * 1.15)
    py_bot = fh * (pad * 0.95)
    x0 = max(0, int(round(x - px)))
    y0 = max(0, int(round(y - py_top)))
    x1 = min(w, int(round(x + fw + px)))
    y1 = min(h, int(round(y + fh + py_bot)))
    if x1 <= x0 or y1 <= y0:
        return img
    return img[y0:y1, x0:x1]


def enhance_document_exposure(img: np.ndarray, roi_brightness: float) -> np.ndarray:
    """Lift underexposed ID card portraits caused by camera auto-exposure reacting to glossy holograms.

    Applies gentle gamma lift + LAB luminance CLAHE while preserving natural colors and avoiding
    highlight clipping. Only invoked for document portraits when raw brightness is in [22, 95).
    """
    target = 128.0
    src = max(18.0, min(94.0, float(roi_brightness)))
    gamma = math.log(target / 255.0) / math.log(src / 255.0)
    gamma = max(0.42, min(0.92, gamma))
    lut = np.array([min(255, round(((i / 255.0) ** gamma) * 255.0)) for i in range(256)], dtype=np.uint8)
    lifted = cv2.LUT(img, lut)
    lab = cv2.cvtColor(lifted, cv2.COLOR_BGR2LAB)
    l_chan, a_chan, b_chan = cv2.split(lab)
    clahe = cv2.createCLAHE(clipLimit=1.8, tileGridSize=(8, 8))
    l_eq = clahe.apply(l_chan)
    return cv2.cvtColor(cv2.merge((l_eq, a_chan, b_chan)), cv2.COLOR_LAB2BGR)


def select_document_row(faces: np.ndarray, width: int, s: Settings) -> np.ndarray:
    """Conservative rule for the Ecuadorian ID layout: larger left portrait, small right ghost.

    Preserves the entire YuNet row (landmarks are required by SFace).
    Never apply this rule to live images.
    """
    if len(faces) == 1:
        return faces[0].copy()
    if len(faces) != 2:
        raise VisionError('MULTIPLE_DOCUMENT_FACES')

    rows = sorted(faces, key=lambda r: float(r[2] * r[3]), reverse=True)
    main, ghost = rows
    main_area = float(main[2] * main[3])
    ghost_area = float(ghost[2] * ghost[3])
    left = float(main[0] + main[2] / 2.0) / width
    right = float(ghost[0] + ghost[2] / 2.0) / width
    main_cy = float(main[1] + main[3] / 2.0)
    ghost_cy = float(ghost[1] + ghost[3] / 2.0)
    vertical_aligned = abs(main_cy - ghost_cy) <= max(float(main[3]), float(ghost[3])) * 0.85

    if (
        main_area > 0
        and 0 < ghost_area / main_area <= s.document_secondary_max_ratio
        and right - left >= s.document_secondary_min_separation
        and vertical_aligned
    ):
        return main.copy()
    raise VisionError('MULTIPLE_DOCUMENT_FACES')


def live_distance_reasons(fw: float, fh: float, width: int, height: int, s: Settings) -> list[str]:
    """Use the short edge for orientation-independent horizontal face scale."""
    ratio = fw / min(width, height)
    reasons = []
    if ratio < s.min_face_ratio:
        reasons.append('FACE_TOO_FAR')
    if ratio > s.max_face_ratio or fh / height > 0.90:
        reasons.append('FACE_TOO_NEAR')
    return reasons


def matrix_to_euler_deg(matrix: np.ndarray) -> tuple[float, float, float]:
    """Convert a 4x4 facial transformation matrix to (pitch_deg, yaw_deg, roll_deg)."""
    r = np.asarray(matrix, dtype=np.float64)[:3, :3]
    sy = math.sqrt(r[0, 0] * r[0, 0] + r[1, 0] * r[1, 0])
    if sy > 1e-6:
        pitch = math.degrees(math.atan2(r[2, 1], r[2, 2]))
        yaw = math.degrees(math.atan2(-r[2, 0], sy))
        roll = math.degrees(math.atan2(r[1, 0], r[0, 0]))
    else:
        pitch = math.degrees(math.atan2(-r[1, 2], r[1, 1]))
        yaw = math.degrees(math.atan2(-r[2, 0], sy))
        roll = 0.0
    return pitch, yaw, roll


class Engine:
    """Thread-safe pool of YuNet / SFace / MediaPipe instances for concurrent testers."""

    def __init__(self, s: Settings):
        self.s = s
        self.lock = threading.RLock()
        self._pool: queue.LifoQueue[_EngineSlot] = queue.LifoQueue()
        self._created = 0
        self._primary: _EngineSlot | None = None

    @property
    def detector(self):
        return self._primary.detector if self._primary else None

    @property
    def recognizer(self):
        return self._primary.recognizer if self._primary else None

    @property
    def landmarker(self):
        return self._primary.landmarker if self._primary else None

    def _create_slot(self) -> _EngineSlot:
        files = [
            ROOT / 'models' / name
            for name in (
                'face_detection_yunet_2023mar.onnx',
                'face_recognition_sface_2021dec.onnx',
                'face_landmarker.task',
            )
        ]
        if any(not p.is_file() for p in files):
            raise VisionError('MODELS_NOT_INSTALLED')
        try:
            from mediapipe.tasks import python
            from mediapipe.tasks.python import vision

            detector = cv2.FaceDetectorYN.create(
                str(files[0]), '', (320, 320), self.s.detection_confidence, 0.3, 5000
            )
            recognizer = cv2.FaceRecognizerSF.create(str(files[1]), '')
            landmarker = vision.FaceLandmarker.create_from_options(
                vision.FaceLandmarkerOptions(
                    base_options=python.BaseOptions(model_asset_path=str(files[2])),
                    running_mode=vision.RunningMode.IMAGE,
                    num_faces=2,
                    output_face_blendshapes=True,
                    output_facial_transformation_matrixes=True,
                    min_face_detection_confidence=0.6,
                    min_face_presence_confidence=0.6,
                )
            )
            return _EngineSlot(detector=detector, recognizer=recognizer, landmarker=landmarker)
        except Exception as exc:
            raise VisionError('MODEL_LOAD_FAILED') from exc

    def load(self) -> None:
        with self.lock:
            if self._created > 0:
                return
            slot = self._create_slot()
            self._primary = slot
            self._created = 1
            self._pool.put(slot)

    def warmup(self) -> None:
        """Pre-load all configured pool slots so concurrent users never hit a 4-5s cold load."""
        self.load()
        while True:
            with self.lock:
                if self._created >= self.s.engine_pool_size:
                    return
                self._created += 1
            try:
                slot = self._create_slot()
                self._pool.put(slot)
            except Exception:
                with self.lock:
                    self._created -= 1
                raise

    @contextmanager
    def _acquire_slot(self):
        self.load()
        slot = None
        try:
            slot = self._pool.get_nowait()
        except queue.Empty:
            should_create = False
            with self.lock:
                if self._created < self.s.engine_pool_size:
                    self._created += 1
                    should_create = True
            if should_create:
                try:
                    slot = self._create_slot()
                except Exception:
                    with self.lock:
                        self._created -= 1
                    raise
            else:
                slot = self._pool.get()
        try:
            yield slot
        finally:
            if slot is not None:
                self._pool.put(slot)

    @staticmethod
    def _detect_scaled(detector, img: np.ndarray, max_side: int) -> tuple[np.ndarray, np.ndarray | None]:
        h, w = img.shape[:2]
        scale = min(1.0, max_side / max(w, h))
        small = (
            cv2.resize(img, (max(1, round(w * scale)), max(1, round(h * scale))))
            if scale < 1.0
            else img
        )
        detector.setInputSize((small.shape[1], small.shape[0]))
        _, faces = detector.detect(small)
        return small, faces

    def face(
        self,
        img: np.ndarray,
        document: bool = False,
        preview: bool = False,
        compute_embedding: bool = True,
        try_rotations: bool = True,
    ) -> Face:
        s = self.s
        with self._acquire_slot() as slot:
            max_side = 960 if document else s.live_analysis_max_side
            work_img = img
            rotated_deg = 0
            small, faces = self._detect_scaled(slot.detector, work_img, max_side)

            if document and try_rotations and (faces is None or len(faces) == 0):
                for deg, code in (
                    (90, cv2.ROTATE_90_CLOCKWISE),
                    (180, cv2.ROTATE_180),
                    (270, cv2.ROTATE_90_COUNTERCLOCKWISE),
                ):
                    candidate = cv2.rotate(img, code)
                    cand_small, cand_faces = self._detect_scaled(slot.detector, candidate, max_side)
                    if cand_faces is not None and len(cand_faces) > 0:
                        work_img, small, faces, rotated_deg = candidate, cand_small, cand_faces, deg
                        break

            if faces is None or len(faces) == 0:
                raise VisionError('DOCUMENT_FACE_NOT_FOUND' if document else 'LIVE_FACE_NOT_FOUND')
            if not document and len(faces) != 1:
                raise VisionError('MULTIPLE_LIVE_FACES')

            h, w = work_img.shape[:2]
            row = select_document_row(faces, small.shape[1], s) if document else faces[0].copy()
            row[:14:2] *= w / small.shape[1]
            row[1:14:2] *= h / small.shape[0]
            x, y, fw, fh = map(float, row[:4])
            x0 = max(0, int(x))
            y0 = max(0, int(y))
            x1 = min(w, int(x + fw))
            y1 = min(h, int(y + fh))
            if x1 <= x0 or y1 <= y0:
                raise VisionError('FACE_TOO_SMALL')

            roi = work_img[y0:y1, x0:x1]
            gray = cv2.cvtColor(roi, cv2.COLOR_BGR2GRAY)
            g = cv2.resize(
                gray,
                (112, 112),
                interpolation=cv2.INTER_AREA if min(gray.shape) >= 112 else cv2.INTER_LINEAR,
            )
            raw_brightness = float(g.mean())
            exposure_enhanced = False
            if document and 22.0 <= raw_brightness < 95.0:
                work_img = enhance_document_exposure(work_img, raw_brightness)
                roi = work_img[y0:y1, x0:x1]
                gray = cv2.cvtColor(roi, cv2.COLOR_BGR2GRAY)
                g = cv2.resize(
                    gray,
                    (112, 112),
                    interpolation=cv2.INTER_AREA if min(gray.shape) >= 112 else cv2.INTER_LINEAR,
                )
                exposure_enhanced = True

            brightness = float(g.mean())
            sharpness = float(cv2.Laplacian(g, cv2.CV_64F).var())
            saturated = float((g >= 250).mean())

            reasons: list[str] = []
            if min(fw, fh) < (s.min_document_face if document else s.min_live_face):
                reasons.append('FACE_TOO_SMALL')
            crop_tol_x = fw * s.face_crop_tolerance
            crop_tol_y = fh * s.face_crop_tolerance
            if x < -crop_tol_x or y < -crop_tol_y or x + fw > w + crop_tol_x or y + fh > h + crop_tol_y:
                reasons.append('FACE_CROPPED')
            if brightness < s.min_brightness:
                reasons.append('LOW_LIGHT')
            if brightness > s.max_brightness or saturated > s.max_saturation_ratio:
                reasons.append('OVEREXPOSED')
            if sharpness < (s.min_document_sharpness if document else s.min_live_sharpness):
                reasons.append('LOW_SHARPNESS')
            if not document:
                reasons.extend(live_distance_reasons(fw, fh, w, h, s))
                dx = (x + fw / 2.0) / w - 0.5
                dy = (y + fh / 2.0) / h - 0.5
                if abs(dx) > s.center_tolerance or abs(dy) > s.center_tolerance:
                    if abs(dx) >= abs(dy):
                        reasons.append('MOVE_RIGHT' if dx > 0 else 'MOVE_LEFT')
                    else:
                        reasons.append('MOVE_UP' if dy > 0 else 'MOVE_DOWN')

            quality: dict = {
                'passed': not reasons,
                'reasons': reasons,
                'face_width': round(fw),
                'face_height': round(fh),
                'brightness': round(brightness, 1),
                'sharpness': round(sharpness, 1),
                'saturation_ratio': round(saturated, 3),
                'detection_score': round(float(row[14]), 3),
            }
            if not document:
                quality.update({'center_dx': round(dx, 3), 'center_dy': round(dy, 3)})
            if document:
                quality.update(
                    {
                        'face_count': len(faces),
                        'secondary_portrait_ignored': len(faces) > 1,
                        'auto_rotated_deg': rotated_deg,
                        'exposure_enhanced': exposure_enhanced,
                        'raw_brightness': round(raw_brightness, 1),
                    }
                )

            preview_data = jpeg_data(crop_preview(work_img, x, y, fw, fh)) if preview else ''
            if reasons or not compute_embedding:
                return Face(np.empty(0, dtype=np.float32), quality, preview_data)
            aligned = slot.recognizer.alignCrop(work_img, row)
            embedding = slot.recognizer.feature(aligned).astype(np.float32).copy()
            return Face(embedding, quality, preview_data)

    def observe(self, img: np.ndarray) -> Observation:
        import mediapipe as mp

        with self._acquire_slot() as slot:
            h, w = img.shape[:2]
            scale = min(1.0, self.s.live_analysis_max_side / max(w, h))
            reduced = (
                cv2.resize(
                    img,
                    (max(1, round(w * scale)), max(1, round(h * scale))),
                    interpolation=cv2.INTER_AREA,
                )
                if scale < 1.0
                else img
            )
            rgb = cv2.cvtColor(reduced, cv2.COLOR_BGR2RGB)
            result = slot.landmarker.detect(mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb))
            if len(result.face_landmarks) != 1:
                raise VisionError(
                    'MULTIPLE_LIVE_FACES' if len(result.face_landmarks) > 1 else 'LIVE_FACE_NOT_FOUND'
                )
            p = result.face_landmarks[0]
            width = abs(p[454].x - p[234].x)
            if width < 0.01:
                raise VisionError('FACE_TOO_SMALL')
            yaw = (p[1].x - (p[234].x + p[454].x) / 2.0) / width
            scores = (
                {x.category_name: x.score for x in result.face_blendshapes[0]}
                if result.face_blendshapes
                else {}
            )
            if not {'eyeBlinkLeft', 'eyeBlinkRight'} <= scores.keys():
                raise VisionError('LANDMARKS_UNAVAILABLE')

            pitch_deg, yaw_deg, roll_deg, has_pose_3d = 0.0, 0.0, 0.0, False
            matrices = getattr(result, 'facial_transformation_matrixes', None)
            if matrices:
                pitch_deg, yaw_deg, roll_deg = matrix_to_euler_deg(matrices[0])
                has_pose_3d = True

            return Observation(
                yaw=yaw,
                blink_left=scores['eyeBlinkLeft'],
                blink_right=scores['eyeBlinkRight'],
                smile=(scores.get('mouthSmileLeft', 0.0) + scores.get('mouthSmileRight', 0.0)) / 2.0,
                pitch_deg=pitch_deg,
                roll_deg=roll_deg,
                yaw_deg=yaw_deg,
                has_pose_3d=has_pose_3d,
            )
