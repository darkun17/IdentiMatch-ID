export const MESSAGES = {
  MODELS_NOT_INSTALLED: 'Faltan los modelos. Ejecuta setup.bat o scripts/download_models.py.',
  MODEL_LOAD_FAILED: 'No se pudieron cargar los modelos. Ejecuta scripts/doctor.py para revisar la instalación.',
  DOCUMENT_FACE_NOT_FOUND: 'No detectamos un rostro claro en la cédula. Evita reflejos o usa una foto más nítida.',
  MULTIPLE_DOCUMENT_FACES: 'No pudimos distinguir el retrato principal. Encuadra solo la cédula, de frente y sin reflejos.',
  LIVE_FACE_NOT_FOUND: 'Coloca tu rostro frente a la cámara.',
  MULTIPLE_LIVE_FACES: 'Debe aparecer un único rostro frente a la cámara.',
  FACE_TOO_SMALL: 'Acércate un poco más a la cámara.',
  FACE_CROPPED: 'Aléjate ligeramente para ver todo tu rostro.',
  LOW_LIGHT: 'Busca más luz frente a ti y evita ventanas detrás.',
  OVEREXPOSED: 'Hay exceso de luz o reflejos. Suaviza la iluminación.',
  LOW_SHARPNESS: 'La imagen está borrosa. Mantén la cámara firme.',
  FACE_DISTANCE: 'Ajusta tu distancia hasta encajar dentro del óvalo.',
  FACE_TOO_FAR: 'Acércate un poco más a la cámara.',
  FACE_TOO_NEAR: 'Aléjate un poco de la cámara.',
  FACE_NOT_CENTERED: 'Centra tu rostro dentro de la guía.',
  MOVE_LEFT: 'Mueve tu rostro un poco a la izquierda.',
  MOVE_RIGHT: 'Mueve tu rostro un poco a la derecha.',
  MOVE_UP: 'Sube un poco tu rostro.',
  MOVE_DOWN: 'Baja un poco tu rostro.',
  FACE_NOT_FRONTAL: 'Mira directamente de frente a la cámara.',
  HEAD_TILTED: 'Endereza ligeramente la cabeza.',
  IMAGE_SIZE_INVALID: 'Imagen vacía, demasiado grande o de dimensiones no permitidas.',
  IMAGE_FORMAT_INVALID: 'Selecciona una imagen JPG, PNG o WEBP válida.',
  SESSION_EXPIRED: 'La sesión expiró. Inicia una nueva verificación.',
  CHALLENGE_EXPIRED: 'Se agotó el tiempo de la prueba de vida.',
  IDENTITY_CONTINUITY_FAILED: 'No se pudo confirmar la continuidad del rostro.',
  FACE_MISMATCH: 'La similitud facial es inferior al umbral de rechazo.',
  LIVENESS_NOT_VERIFIED: 'La coincidencia facial no acredita por sí sola prueba de vida. Se requiere revisión.',
  SIMILARITY_REVIEW: 'El puntaje se encuentra en el intervalo de revisión manual.',
  BASIC_VERIFICATION_PASSED: 'Coincidencia facial y prueba de vida básica superadas.',
  QUALITY_INSUFFICIENT: 'La calidad no permite una comparación fiable.',
  SERVICE_ERROR: 'Error técnico del servicio. Intenta nuevamente.',
  NETWORK_TIMEOUT: 'La solicitud tardó demasiado. Verifica tu conexión e intenta nuevamente.',
  SESSION_LIMIT: 'Demasiadas sesiones activas en este momento. Intenta de nuevo en unos segundos.',
  RATE_LIMITED: 'Demasiadas solicitudes consecutivas. Espera un momento antes de reintentar.',
  LANDMARKS_UNAVAILABLE: 'No se pudieron evaluar los gestos. Prueba sonreír o usa el modo accesible.',
  CAPTURE_REQUIRED: 'Primero toma una fotografía.',
  RESULT_ALREADY_CONSUMED: 'El resultado ya fue consultado previamente.',
};

export const STAGE_LABELS = {
  BASELINE: 'Ubica tu rostro dentro del óvalo',
  BLINK: 'Cierra los ojos un momento',
  SMILE: 'Sonríe ligeramente',
  STABLE: 'Perfecto, quédate quieto',
  COUNTDOWN: 'Mantente quieto, tomando foto',
  CAPTURE_READY: 'Fotografía capturada',
};

export const MODE_LABELS = {
  SMILE: 'sonrisa',
  BLINK: 'parpadeo',
  RANDOM: 'aleatorio (servidor)',
  ACCESSIBLE: 'sin gestos (revisión asistida)',
};

export const CAPTURE_MODE_LABELS = {
  CAMERA_AUTO: 'Automática',
  CAMERA_MANUAL: 'Manual',
  UPLOAD: 'Selfie subida',
};

export const DIRECTION_MAP = {
  MOVE_LEFT: 'left',
  MOVE_RIGHT: 'right',
  MOVE_UP: 'up',
  MOVE_DOWN: 'down',
};

export const explain = (code) => MESSAGES[code] || code || '';

export const CUE_ICONS = {
  camera:
    '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M4 8a2 2 0 0 1 2-2h2l1.4-2h5.2L16 6h2a2 2 0 0 1 2 2v9a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2V8z"/><circle cx="12" cy="12.5" r="3.2"/></svg>',
  face:
    '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="9"/><circle cx="9" cy="10" r="1" fill="currentColor"/><circle cx="15" cy="10" r="1" fill="currentColor"/><path d="M9.5 15h5"/></svg>',
  smile:
    '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="9"/><circle cx="9" cy="10" r="1" fill="currentColor"/><circle cx="15" cy="10" r="1" fill="currentColor"/><path d="M8.5 14.2c1 1.8 2.2 2.6 3.5 2.6s2.5-.8 3.5-2.6"/></svg>',
  blink:
    '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="9"/><path d="M7.5 10.5c1 1 2 1 3 0M13.5 10.5c1 1 2 1 3 0"/><path d="M9.5 15h5"/></svg>',
  warn:
    '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><path d="M12 4 3 19h18L12 4z"/><path d="M12 10v4"/><circle cx="12" cy="16.5" r=".7" fill="currentColor"/></svg>',
  check:
    '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="m5 12.5 4.5 4.5L19 7.5"/></svg>',
  cross:
    '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><path d="M6 6l12 12M18 6 6 18"/></svg>',
};
