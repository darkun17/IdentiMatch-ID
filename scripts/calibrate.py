"""Offline biometric threshold calibration utility for consented UTPL lab samples.

Usage:
    python scripts/calibrate.py --pairs path/to/pairs.csv

CSV columns:
    doc_path,selfie_path,same_person
    samples/u1_doc.jpg,samples/u1_selfie.jpg,1
    samples/u1_doc.jpg,samples/u2_selfie.jpg,0

Images are processed in memory; no photos or embeddings are written to disk.
"""

from pathlib import Path
import argparse
import csv
import sys
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.config import Settings
from app.vision import Engine, VisionError, cosine, decode


def evaluate_thresholds(genuine: list[float], impostor: list[float]) -> list[dict]:
    rows = []
    for thr in np.arange(0.30, 0.76, 0.05):
        t = round(float(thr), 2)
        far = sum(s >= t for s in impostor) / len(impostor) if impostor else 0.0
        frr = sum(s < t for s in genuine) / len(genuine) if genuine else 0.0
        rows.append({'threshold': t, 'FAR': round(far, 4), 'FRR': round(frr, 4)})
    return rows


def main() -> int:
    parser = argparse.ArgumentParser(description='Calibrate cosine thresholds on consented pairs.')
    parser.add_argument('--pairs', required=True, help='CSV file with doc_path,selfie_path,same_person')
    args = parser.parse_args()

    csv_path = Path(args.pairs)
    if not csv_path.is_file():
        print(f'Archivo no encontrado: {csv_path}')
        return 1

    s = Settings.load()
    engine = Engine(s)
    engine.load()

    genuine: list[float] = []
    impostor: list[float] = []
    skipped = 0

    with csv_path.open('r', encoding='utf-8-sig', newline='') as f:
        for row in csv.DictReader(f):
            try:
                doc_img = decode(Path(row['doc_path']).read_bytes(), s)
                selfie_img = decode(Path(row['selfie_path']).read_bytes(), s)
                doc_face = engine.face(doc_img, document=True)
                selfie_face = engine.face(selfie_img, document=False)
                if not doc_face.quality['passed'] or not selfie_face.quality['passed']:
                    skipped += 1
                    continue
                score = cosine(doc_face.embedding, selfie_face.embedding)
                if str(row['same_person']).strip().lower() in ('1', 'true', 'yes', 'si'):
                    genuine.append(score)
                else:
                    impostor.append(score)
            except (OSError, VisionError, KeyError):
                skipped += 1

    print(f'Pares genuinos validos : {len(genuine)}')
    print(f'Pares impostores validos: {len(impostor)}')
    print(f'Omitidos (calidad/error): {skipped}\n')

    if genuine:
        print(f'Genuinos  -> min={min(genuine):.4f}  mediana={np.median(genuine):.4f}  max={max(genuine):.4f}')
    if impostor:
        print(f'Impostores-> min={min(impostor):.4f}  mediana={np.median(impostor):.4f}  max={max(impostor):.4f}')

    if genuine or impostor:
        print('\nUmbral |   FAR   |   FRR')
        print('-------+---------+--------')
        for r in evaluate_thresholds(genuine, impostor):
            print(f" {r['threshold']:0.2f}  | {r['FAR']:7.2%} | {r['FRR']:6.2%}")

    return 0


if __name__ == '__main__':
    raise SystemExit(main())
