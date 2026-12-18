from dataclasses import dataclass, fields
from pathlib import Path
from urllib.parse import urlsplit
import os

ROOT = Path(__file__).resolve().parents[1]

try:
    from dotenv import load_dotenv

    load_dotenv(ROOT / '.env')
except ImportError:
    pass


@dataclass(frozen=True)
class Settings:
    host: str = '127.0.0.1'
    port: int = 8000
    match_threshold: float = 0.60
    review_threshold: float = 0.40
    continuity_threshold: float = 0.40
    detection_confidence: float = 0.80
    min_document_face: int = 65
    min_live_face: int = 140
    min_brightness: float = 45.0
    max_brightness: float = 220.0
    max_saturation_ratio: float = 0.25
    min_document_sharpness: float = 35.0
    min_live_sharpness: float = 24.0
    min_face_ratio: float = 0.20
    max_face_ratio: float = 0.80
    center_tolerance: float = 0.22
    face_crop_tolerance: float = 0.02
    max_pitch_deg: float = 20.0
    max_roll_deg: float = 18.0
    blink_closed: float = 0.55
    blink_open: float = 0.25
    blink_count: int = 2
    turn_delta: float = 0.12
    frontal_delta: float = 0.07
    baseline_max_yaw: float = 0.10
    hold_frames: int = 3
    min_frame_interval: float = 0.08
    max_frame_gap: float = 2.5
    challenge_timeout: int = 90
    session_ttl: int = 300
    max_sessions: int = 20
    session_rate_limit_per_min: int = 30
    max_image_bytes: int = 5242880
    max_image_pixels: int = 16000000
    document_secondary_max_ratio: float = 0.45
    document_secondary_min_separation: float = 0.22
    live_analysis_max_side: int = 640
    engine_pool_size: int = 1
    guided_baseline_frames: int = 1
    guided_stable_seconds: float = 0.30
    guided_countdown_seconds: float = 0.50
    guided_grace_seconds: float = 0.55
    continuity_check_interval: float = 0.75
    guided_max_gap: float = 1.8
    guided_motion_delta: float = 0.025
    smile_peak: float = 0.36
    smile_release: float = 0.20
    ocr_enabled: bool = False
    tesseract_cmd: str = 'tesseract'
    ocr_language: str = 'spa'
    integration_token: str = ''
    result_single_use: bool = False
    apex_origin: str = ''

    @classmethod
    def load(cls) -> 'Settings':
        defaults = cls()
        values = {}
        for f in fields(cls):
            env_name = f.name.upper()
            raw = os.getenv(env_name)
            default = getattr(defaults, f.name)
            if raw is None:
                continue
            raw_clean = raw.strip()
            if isinstance(default, bool):
                if raw_clean.lower() not in ('true', 'false', '1', '0'):
                    raise ValueError(f'Invalid boolean value for {env_name}')
                values[f.name] = raw_clean.lower() in ('true', '1')
            else:
                try:
                    values[f.name] = type(default)(raw_clean)
                except ValueError as exc:
                    raise ValueError(f'Invalid value for {env_name}') from exc

        s = cls(**values)
        if not 1 <= s.port <= 65535:
            raise ValueError('Invalid PORT: must be between 1 and 65535')
        if not -1 <= s.review_threshold < s.match_threshold <= 1:
            raise ValueError('Invalid match thresholds')
        if not -1 <= s.continuity_threshold <= 1:
            raise ValueError('Invalid CONTINUITY_THRESHOLD')
        if not 0 < s.detection_confidence <= 1:
            raise ValueError('Invalid DETECTION_CONFIDENCE')
        if not 0 <= s.min_brightness < s.max_brightness <= 255:
            raise ValueError('Invalid brightness limits')
        if not 0 < s.max_saturation_ratio <= 1:
            raise ValueError('Invalid MAX_SATURATION_RATIO')
        if s.min_document_sharpness <= 0 or s.min_live_sharpness <= 0:
            raise ValueError('Invalid sharpness limits')
        if not 0 <= s.blink_open < s.blink_closed <= 1:
            raise ValueError('Invalid blink thresholds')
        if not 0 < s.min_face_ratio < s.max_face_ratio <= 1:
            raise ValueError('Invalid face ratios')
        if not 0 < s.center_tolerance <= 0.5:
            raise ValueError('Invalid CENTER_TOLERANCE')
        if not 0 <= s.face_crop_tolerance < 0.2:
            raise ValueError('Invalid FACE_CROP_TOLERANCE')
        if not 5 <= s.max_pitch_deg <= 60 or not 5 <= s.max_roll_deg <= 60:
            raise ValueError('Invalid 3D pose angle limits')
        if not 0 < s.min_frame_interval < s.max_frame_gap < s.challenge_timeout < s.session_ttl:
            raise ValueError('Invalid time limits')
        if (
            min(
                s.hold_frames,
                s.blink_count,
                s.max_sessions,
                s.session_rate_limit_per_min,
                s.max_image_bytes,
                s.max_image_pixels,
                s.min_document_face,
                s.min_live_face,
            )
            <= 0
        ):
            raise ValueError('Invalid positive limits')
        if (
            not 0 < s.document_secondary_max_ratio < 1
            or not 0 < s.document_secondary_min_separation < 1
        ):
            raise ValueError('Invalid document portrait selection')
        if not 0 < s.guided_motion_delta < 1 or not 0 <= s.smile_release < s.smile_peak <= 1:
            raise ValueError('Invalid gesture settings')
        if (
            not 0 < s.min_frame_interval < s.guided_max_gap <= s.max_frame_gap
            or min(s.guided_baseline_frames, s.guided_stable_seconds, s.guided_countdown_seconds) <= 0
            or not 0 <= s.guided_grace_seconds < s.guided_max_gap
            or not 0 <= s.continuity_check_interval <= s.guided_max_gap
            or not 320 <= s.live_analysis_max_side <= 1600
            or not 1 <= s.engine_pool_size <= 8
        ):
            raise ValueError('Invalid guided capture settings')
        if s.apex_origin:
            u = urlsplit(s.apex_origin)
            if u.scheme != 'https' or not u.netloc or u.path or u.query or u.fragment or u.username:
                raise ValueError('APEX_ORIGIN must be an exact HTTPS origin')
        return s


settings = Settings.load()
