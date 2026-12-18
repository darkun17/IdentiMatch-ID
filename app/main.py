from collections import deque
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
import asyncio
import logging
import secrets
import threading
import time
from urllib.parse import urlsplit
import numpy as np
from fastapi import FastAPI, HTTPException, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.concurrency import run_in_threadpool
from .config import ROOT, settings as s
from .decision import decide
from .guided import GuidedChallenge
from .ocr import read_document
from .vision import Engine, VisionError, cosine, decode

logger = logging.getLogger('utpl.identity')
if not logger.handlers:
    handler = logging.StreamHandler()
    handler.setFormatter(logging.Formatter('%(asctime)s %(levelname)s [%(name)s] %(message)s'))
    logger.addHandler(handler)
logger.setLevel(logging.INFO)
logger.propagate = False

engine = Engine(s)

ALLOWED_MODES = ('BLINK', 'SMILE', 'ACCESSIBLE', 'RANDOM')


@dataclass
class Session:
    expires: float = field(default_factory=lambda: time.monotonic() + s.session_ttl)
    doc: np.ndarray | None = None
    doc_quality: dict | None = None
    challenge: GuidedChallenge | None = None
    pending: dict | None = None
    result: dict | None = None
    result_consumed: bool = False
    last_request: float = 0.0
    lock: threading.RLock = field(default_factory=threading.RLock, repr=False, compare=False)

    def clear(self) -> None:
        with self.lock:
            if self.doc is not None:
                self.doc.fill(0)
            if self.challenge is not None:
                self.challenge.clear_secrets()
            self.doc = None
            self.challenge = None
            self.pending = None


sessions: dict[str, Session] = {}
sessions_lock = threading.RLock()
rate_hits: dict[str, deque[float]] = {}
rate_lock = threading.Lock()


def purge() -> None:
    now = time.monotonic()
    expired: list[Session] = []
    with sessions_lock:
        for k, v in list(sessions.items()):
            if now >= v.expires:
                expired.append(v)
                del sessions[k]
    for v in expired:
        v.clear()


def check_rate_limit(client_key: str) -> None:
    now = time.monotonic()
    cutoff = now - 60.0
    with rate_lock:
        bucket = rate_hits.get(client_key)
        if bucket is None:
            bucket = deque()
            rate_hits[client_key] = bucket
        while bucket and bucket[0] < cutoff:
            bucket.popleft()
        if len(bucket) >= s.session_rate_limit_per_min:
            raise HTTPException(429, 'RATE_LIMITED')
        bucket.append(now)
        if len(rate_hits) > 256:
            for key in [k for k, q in rate_hits.items() if not q or q[-1] < cutoff]:
                del rate_hits[key]


def get_session(sid: str) -> Session:
    purge()
    with sessions_lock:
        obj = sessions.get(sid)
    if obj is None:
        raise HTTPException(404, 'SESSION_EXPIRED')
    return obj


@asynccontextmanager
async def lifespan(app: FastAPI):
    async def cleanup():
        while True:
            await asyncio.sleep(10)
            await run_in_threadpool(purge)

    async def prewarm():
        try:
            await run_in_threadpool(getattr(engine, 'warmup', engine.load))
        except VisionError:
            pass

    task = asyncio.create_task(cleanup())
    warm_task = asyncio.create_task(prewarm())
    try:
        yield
    finally:
        task.cancel()
        warm_task.cancel()
        with sessions_lock:
            remaining = list(sessions.values())
            sessions.clear()
        for v in remaining:
            v.clear()


app = FastAPI(
    title='UTPL | Simulador biometrico',
    version='3.8.0',
    lifespan=lifespan,
    docs_url='/docs',
    redoc_url=None,
)


def _is_same_origin(headers) -> bool:
    origin = headers.get('origin')
    if not origin:
        return True
    origin_host = urlsplit(origin).netloc.lower()
    allowed_hosts = {
        h.strip().lower()
        for h in (
            headers.get('host', ''),
            headers.get('x-forwarded-host', '').split(',')[0],
        )
        if h.strip()
    }
    return origin_host in allowed_hosts


@app.middleware('http')
async def security(request: Request, call_next):
    # Same-origin browser requests only; support reverse proxies (Nginx/Azure/Dev Tunnels).
    if request.method not in ('GET', 'HEAD', 'OPTIONS'):
        if not _is_same_origin(request.headers):
            return JSONResponse({'detail': 'ORIGIN_NOT_ALLOWED'}, 403)
        fetch_site = request.headers.get('sec-fetch-site', '').lower()
        if fetch_site == 'cross-site':
            return JSONResponse({'detail': 'ORIGIN_NOT_ALLOWED'}, 403)

    started = time.perf_counter()
    response = await call_next(request)
    if request.url.path.startswith('/api/'):
        route = request.scope.get('route')
        route_path = getattr(route, 'path', '/api/?')
        logger.info(
            'http method=%s route=%s status=%d ms=%.1f',
            request.method,
            route_path,
            response.status_code,
            (time.perf_counter() - started) * 1000,
        )
    response.headers['Cache-Control'] = 'no-store'
    response.headers['X-Content-Type-Options'] = 'nosniff'
    response.headers['Referrer-Policy'] = 'no-referrer'
    response.headers['Permissions-Policy'] = 'camera=(self), microphone=()'
    if not s.apex_origin:
        response.headers['X-Frame-Options'] = 'DENY'

    ancestors = s.apex_origin or "'none'"
    if request.url.path == '/docs':
        csp = (
            "default-src 'self'; "
            "script-src 'self' 'unsafe-inline' https://cdn.jsdelivr.net; "
            "style-src 'self' 'unsafe-inline' https://cdn.jsdelivr.net; "
            "img-src 'self' data: blob: https://fastapi.tiangolo.com; "
            "connect-src 'self' ws: wss:; media-src 'self' blob:; "
            f"object-src 'none'; base-uri 'none'; frame-ancestors {ancestors}"
        )
    else:
        csp = (
            "default-src 'self'; "
            "script-src 'self'; "
            "style-src 'self'; "
            "img-src 'self' data: blob:; "
            "connect-src 'self' ws: wss:; media-src 'self' blob:; "
            f"object-src 'none'; base-uri 'none'; frame-ancestors {ancestors}"
        )
    response.headers['Content-Security-Policy'] = csp
    return response


@app.exception_handler(VisionError)
async def vision_error(request: Request, exc: VisionError):
    status = 503 if exc.code in ('MODELS_NOT_INSTALLED', 'MODEL_LOAD_FAILED') else 422
    logger.warning('vision_error code=%s status=%d', exc.code, status)
    return JSONResponse({'detail': exc.code}, status)


@app.exception_handler(Exception)
async def unexpected(request: Request, exc: Exception):
    # Log only the exception class name; never log images, URLs, payloads or identifiers.
    logger.error('unexpected_error type=%s', type(exc).__name__)
    return JSONResponse({'detail': 'SERVICE_ERROR'}, 500)


async def image_body(request: Request) -> bytes:
    content_type = request.headers.get('content-type', '').split(';')[0].strip().lower()
    if content_type not in ('image/jpeg', 'image/png', 'image/webp', 'application/octet-stream'):
        raise HTTPException(415, 'IMAGE_FORMAT_INVALID')
    buf = bytearray()
    async for chunk in request.stream():
        if len(buf) + len(chunk) > s.max_image_bytes:
            raise HTTPException(413, 'IMAGE_SIZE_INVALID')
        buf.extend(chunk)
    if not buf:
        raise HTTPException(422, 'IMAGE_SIZE_INVALID')
    return bytes(buf)


@app.get('/api/v1/health')
def health():
    try:
        engine.load()
        ready = True
        code = 'READY'
    except VisionError as exc:
        ready = False
        code = exc.code
    return {
        'ready': ready,
        'code': code,
        'version': app.version,
        'model': 'YuNet / SFace / MediaPipe',
        'ocr_enabled': s.ocr_enabled,
        'max_image_bytes': s.max_image_bytes,
        'max_image_pixels': s.max_image_pixels,
        'thresholds': {'match': s.match_threshold, 'review': s.review_threshold},
        'challenge_timeout': s.challenge_timeout,
        'session_ttl': s.session_ttl,
        'min_frame_interval': s.min_frame_interval,
        'engine_pool_size': s.engine_pool_size,
        'apex_origin': s.apex_origin,
        'assurance_level': 'SIMULATOR_BASIC',
    }


@app.post('/api/v1/sessions', status_code=201)
def create_session(request: Request):
    client_key = request.client.host if request.client else 'local'
    check_rate_limit(client_key)
    engine.load()
    with sessions_lock:
        purge()
        if len(sessions) >= s.max_sessions:
            raise HTTPException(429, 'SESSION_LIMIT')
        sid = secrets.token_urlsafe(24)
        sessions[sid] = Session()
    return {'session_id': sid, 'ttl_seconds': s.session_ttl}


@app.delete('/api/v1/sessions/{sid}')
def delete_session(sid: str):
    with sessions_lock:
        v = sessions.pop(sid, None)
    if v:
        v.clear()
    return {'deleted': True}


def probe_document(sid: str, data: bytes) -> dict:
    """Fast camera framing probe for Step 1 auto-capture (no embedding/OCR, never clears doc)."""
    obj = get_session(sid)
    if obj.result:
        raise HTTPException(409, 'SESSION_COMPLETED')
    try:
        img = decode(data, s)
        try:
            face = engine.face(
                img,
                document=True,
                preview=False,
                compute_embedding=False,
                try_rotations=False,
            )
        except TypeError:
            face = engine.face(img, document=True, preview=False)
    except VisionError as exc:
        if exc.code in ('MODEL_LOAD_FAILED', 'MODELS_NOT_INSTALLED'):
            raise
        return {'ready': False, 'warning': exc.code}
    if not face.quality['passed']:
        return {'ready': False, 'warning': face.quality['reasons'][0], 'quality': face.quality}
    return {'ready': True, 'warning': None, 'quality': face.quality}


@app.post('/api/v1/sessions/{sid}/document-probe')
async def document_probe(sid: str, request: Request):
    data = await image_body(request)
    return await run_in_threadpool(probe_document, sid, data)


def analyze_document(sid: str, data: bytes, expected_id: str | None = None) -> dict:
    obj = get_session(sid)
    # Decode outside session/global locks so slow IO/decoding does not block other sessions.
    img = decode(data, s)
    with obj.lock:
        if obj.result:
            raise HTTPException(409, 'SESSION_COMPLETED')
        obj.clear()
        obj.doc_quality = None
        face = engine.face(img, document=True, preview=True)
        obj.doc_quality = face.quality
        accepted = bool(face.quality['passed'])
        if accepted:
            obj.doc = face.embedding
    ocr_info = read_document(img, s, expected_id=expected_id) if accepted else {'status': 'NOT_EXECUTED'}
    return {
        'accepted': accepted,
        'quality': face.quality,
        'preview': face.preview,
        'ocr': ocr_info,
    }


@app.post('/api/v1/sessions/{sid}/document')
async def document(sid: str, request: Request, expected_id: str | None = None):
    if expected_id is not None and (not expected_id.isdigit() or len(expected_id) != 10):
        raise HTTPException(422, 'EXPECTED_ID_INVALID')
    data = await image_body(request)
    return await run_in_threadpool(analyze_document, sid, data, expected_id)


@app.post('/api/v1/sessions/{sid}/challenge')
def challenge(sid: str, mode: str = 'BLINK', allow_closed_eyes: bool = False):
    obj = get_session(sid)
    with obj.lock:
        if obj.result:
            raise HTTPException(409, 'SESSION_COMPLETED')
        if obj.doc is None:
            raise HTTPException(409, 'DOCUMENT_REQUIRED')
        if mode not in ALLOWED_MODES:
            raise HTTPException(422, 'CHALLENGE_MODE_INVALID')
        if obj.challenge is not None:
            obj.challenge.clear_secrets()
        resolved = secrets.choice(['SMILE', 'BLINK']) if mode == 'RANDOM' else mode
        obj.pending = None
        obj.challenge = GuidedChallenge(
            mode=resolved,
            requested_mode=mode,
            allow_closed_eyes=bool(allow_closed_eyes),
        )
        obj.last_request = 0.0
        return {**obj.challenge.view(s.challenge_timeout), 'timeout_seconds': s.challenge_timeout}


def finish(obj: Session, score, live, quality, reason=None, mode='CAMERA', checks=None) -> dict:
    result = decide(score, s, live, quality, reason)
    result.update(
        {
            'capture_mode': mode,
            'document_quality': obj.doc_quality,
            'live_quality': checks,
            'liveness': {
                'status': 'PASSED' if live else 'NOT_VERIFIED',
                'checks': list(obj.challenge.passed) if obj.challenge else [],
                'identity_continuity': live,
            },
            'privacy': {'images_persisted': False, 'embeddings_persisted': False},
        }
    )
    obj.result = result
    obj.clear()
    logger.info(
        'verification_completed status=%s reason=%s mode=%s',
        result['status'],
        result['reason_code'],
        mode,
    )
    return result


def prepare_capture(
    obj: Session,
    face,
    obs,
    mode: str,
    now: float,
    use_best: bool = False,
) -> dict:
    c = obj.challenge
    pose_warn = c.pose_warning(obs, s)
    if pose_warn:
        return {**c.view(s.challenge_timeout, now), 'warning': pose_warn, 'quality': face.quality}

    selected_embedding = face.embedding
    selected_quality = face.quality
    selected_preview = face.preview
    selected_yaw = obs.yaw
    best_frame_used = False

    if use_best and c.best is not None and now - c.best.timestamp <= s.guided_stable_seconds + s.guided_countdown_seconds + 1.0:
        if c.anchor is None or cosine(c.anchor, c.best.embedding) >= s.continuity_threshold:
            selected_embedding = c.best.embedding
            selected_quality = c.best.quality
            selected_preview = c.best.preview or face.preview
            selected_yaw = c.best.yaw
            best_frame_used = True

    continuity = c.anchor is not None and cosine(c.anchor, selected_embedding) >= s.continuity_threshold
    fresh = bool(c.last and now - c.last <= s.guided_max_gap and now - c.started <= s.challenge_timeout)
    stable = c.stable_since is not None and now - c.stable_since >= s.guided_stable_seconds
    frontal = abs(selected_yaw - c.reference) <= s.frontal_delta
    live = bool(c.active_passed and continuity and fresh and stable and frontal)

    obj.pending = {
        'score': cosine(obj.doc, selected_embedding),
        'live': live,
        'quality': selected_quality,
        'preview': selected_preview,
        'mode': mode,
        'continuity': bool(continuity),
        'gesture_mode': c.mode,
        'requested_mode': c.requested_mode or c.mode,
        'motion': c.motion,
        'best_frame_used': best_frame_used,
    }
    return {
        **c.view(s.challenge_timeout, now),
        'capture_pending': True,
        'quality': selected_quality,
        'preview': selected_preview,
        'liveness_verified': live,
        'capture_mode': mode,
        'gesture_mode': c.mode,
        'best_frame_used': best_frame_used,
    }


def process_frame(sid: str, data: bytes) -> dict:
    obj = get_session(sid)
    with obj.lock:
        if obj.result:
            raise HTTPException(409, 'SESSION_COMPLETED')
        if obj.pending:
            raise HTTPException(409, 'CAPTURE_PENDING')
        c = obj.challenge
        if obj.doc is None or c is None:
            raise HTTPException(409, 'CHALLENGE_REQUIRED')
        now = time.monotonic()
        if now - c.started > s.challenge_timeout:
            c.failed = 'CHALLENGE_EXPIRED'
        if c.failed:
            return {**c.view(s.challenge_timeout, now), 'warning': c.failed, 'stopped': True}
        if now - obj.last_request < s.min_frame_interval:
            return {**c.view(s.challenge_timeout, now), 'skipped': True}
        obj.last_request = now
        if c.last and now - c.last > s.guided_max_gap:
            c.reset_partial()

        need_preview = c.stage in ('STABLE', 'COUNTDOWN')
        need_embedding = c.needs_embedding(now, s)
        try:
            img = decode(data, s)
            try:
                face = engine.face(img, preview=need_preview, compute_embedding=need_embedding)
            except TypeError:
                face = engine.face(img, preview=need_preview)
            if not face.quality['passed']:
                c.handle_transient_miss(now, s)
                return {
                    **c.view(s.challenge_timeout, now),
                    'quality': face.quality,
                    'warning': face.quality['reasons'][0],
                }
            obs = engine.observe(img)
        except VisionError as exc:
            if exc.code in ('MODEL_LOAD_FAILED', 'MODELS_NOT_INSTALLED'):
                raise
            if exc.code == 'MULTIPLE_LIVE_FACES':
                c.reset_partial()
            else:
                c.handle_transient_miss(now, s)
            return {**c.view(s.challenge_timeout, now), 'warning': exc.code}

        c.feed(obs, face.embedding, s, now, quality=face.quality, preview=face.preview)
        if c.failed:
            return {**c.view(s.challenge_timeout, now), 'warning': c.failed, 'stopped': True}
        if c.ready:
            pending = prepare_capture(obj, face, obs, 'CAMERA_AUTO', now, use_best=True)
            if not pending.get('capture_pending'):
                c.reset_partial()
                return {**c.view(s.challenge_timeout, now), **pending}
            return pending

        warning = c.pose_warning(obs, s)
        return {**c.view(s.challenge_timeout, now), 'quality': face.quality, 'warning': warning}


@app.post('/api/v1/sessions/{sid}/frame')
async def frame(sid: str, request: Request):
    data = await image_body(request)
    started = time.perf_counter()
    result = await run_in_threadpool(process_frame, sid, data)
    return {**result, 'processing_ms': round((time.perf_counter() - started) * 1000, 1)}


@app.websocket('/api/v1/sessions/{sid}/ws')
async def frame_ws(sid: str, websocket: WebSocket):
    if not _is_same_origin(websocket.headers):
        await websocket.close(code=1008)
        return
    await websocket.accept()
    try:
        while True:
            data = await websocket.receive_bytes()
            if not data or len(data) > s.max_image_bytes:
                await websocket.send_json({'error': 'IMAGE_SIZE_INVALID'})
                continue
            started = time.perf_counter()
            try:
                result = await run_in_threadpool(process_frame, sid, data)
                await websocket.send_json(
                    {**result, 'processing_ms': round((time.perf_counter() - started) * 1000, 1)}
                )
            except HTTPException as exc:
                await websocket.send_json({'error': str(exc.detail)})
                await websocket.close(code=1000)
                return
            except VisionError as exc:
                await websocket.send_json({'error': exc.code})
                if exc.code in ('MODEL_LOAD_FAILED', 'MODELS_NOT_INSTALLED'):
                    await websocket.close(code=1011)
                    return
    except WebSocketDisconnect:
        return
    except Exception as exc:
        logger.error('ws_unexpected_error type=%s', type(exc).__name__)
        try:
            await websocket.close(code=1011)
        except Exception:
            pass


def process_manual(sid: str, data: bytes) -> dict:
    obj = get_session(sid)
    with obj.lock:
        if obj.result or obj.pending:
            raise HTTPException(409, 'SESSION_COMPLETED' if obj.result else 'CAPTURE_PENDING')
        c = obj.challenge
        if obj.doc is None or c is None:
            raise HTTPException(409, 'CHALLENGE_REQUIRED')
        now = time.monotonic()
        try:
            img = decode(data, s)
            face = engine.face(img, preview=True)
            if not face.quality['passed']:
                return {
                    **c.view(s.challenge_timeout, now),
                    'quality': face.quality,
                    'warning': face.quality['reasons'][0],
                }
            obs = engine.observe(img)
        except VisionError as exc:
            if exc.code in ('MODEL_LOAD_FAILED', 'MODELS_NOT_INSTALLED'):
                raise
            return {**c.view(s.challenge_timeout, now), 'warning': exc.code}
        return prepare_capture(obj, face, obs, 'CAMERA_MANUAL', now, use_best=False)


@app.post('/api/v1/sessions/{sid}/capture')
async def manual_capture(sid: str, request: Request):
    data = await image_body(request)
    return await run_in_threadpool(process_manual, sid, data)


@app.post('/api/v1/sessions/{sid}/confirm')
def confirm_capture(sid: str):
    obj = get_session(sid)
    with obj.lock:
        if obj.result:
            raise HTTPException(409, 'SESSION_COMPLETED')
        if not obj.pending:
            raise HTTPException(409, 'CAPTURE_REQUIRED')
        p = obj.pending
        preview = p.get('preview', '')
        result = finish(obj, p['score'], p['live'], True, mode=p['mode'], checks=p['quality'])
        result['liveness'].update(
            {
                'identity_continuity': p['continuity'],
                'method': p['gesture_mode'],
                'requested_method': p.get('requested_mode', p['gesture_mode']),
                'motion_detected': p['motion'],
                'best_frame_used': p.get('best_frame_used', False),
                'pad_status': 'NOT_EXECUTED',
            }
        )
        return {'result': result, 'preview': preview}


@app.delete('/api/v1/sessions/{sid}/capture')
def discard_capture(sid: str):
    obj = get_session(sid)
    with obj.lock:
        if obj.result:
            raise HTTPException(409, 'SESSION_COMPLETED')
        if obj.challenge is not None:
            obj.challenge.clear_secrets()
        obj.pending = None
        obj.challenge = None
        return {'discarded': True}


def process_selfie(sid: str, data: bytes) -> dict:
    obj = get_session(sid)
    img = decode(data, s)
    with obj.lock:
        if obj.result:
            raise HTTPException(409, 'SESSION_COMPLETED')
        if obj.doc is None:
            raise HTTPException(409, 'DOCUMENT_REQUIRED')
        face = engine.face(img, preview=True)
        if not face.quality['passed']:
            return {'completed': False, 'quality': face.quality, 'preview': face.preview}
        score = cosine(obj.doc, face.embedding)
        # A static photograph never passes active liveness.
        return {
            'completed': True,
            'preview': face.preview,
            'result': finish(obj, score, False, True, mode='UPLOAD', checks=face.quality),
        }


@app.post('/api/v1/sessions/{sid}/selfie')
async def selfie(sid: str, request: Request):
    data = await image_body(request)
    return await run_in_threadpool(process_selfie, sid, data)


@app.get('/api/v1/sessions/{sid}/result')
def result(sid: str, request: Request):
    token = request.headers.get('authorization', '')
    if not s.integration_token or not secrets.compare_digest(token, 'Bearer ' + s.integration_token):
        raise HTTPException(401, 'INTEGRATION_UNAUTHORIZED')
    obj = get_session(sid)
    with obj.lock:
        if obj.result is None:
            raise HTTPException(409, 'RESULT_NOT_READY')
        if s.result_single_use and obj.result_consumed:
            raise HTTPException(410, 'RESULT_ALREADY_CONSUMED')
        payload = {'solicitudId': sid, **obj.result}
        obj.result_consumed = True
        return payload


@app.get('/')
def index():
    return FileResponse(ROOT / 'frontend' / 'index.html')


app.mount('/static', StaticFiles(directory=ROOT / 'frontend'), name='static')
