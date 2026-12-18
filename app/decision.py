from .config import Settings

DECISION_LABELS = {
    'MATCH': 'APROBADO',
    'NO_MATCH': 'RECHAZADO',
    'LOW_CONFIDENCE': 'EN REVISION',
}


def decide(
    score: float | None,
    s: Settings,
    live: bool,
    quality: bool = True,
    reason: str | None = None,
) -> dict:
    if not quality or score is None:
        status = 'LOW_CONFIDENCE'
        code = reason or 'QUALITY_INSUFFICIENT'
    elif score < s.review_threshold:
        status = 'NO_MATCH'
        code = 'FACE_MISMATCH'
    elif not live:
        status = 'LOW_CONFIDENCE'
        code = reason or 'LIVENESS_NOT_VERIFIED'
    elif score < s.match_threshold:
        status = 'LOW_CONFIDENCE'
        code = 'SIMILARITY_REVIEW'
    else:
        status = 'MATCH'
        code = 'BASIC_VERIFICATION_PASSED'

    return {
        'status': status,
        'decision': DECISION_LABELS[status],
        'validado': status == 'MATCH',
        'similarity_score': round(score, 4) if score is not None else None,
        'similarity_metric': 'cosine',
        'thresholds': {'match': s.match_threshold, 'review': s.review_threshold},
        'reason_code': code,
        'assurance_level': 'SIMULATOR_BASIC',
        'document_authenticity': 'NOT_VERIFIED',
        'pad_status': 'NOT_EXECUTED',
    }
