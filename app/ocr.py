from datetime import date
import re
import subprocess
import cv2
import numpy as np
from .config import Settings

VALID_PROVINCES = set(range(1, 25)) | {30}

SPANISH_MONTHS = {
    'ENE': 1, 'FEB': 2, 'MAR': 3, 'ABR': 4, 'MAY': 5, 'JUN': 6,
    'JUL': 7, 'AGO': 8, 'SEP': 9, 'SET': 9, 'OCT': 10, 'NOV': 11, 'DIC': 12,
}


def valid_ec_id(v: str) -> bool:
    """Validate Ecuadorian citizen ID (cédula) format and Mod-10 checksum.

    Supports province codes 01..24 and 30 (Ecuadorians registered abroad).
    """
    if len(v) != 10 or not v.isascii() or not v.isdigit():
        return False
    province = int(v[:2])
    third = int(v[2])
    if province not in VALID_PROVINCES or third > 5:
        return False
    total = 0
    for idx, ch in enumerate(v[:9]):
        digit = int(ch)
        if idx % 2 == 0:
            doubled = digit * 2
            total += doubled - 9 if doubled > 9 else doubled
        else:
            total += digit
    check = (10 - total % 10) % 10
    return check == int(v[-1])


def _parse_date_token(text: str) -> date | None:
    m_alpha = re.search(r'\b(\d{1,2})\s+([A-ZÁÉÍÓÚ]{3})\s+(20\d{2}|19\d{2})\b', text.upper())
    if m_alpha:
        day, mon_str, year = int(m_alpha[1]), m_alpha[2], int(m_alpha[3])
        mon = SPANISH_MONTHS.get(mon_str)
        if mon:
            try:
                return date(year, mon, day)
            except ValueError:
                return None
    m_num = re.search(r'\b(\d{1,2})[/\-](\d{1,2})[/\-](20\d{2}|19\d{2})\b', text)
    if m_num:
        day, mon, year = int(m_num[1]), int(m_num[2]), int(m_num[3])
        try:
            return date(year, mon, day)
        except ValueError:
            return None
    return None


def extract_expiration_date(lines: list[str]) -> date | None:
    """Locate 'FECHA DE VENCIMIENTO' / 'VENCIMIENTO' on Ecuadorian ID cards and parse its date."""
    for idx, line in enumerate(lines):
        if re.search(r'VENCIMIENTO|EXPIRACI[OÓ]N|CADUCIDAD', line, re.I):
            found = _parse_date_token(line)
            if found:
                return found
            if idx + 1 < len(lines):
                found = _parse_date_token(lines[idx + 1])
                if found:
                    return found
    return None


def preprocess_for_ocr(img: np.ndarray) -> np.ndarray:
    """Lightweight contrast normalization to improve Tesseract legibility on ID photos."""
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY) if img.ndim == 3 else img
    h, w = gray.shape[:2]
    if max(h, w) < 900:
        scale = min(2.0, 900.0 / max(1, max(h, w)))
        gray = cv2.resize(gray, (round(w * scale), round(h * scale)), interpolation=cv2.INTER_CUBIC)
    clahe = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8))
    return clahe.apply(gray)


def parse_ocr_text(text: str, expected_id: str | None = None, today: date | None = None) -> dict:
    """Extract candidate Ecuadorian ID numbers, names, expiration, and MRZ hints."""
    ids = list(dict.fromkeys(re.findall(r'(?<!\d)\d{10}(?!\d)', text)))
    mrz_match = re.search(r'IDECU[A-Z0-9<]{10,}', text.replace(' ', ''))
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    names: dict[str, str] = {}
    for idx, line in enumerate(lines):
        match = re.match(r'^(APELLIDOS|NOMBRES)\s*[:.]?\s*(.*)$', line, re.I)
        if match:
            candidate = (match[2] or (lines[idx + 1] if idx + 1 < len(lines) else '')).strip()
            if candidate and re.fullmatch(r"[A-Za-zÁÉÍÓÚÜÑáéíóúüñ '\-]+", candidate):
                names[match[1].lower()] = candidate

    exp_date = extract_expiration_date(lines)
    ref_day = today or date.today()

    payload: dict = {
        'status': 'EXTRACTED' if (ids or names or mrz_match or exp_date) else 'NO_FIELDS',
        'id_candidates': [{'value': v, 'checksum_valid': valid_ec_id(v)} for v in ids[:3]],
        **names,
        'verified': False,
    }
    if mrz_match:
        payload['mrz_detected'] = True
    if exp_date is not None:
        payload['expiration_date'] = exp_date.isoformat()
        payload['is_expired'] = exp_date < ref_day
    if expected_id:
        clean_expected = expected_id.strip()
        payload['id_matches_expected'] = clean_expected in ids if ids else None
    return payload


def read_document(img: np.ndarray, s: Settings, expected_id: str | None = None) -> dict:
    if not s.ocr_enabled:
        return {'status': 'DISABLED'}
    try:
        prepared = preprocess_for_ocr(img)
        ok, buf = cv2.imencode('.png', prepared)
        if not ok:
            return {'status': 'FAILED'}
        out = subprocess.run(
            [s.tesseract_cmd, 'stdin', 'stdout', '-l', s.ocr_language, '--psm', '6'],
            input=buf.tobytes(),
            capture_output=True,
            timeout=12,
            check=True,
        ).stdout.decode('utf-8', 'replace')
        return parse_ocr_text(out, expected_id=expected_id)
    except (OSError, subprocess.SubprocessError):
        return {'status': 'UNAVAILABLE'}
