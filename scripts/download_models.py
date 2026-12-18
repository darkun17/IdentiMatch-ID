from pathlib import Path
import hashlib
import shutil
import urllib.request

ROOT = Path(__file__).resolve().parents[1] / 'models'
BASE = 'https://media.githubusercontent.com/media/opencv/opencv_zoo/main/models/'

MODELS = {
    'face_detection_yunet_2023mar.onnx': (
        BASE + 'face_detection_yunet/face_detection_yunet_2023mar.onnx',
        100_000,
        '8f2383e4dd3cfbb4553ea8718107fc0423210dc964f9f4280604804ed2552fa4',
    ),
    'face_recognition_sface_2021dec.onnx': (
        BASE + 'face_recognition_sface/face_recognition_sface_2021dec.onnx',
        30_000_000,
        '0ba9fbfa01b5270c96627c4ef784da859931e02f04419c829e83484087c34e79',
    ),
    'face_landmarker.task': (
        'https://storage.googleapis.com/mediapipe-models/face_landmarker/face_landmarker/float16/1/face_landmarker.task',
        1_000_000,
        '64184e229b263107bc2b804c6625db1341ff2bb731874b0bcc2fe6544e0bc9ff',
    ),
}


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open('rb') as f:
        for chunk in iter(lambda: f.read(1 << 20), b''):
            h.update(chunk)
    return h.hexdigest()


def verify_models(models_dir: Path = ROOT) -> dict[str, dict]:
    report: dict[str, dict] = {}
    for name, (_, minimum, expected_sha) in MODELS.items():
        dest = models_dir / name
        if not dest.is_file():
            report[name] = {'ok': False, 'reason': 'MISSING'}
            continue
        size = dest.stat().st_size
        digest = sha256_file(dest)
        ok = size >= minimum and digest == expected_sha
        report[name] = {
            'ok': ok,
            'size': size,
            'sha256': digest,
            'expected_sha256': expected_sha,
            'reason': 'OK' if ok else ('SIZE_MISMATCH' if size < minimum else 'SHA256_MISMATCH'),
        }
    return report


def main() -> None:
    ROOT.mkdir(exist_ok=True)
    for name, (url, minimum, expected_sha) in MODELS.items():
        dest = ROOT / name
        temp = dest.with_suffix(dest.suffix + '.part')
        needs_download = not dest.is_file() or dest.stat().st_size < minimum or sha256_file(dest) != expected_sha
        if needs_download:
            print('Descargando', name, flush=True)
            try:
                req = urllib.request.Request(url, headers={'User-Agent': 'UTPL-Identity-Demo/3.2'})
                with urllib.request.urlopen(req, timeout=120) as response, temp.open('wb') as f:
                    shutil.copyfileobj(response, f)
                if temp.stat().st_size < minimum:
                    raise RuntimeError(f'Descarga incompleta o puntero Git LFS: {name}')
                digest = sha256_file(temp)
                if digest != expected_sha:
                    raise RuntimeError(f'Checksum SHA-256 invalido para {name}: {digest}')
                temp.replace(dest)
            finally:
                temp.unlink(missing_ok=True)
        digest = sha256_file(dest)
        print(name, dest.stat().st_size, 'bytes; SHA256 OK:', digest)
    print('Modelos verificados y disponibles. Ejecute run.py')


if __name__ == '__main__':
    main()
