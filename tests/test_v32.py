from dataclasses import replace
from io import BytesIO
import math
import subprocess
import time
import numpy as np
import pytest
from PIL import Image
from fastapi.testclient import TestClient
from app import main
from app.config import Settings
from app.guided import GuidedChallenge
from app.ocr import parse_ocr_text, read_document, valid_ec_id
from app.vision import (
    Engine,
    Face,
    Observation,
    VisionError,
    crop_preview,
    decode,
    matrix_to_euler_deg,
    select_document_row,
)
from scripts.download_models import verify_models
from test_api import client, image, new, send


def _rot_x(deg: float) -> np.ndarray:
    r = math.radians(deg)
    m = np.eye(4)
    m[1, 1], m[1, 2] = math.cos(r), -math.sin(r)
    m[2, 1], m[2, 2] = math.sin(r), math.cos(r)
    return m


def _rot_z(deg: float) -> np.ndarray:
    r = math.radians(deg)
    m = np.eye(4)
    m[0, 0], m[0, 1] = math.cos(r), -math.sin(r)
    m[1, 0], m[1, 1] = math.sin(r), math.cos(r)
    return m


# --- Configuration validation ---

@pytest.mark.parametrize(
    'env_key,env_val',
    [
        ('PORT', '0'),
        ('PORT', '70000'),
        ('MIN_BRIGHTNESS', '230'),
        ('MAX_SATURATION_RATIO', '1.5'),
        ('DETECTION_CONFIDENCE', '0'),
        ('CENTER_TOLERANCE', '0.8'),
        ('FACE_CROP_TOLERANCE', '0.5'),
        ('MAX_PITCH_DEG', '90'),
        ('MAX_ROLL_DEG', '2'),
        ('SESSION_RATE_LIMIT_PER_MIN', '0'),
        ('APEX_ORIGIN', 'http://insecure.example.com'),
        ('APEX_ORIGIN', 'https://apex.example.com/path'),
        ('OCR_ENABLED', 'maybe'),
    ],
)
def test_settings_rejects_invalid_env(monkeypatch, env_key, env_val):
    monkeypatch.setenv(env_key, env_val)
    with pytest.raises(ValueError):
        Settings.load()


def test_settings_accepts_valid_overrides(monkeypatch):
    monkeypatch.setenv('PORT', '8443')
    monkeypatch.setenv('MAX_PITCH_DEG', '22')
    monkeypatch.setenv('RESULT_SINGLE_USE', 'true')
    loaded = Settings.load()
    assert loaded.port == 8443
    assert loaded.max_pitch_deg == 22.0
    assert loaded.result_single_use is True


# --- OCR & Ecuadorian ID ---

def test_ec_id_supports_province_30_and_rejects_invalid():
    # Province 30 (Ecuadorians registered abroad) with valid Mod-10 check digit
    assert valid_ec_id('3000000004') is True
    assert valid_ec_id('2500000000') is False
    assert valid_ec_id('3060000000') is False


def test_parse_ocr_and_mocked_tesseract(monkeypatch):
    sample = 'REPUBLICA DEL ECUADOR\nAPELLIDOS\nPEREZ GOMEZ\nNOMBRES: MARIA JOSE\n0100000009\nIDECU0100000009<<<<<<<'
    parsed = parse_ocr_text(sample)
    assert parsed['status'] == 'EXTRACTED'
    assert parsed['apellidos'] == 'PEREZ GOMEZ'
    assert parsed['nombres'] == 'MARIA JOSE'
    assert parsed['id_candidates'][0] == {'value': '0100000009', 'checksum_valid': True}
    assert parsed['mrz_detected'] is True

    img = np.full((120, 200, 3), 200, dtype=np.uint8)
    s_off = Settings()
    assert read_document(img, s_off) == {'status': 'DISABLED'}

    s_on = replace(s_off, ocr_enabled=True)
    monkeypatch.setattr(
        subprocess,
        'run',
        lambda *a, **kw: subprocess.CompletedProcess(a[0], 0, sample.encode('utf-8'), b''),
    )
    assert read_document(img, s_on)['status'] == 'EXTRACTED'

    def fail_run(*a, **kw):
        raise OSError('tesseract not found')

    monkeypatch.setattr(subprocess, 'run', fail_run)
    assert read_document(img, s_on) == {'status': 'UNAVAILABLE'}


# --- Vision & 3D Pose ---

def test_matrix_to_euler_deg():
    p, y, r = matrix_to_euler_deg(np.eye(4))
    assert abs(p) < 1e-6 and abs(y) < 1e-6 and abs(r) < 1e-6

    p2, _, _ = matrix_to_euler_deg(_rot_x(25.0))
    assert abs(p2 - 25.0) < 0.1

    _, _, r2 = matrix_to_euler_deg(_rot_z(-15.0))
    assert abs(r2 + 15.0) < 0.1


def test_decode_rgba_and_animated_webp():
    s = Settings()
    buf = BytesIO()
    rgba = Image.new('RGBA', (64, 64), (0, 0, 0, 0))
    rgba.save(buf, format='PNG')
    bgr = decode(buf.getvalue(), s)
    # Transparent background should be composited onto bright neutral, not black.
    assert bgr.shape == (64, 64, 3)
    assert int(bgr[0, 0].mean()) > 230

    anim = BytesIO()
    f1 = Image.new('RGB', (64, 64), 'red')
    f2 = Image.new('RGB', (64, 64), 'blue')
    f1.save(anim, format='WEBP', save_all=True, append_images=[f2], duration=100)
    with pytest.raises(VisionError) as exc:
        decode(anim.getvalue(), s)
    assert exc.value.code == 'IMAGE_FORMAT_INVALID'


def test_select_document_row_offcenter_and_misaligned():
    s = Settings()
    # Off-center card placed slightly to the right on a table
    mainrow = np.array([380, 200, 150, 190, *range(10), 0.96], np.float32)
    ghost = np.array([760, 220, 55, 70, *range(10), 0.90], np.float32)
    assert np.array_equal(select_document_row(np.array([ghost, mainrow]), 1000, s), mainrow)

    # Stray face far below should be rejected even if small and on the right
    stray = np.array([760, 620, 55, 70, *range(10), 0.90], np.float32)
    with pytest.raises(VisionError):
        select_document_row(np.array([stray, mainrow]), 1000, s)


def test_crop_preview_adds_clamped_padding():
    img = np.zeros((200, 200, 3), dtype=np.uint8)
    cropped = crop_preview(img, 50, 50, 60, 80, pad=0.25)
    assert cropped.shape[0] > 80 and cropped.shape[1] > 60
    edge = crop_preview(img, 0, 0, 60, 80, pad=0.25)
    assert edge.shape[0] <= 200 and edge.shape[1] <= 200


# --- Guided Challenge: Smile eyes-open, 3D pose, Best-Frame ---

def test_smile_requires_open_eyes_and_grace_tolerance():
    s = Settings()
    a = np.array([1.0, 0.0], dtype=np.float32)
    c = GuidedChallenge(mode='SMILE', started=0.0)
    for t in (1.0, 1.2):
        c.feed(Observation(0.0, 0.0, 0.0, 0.0), a, s, t)
    c.feed(Observation(0.0, 0.0, 0.0, 0.8), a, s, 1.4)
    c.feed(Observation(0.0, 0.0, 0.0, 0.1), a, s, 1.6)
    assert c.stage == 'STABLE'

    for t in (1.8, 2.2, 2.5):
        c.feed(Observation(0.0, 0.0, 0.0, 0.0), a, s, t)
    assert c.stage == 'COUNTDOWN' and not c.ready

    # Single brief micro-blink (< guided_grace_seconds) should NOT wipe countdown progress
    c.feed(Observation(0.0, 0.7, 0.7, 0.0), a, s, 2.7)
    assert c.stage == 'COUNTDOWN' and not c.ready

    # Sustained closed eyes (> guided_grace_seconds) MUST reset back to STABLE
    c.feed(Observation(0.0, 0.7, 0.7, 0.0), a, s, 3.35)
    assert c.stage == 'STABLE' and not c.ready


def test_smile_gesture_level_and_prepare_capture_preserves_gesture_mode(client, image):
    s = Settings()
    a = np.array([1.0, 0.0], dtype=np.float32)
    c = GuidedChallenge(mode='SMILE', started=0.0)
    c.feed(Observation(0.0, 0.0, 0.0, 0.0), a, s, 1.0)
    c.feed(Observation(0.0, 0.0, 0.0, 0.0), a, s, 1.2)
    assert c.stage == 'SMILE'
    c.feed(Observation(0.0, 0.0, 0.0, 0.18), a, s, 1.4)
    assert 0.4 <= c.gesture_level <= 0.6
    # Gentle natural smile (0.38) should now trigger peak reliably
    c.feed(Observation(0.0, 0.0, 0.0, 0.38), a, s, 1.6)
    assert c.gesture_peak is True and c.gesture_level == 1.0

    # API check: prepare_capture must preserve mode='SMILE' and expose capture_mode='CAMERA_MANUAL'
    p = new(client)
    send(client, p + '/document', image)
    client.post(p + '/challenge?mode=SMILE')
    cap = send(client, p + '/capture', image).json()
    assert cap['capture_pending'] is True
    assert cap['mode'] == 'SMILE'
    assert cap['gesture_mode'] == 'SMILE'
    assert cap['capture_mode'] == 'CAMERA_MANUAL'


def test_fast_capture_and_on_demand_embedding():
    s = Settings()
    a = np.array([1.0, 0.0], dtype=np.float32)
    c = GuidedChallenge(mode='SMILE', started=0.0)
    assert c.needs_embedding(1.0, s) is True
    c.feed(Observation(0.0, 0.0, 0.0, 0.0), a, s, 1.0)
    # Immediately after anchor, intermediate baseline/gesture frames can skip heavy SFace
    assert c.needs_embedding(1.15, s) is False
    # After continuity_check_interval, SFace is required again
    assert c.needs_embedding(1.0 + s.continuity_check_interval + 0.05, s) is True

    c.feed(Observation(0.0, 0.0, 0.0, 0.0), None, s, 1.2)
    assert c.stage == 'SMILE'
    c.feed(Observation(0.0, 0.0, 0.0, 0.8), None, s, 1.4)
    c.feed(Observation(0.0, 0.0, 0.0, 0.1), None, s, 1.6)
    assert c.stage == 'STABLE'
    # In STABLE/COUNTDOWN, embedding is always required for Best-Frame + final comparison
    assert c.needs_embedding(1.7, s) is True

    # Fast defaults (0.6s stable + 1.0s countdown = 1.6s total)
    for t in (1.8, 2.1, 2.45, 2.9, 3.5):
        c.feed(Observation(0.0, 0.0, 0.0, 0.0), a, s, t, quality={'passed': True, 'sharpness': 110.0})
    assert c.ready and c.active_passed


def test_pose_3d_rejects_head_tilt_and_pitch():
    s = Settings()
    a = np.array([1.0, 0.0], dtype=np.float32)
    c = GuidedChallenge(mode='SMILE', started=0.0)
    tilted = Observation(0.0, 0.0, 0.0, 0.0, pitch_deg=0.0, roll_deg=28.0, has_pose_3d=True)
    assert c.pose_warning(tilted, s) == 'HEAD_TILTED'
    pitched = Observation(0.0, 0.0, 0.0, 0.0, pitch_deg=30.0, roll_deg=0.0, has_pose_3d=True)
    assert c.pose_warning(pitched, s) == 'FACE_NOT_FRONTAL'
    c.feed(tilted, a, s, 1.0)
    assert len(c.baseline) == 0


def test_best_frame_selection_picks_sharpest_candidate():
    s = Settings()
    a = np.array([1.0, 0.0], dtype=np.float32)
    a_sharp = np.array([0.99, 0.14], dtype=np.float32)
    c = GuidedChallenge(mode='SMILE', started=0.0)
    for t in (1.0, 1.2, 1.4):
        c.feed(Observation(0.0, 0.0, 0.0, 0.0), a, s, t)
    c.feed(Observation(0.0, 0.0, 0.0, 0.8), a, s, 1.6)
    c.feed(Observation(0.0, 0.0, 0.0, 0.1), a, s, 1.8)

    c.feed(Observation(0.0, 0.0, 0.0, 0.0), a, s, 2.0, quality={'passed': True, 'sharpness': 60.0}, preview='low')
    c.feed(Observation(0.0, 0.0, 0.0, 0.0), a_sharp, s, 2.6, quality={'passed': True, 'sharpness': 240.0}, preview='best')
    c.feed(Observation(0.0, 0.0, 0.0, 0.0), a, s, 3.6, quality={'passed': True, 'sharpness': 80.0}, preview='mid')
    assert c.best is not None
    assert c.best.preview == 'best'
    assert c.best.quality['sharpness'] == 240.0


# --- API Security, Random mode, Result endpoint, Manual VisionError ---

def test_csp_strict_on_app_and_relaxed_on_docs(client):
    home = client.get('/')
    assert home.status_code == 200
    assert "cdn.jsdelivr.net" not in home.headers['Content-Security-Policy']
    assert "'unsafe-inline'" not in home.headers['Content-Security-Policy']
    assert home.headers.get('X-Frame-Options') == 'DENY'

    docs = client.get('/docs')
    assert docs.status_code == 200
    assert "cdn.jsdelivr.net" in docs.headers['Content-Security-Policy']

    cross = client.post('/api/v1/sessions', headers={'Sec-Fetch-Site': 'cross-site'})
    assert cross.status_code == 403


def test_random_mode_and_manual_vision_error_preserves_stage(client, image, monkeypatch):
    p = new(client)
    send(client, p + '/document', image)
    r = client.post(p + '/challenge?mode=RANDOM').json()
    assert r['mode'] in ('SMILE', 'BLINK')
    assert r['requested_mode'] == 'RANDOM'
    assert r['remaining_timeout'] > 0

    def no_face(img, document=False, preview=False):
        raise VisionError('LIVE_FACE_NOT_FOUND')

    monkeypatch.setattr(main.engine, 'face', no_face)
    m = send(client, p + '/capture', image)
    assert m.status_code == 200
    body = m.json()
    assert body['warning'] == 'LIVE_FACE_NOT_FOUND'
    assert body['stage'] == 'BASELINE'


def test_integration_result_auth_and_single_use(client, image, monkeypatch):
    monkeypatch.setattr(main, 's', replace(main.s, integration_token='secret-demo-token', result_single_use=True))
    p = new(client)
    send(client, p + '/document', image)
    headers = {'Authorization': 'Bearer secret-demo-token'}

    assert client.get(p + '/result', headers=headers).status_code == 409
    send(client, p + '/selfie', image)

    assert client.get(p + '/result', headers={'Authorization': 'Bearer wrong'}).status_code == 401
    first = client.get(p + '/result', headers=headers)
    assert first.status_code == 200
    assert first.json()['status'] == 'LOW_CONFIDENCE'

    second = client.get(p + '/result', headers=headers)
    assert second.status_code == 410


def test_rate_limit_and_image_size_limit(client, image, monkeypatch):
    monkeypatch.setattr(main, 's', replace(main.s, session_rate_limit_per_min=2, max_image_bytes=128))
    main.rate_hits.clear()
    assert client.post('/api/v1/sessions').status_code == 201
    r2 = client.post('/api/v1/sessions')
    assert r2.status_code == 201
    assert client.post('/api/v1/sessions').status_code == 429

    p = '/api/v1/sessions/' + r2.json()['session_id']
    big = b'x' * 200
    assert client.post(p + '/document', content=big, headers={'Content-Type': 'image/jpeg'}).status_code == 413


@pytest.mark.integration
def test_real_models_checksum_and_engine_load():
    report = verify_models()
    assert all(item['ok'] for item in report.values())
    engine = Engine(Settings())
    engine.load()
    assert engine.detector is not None
    assert engine.recognizer is not None
    assert engine.landmarker is not None


def test_frontend_static_assets_and_dom_ids(client):
    from pathlib import Path
    import re

    for route in ('/', '/static/style.css', '/static/app.js', '/static/js/api.js', '/static/js/messages.js'):
        assert client.get(route).status_code == 200

    html = Path('frontend/index.html').read_text(encoding='utf-8')
    js = Path('frontend/app.js').read_text(encoding='utf-8')
    html_ids = set(re.findall(r'id="([^"]+)"', html))
    js_refs = set(re.findall(r"\$\('([^']+)'\)", js))
    assert not (js_refs - html_ids), f'Missing DOM IDs referenced in app.js: {js_refs - html_ids}'
    # Strict CSP compliance: no inline style attributes in index.html
    assert 'style="' not in html


def test_inclusive_smile_allows_closed_eyes_end_to_end(client, image):
    s = Settings()
    a = np.array([1.0, 0.0], dtype=np.float32)
    c = GuidedChallenge(mode='SMILE', allow_closed_eyes=True, started=0.0)
    # Eyes closed throughout the entire flow (e.g. blind user)
    c.feed(Observation(0.0, 0.85, 0.85, 0.0), a, s, 1.0)
    c.feed(Observation(0.0, 0.85, 0.85, 0.0), a, s, 1.2)
    assert c.stage == 'SMILE'
    c.feed(Observation(0.0, 0.85, 0.85, 0.45), a, s, 1.4)
    c.feed(Observation(0.0, 0.85, 0.85, 0.1), a, s, 1.6)
    assert c.stage == 'STABLE' and c.active_passed
    for t in (1.8, 2.1, 2.4, 2.9, 3.4):
        c.feed(Observation(0.0, 0.85, 0.85, 0.0), a, s, t, quality={'passed': True, 'sharpness': 90.0})
    assert c.ready and c.active_passed

    p = new(client)
    send(client, p + '/document', image)
    res = client.post(p + '/challenge?mode=SMILE&allow_closed_eyes=true').json()
    assert res['allow_closed_eyes'] is True and res['mode'] == 'SMILE'


def test_document_probe_and_ocr_expiration_and_calibration(client, image, monkeypatch):
    from datetime import date
    from scripts.calibrate import evaluate_thresholds

    p = new(client)
    probe_ok = send(client, p + '/document-probe', image).json()
    assert probe_ok['ready'] is True and probe_ok['warning'] is None

    send(client, p + '/document', image)
    sid = p.split('/')[-1]
    assert main.sessions[sid].doc is not None

    # Failed probe must NOT clear already-accepted document
    monkeypatch.setattr(main.engine, 'face', lambda *a, **kw: (_ for _ in ()).throw(VisionError('DOCUMENT_FACE_NOT_FOUND')))
    probe_fail = send(client, p + '/document-probe', image).json()
    assert probe_fail['ready'] is False and probe_fail['warning'] == 'DOCUMENT_FACE_NOT_FOUND'
    assert main.sessions[sid].doc is not None

    # Invalid expected_id rejected
    assert client.post(p + '/document?expected_id=123', content=image, headers={'Content-Type': 'image/png'}).status_code == 422

    # OCR expiration & expected ID matching
    sample_valid = 'FECHA DE VENCIMIENTO\n11 MAY 2033\n0100000009'
    parsed = parse_ocr_text(sample_valid, expected_id='0100000009', today=date(2026, 12, 18))
    assert parsed['expiration_date'] == '2033-05-11'
    assert parsed['is_expired'] is False
    assert parsed['id_matches_expected'] is True

    sample_exp = 'FECHA DE VENCIMIENTO: 01 ENE 2020\n0100000009'
    parsed_exp = parse_ocr_text(sample_exp, expected_id='3000000004', today=date(2026, 12, 18))
    assert parsed_exp['expiration_date'] == '2020-01-01'
    assert parsed_exp['is_expired'] is True
    assert parsed_exp['id_matches_expected'] is False

    # Calibration FAR/FRR helper
    rows = evaluate_thresholds([0.70, 0.80], [0.20, 0.35])
    row_50 = next(r for r in rows if r['threshold'] == 0.50)
    assert row_50['FAR'] == 0.0 and row_50['FRR'] == 0.0


def test_proxy_forwarded_host_and_engine_pool_setting(client, monkeypatch):
    # Reverse proxy / tunnel with X-Forwarded-Host should allow matching Origin
    ok = client.post(
        '/api/v1/sessions',
        headers={
            'Host': '127.0.0.1:8000',
            'X-Forwarded-Host': 'demo.utpl.edu.ec',
            'Origin': 'https://demo.utpl.edu.ec',
        },
    )
    assert ok.status_code == 201

    bad = client.post(
        '/api/v1/sessions',
        headers={
            'Host': '127.0.0.1:8000',
            'X-Forwarded-Host': 'demo.utpl.edu.ec',
            'Origin': 'https://evil.example.com',
        },
    )
    assert bad.status_code == 403

    monkeypatch.setenv('ENGINE_POOL_SIZE', '0')
    with pytest.raises(ValueError):
        Settings.load()
    monkeypatch.setenv('ENGINE_POOL_SIZE', '3')
    assert Settings.load().engine_pool_size == 3


def test_websocket_binary_frame_streaming(client, image):
    p = new(client)
    sid = p.split('/')[-1]
    send(client, p + '/document', image)
    client.post(p + '/challenge?mode=SMILE')

    with client.websocket_connect(f'/api/v1/sessions/{sid}/ws') as ws:
        ws.send_bytes(image)
        msg = ws.receive_json()
        assert msg['stage'] == 'SMILE'
        assert msg['processing_ms'] >= 0


def test_enhance_document_exposure_lifts_glare_darkened_card():
    from app.vision import enhance_document_exposure

    dark_card = np.full((120, 120, 3), 38, dtype=np.uint8)
    lifted = enhance_document_exposure(dark_card, 38.0)
    mean_lifted = float(lifted.mean())
    assert 95.0 <= mean_lifted <= 160.0





