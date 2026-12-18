"""Local environment and model diagnostic utility for UTPL Identity Demo.

Runs privacy-safe checks (no user images, no PII) and reports readiness.
"""

from pathlib import Path
import importlib
import platform
import shutil
import struct
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.download_models import verify_models


def check(label: str, ok: bool, detail: str) -> bool:
    mark = 'OK  ' if ok else 'FAIL'
    print(f'[{mark}] {label}: {detail}')
    return ok


def main() -> int:
    all_ok = True
    py_ver = sys.version_info
    bits = struct.calcsize('P') * 8
    all_ok &= check(
        'Python',
        py_ver[:2] == (3, 11) and bits == 64,
        f'{platform.python_version()} ({bits}-bit)',
    )

    for pkg in ('fastapi', 'uvicorn', 'numpy', 'cv2', 'mediapipe', 'PIL'):
        try:
            mod = importlib.import_module(pkg)
            ver = getattr(mod, '__version__', 'installed')
            check(f'Modulo {pkg}', True, str(ver))
        except Exception as exc:
            all_ok &= check(f'Modulo {pkg}', False, type(exc).__name__)

    try:
        from app.config import Settings

        s = Settings.load()
        check('Configuracion (.env)', True, f'host={s.host} port={s.port} ocr={s.ocr_enabled}')
    except Exception as exc:
        all_ok &= check('Configuracion (.env)', False, str(exc))
        s = None

    model_report = verify_models()
    for name, info in model_report.items():
        all_ok &= check(
            f'Modelo {name}',
            info['ok'],
            f"{info['reason']} ({info.get('size', 0):,} bytes)",
        )

    if s is not None:
        if s.ocr_enabled:
            tess = shutil.which(s.tesseract_cmd) or (s.tesseract_cmd if Path(s.tesseract_cmd).is_file() else None)
            all_ok &= check('Tesseract OCR', bool(tess), str(tess or 'No encontrado en PATH'))
        else:
            check('Tesseract OCR', True, 'Deshabilitado (OCR_ENABLED=false)')

        try:
            from app.vision import Engine

            started = time.perf_counter()
            Engine(s).load()
            elapsed_ms = (time.perf_counter() - started) * 1000
            check('Carga de motor (YuNet/SFace/MediaPipe)', True, f'{elapsed_ms:.0f} ms')
        except Exception as exc:
            all_ok &= check('Carga de motor (YuNet/SFace/MediaPipe)', False, str(exc))

    print('\nResultado general:', 'LISTO' if all_ok else 'REVISAR ERRORES')
    return 0 if all_ok else 1


if __name__ == '__main__':
    raise SystemExit(main())
