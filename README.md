# UTPL Identity Demo 3.2 — Captura guiada, validaciones reforzadas y diagnóstico

Demostración local para Windows. **No es un sistema productivo de identidad ni un equivalente de Face ID**. La webcam RGB no mide profundidad, y la prueba de vida activa básica no certifica detección de ataques de presentación (PAD). No valida autenticidad documental ni identidad ante el Registro Civil. Utiliza únicamente documentos propios o muestras autorizadas. No emplear `validado` para aprobar matrículas, accesos u operaciones institucionales.

## Cambios 3.2

- **Concurrencia y seguridad:** locks por sesión (el OCR o decodificación ya no bloquean otras sesiones), límite de tasa por IP al crear sesiones (`SESSION_RATE_LIMIT_PER_MIN`), CSP estricta en la aplicación principal (`/`), protección `Sec-Fetch-Site` y opción de lectura única para resultados de integración (`RESULT_SINGLE_USE`).
- **Validaciones biométricas y documentales:** pose 3D con MediaPipe (`MAX_PITCH_DEG`, `MAX_ROLL_DEG`), exigencia de ojos abiertos también al finalizar `SMILE`, selección del mejor cuadro estable (*Best-Frame Selection*), modo `RANDOM` decidido por el servidor, tolerancia de borde (`FACE_CROP_TOLERANCE`), auto-rotación en documentos (90°/180°/270°), selección robusta de retrato principal descentrado, recortes de vista previa balanceados y soporte de provincia `30` + preprocesado/MRZ en OCR ecuatoriano.
- **Diseño y UX:** hoja de estilos unificada y limpia, módulos ES (`frontend/js/`), Drag & Drop + pegado `Ctrl+V` y redimensionado automático de fotos móviles en cliente, selector de cámara, guía visual de gestos, contador de tiempo restante, botón directo de reintento tras expiración, escala de similitud `[0, 1]` más legible y exportación de reporte técnico JSON sin imágenes.
- **Comprobaciones y diagnóstico:** verificación SHA-256 en `scripts/download_models.py`, herramienta `scripts/doctor.py`, `HEALTHCHECK` en Dockerfile y suite ampliada con pruebas unitarias, de seguridad y de carga real de modelos (`pytest`).

## Actualizar una instalación 3.0 que ya funciona (recomendado)

1. Cerrar el servidor anterior con Ctrl+C. Hacer una copia de seguridad del proyecto actual, de `.env` y de los archivos personalizados.
2. Descomprimir este ZIP en una carpeta temporal. Copiar las carpetas `app`, `frontend`, `tests`, y los archivos `UTPL.Identity.pyproj`, `setup.bat`, `.env.example`, `README.md` a la **carpeta original** del proyecto, aceptando reemplazar archivos. No borrar la carpeta original.
3. Conservar `.venv`, `models`, `.env` y las versiones de librerías que ya funcionan en tu equipo. No ejecutar setup si ya funciona el motor. Los nuevos parámetros tienen valores predeterminados en Python aunque no aparezcan en el `.env` antiguo. Consultar `.env.example` para ajustarlos.
4. Ejecutar `start.bat`. Abrir `http://localhost:8000/api/v1/health` y comprobar `ready: true`; luego `http://localhost:8000` y Ctrl+F5. Comprobar que la cabecera diga DEMO 3.1.
5. Si se prefiere ejecutar en una carpeta nueva sin reinstalar, copiar `models` a la nueva carpeta y ejecutar desde ella el Python del entorno original con ruta absoluta: `"C:\ruta\anterior\.venv\Scripts\python.exe" run.py`. No mover ni copiar `.venv`: los entornos virtuales no son portátiles. No usar simultáneamente dos servidores en el puerto 8000.

## Cambios 3.1

- Cámara centrada, máscara oscura y desenfoque visual exterior al óvalo; el video enviado al backend no cambia. Avisos dentro de la cámara y opciones plegables. Voz opcional: solo voces locales en español disponibles en el dispositivo.
- El cálculo de distancia usa el lado corto de la imagen, mantiene mínimos absolutos de píxeles y controla altura excesiva. Mensajes distintos para acercarse y alejarse. No se modificaron umbrales de similitud, continuidad, gestos ni mínimos de nitidez.
- El tiempo de estabilidad continúa en 1.5 s; el conteo predeterminado baja de 3 a 2 s. Si conservas `.env` de V3.0, cambia exclusivamente `GUIDED_COUNTDOWN_SECONDS=2` si aparece con valor 3. La espera mínima tras el gesto pasa de 4.5 a 3.5 s, sin contar el procesamiento.
- Una petición a la vez, se omiten cuadros repetidos, se elimina la espera fija adicional y se respeta el intervalo mínimo del servidor. Panel de calidad: frecuencia efectiva, latencia de respuesta y tiempo de servidor. No se afirma una mejora de FPS hasta medir en Windows.
- El estado final de captura automática se actualiza antes de mostrar la previsualización. El modo manual o accesible no acredita por sí solo liveness. La versión no implementa PAD, selección del mejor frame ni alineación visual de la selfie en el resultado.

## Prueba desde teléfono o tablet en la red local

La cámara en Chrome/Edge/Safari requiere un contexto seguro. `localhost` funciona en el mismo equipo; en un celular `localhost` apunta al celular, no a Windows. No basta con abrir `http://IP:8000` desde otro equipo. Para una prueba controlada, preparar un certificado TLS confiable para el nombre/IP del PC, instalar la confianza en el dispositivo de pruebas y ejecutar desde CMD (rutas de certificados de ejemplo; no incluidos):

```bat
.venv\Scripts\python.exe -m uvicorn app.main:app --host 0.0.0.0 --port 8443 --ssl-certfile certs\local.crt --ssl-keyfile certs\local.key --no-access-log
```

Abrir `https://IP-O-NOMBRE-DEL-PC:8443` (el nombre/IP debe coincidir con el certificado). Usar red de laboratorio privada y firewall limitado a dispositivos de prueba, sin publicar en Internet. El servidor demo no tiene autenticación de usuarios institucionales. Cerrar al terminar. No desactivar las protecciones del navegador ni instalar certificados desconocidos. Para producción se requiere despliegue institucional con HTTPS, autenticación y controles de seguridad adicionales.

## Instalación desde cero

- Python 3.11 x64, Chrome o Edge, webcam con permiso, Visual Studio con desarrollo de Python (opcional). Internet para instalar dependencias y descargar modelos originales.
- Ejecutar `setup.bat` desde CMD. Se intenta el lanzador `py -3.11` y se usa `python` 3.11 x64 si no está registrado. Descarga YuNet, SFace y Face Landmarker al directorio `models`.
- Si `import mediapipe` falla por DLL, instalar/reparar Microsoft Visual C++ Redistributable x64 oficial y comprobar ` .venv\Scripts\python.exe -c "import mediapipe; print(mediapipe.__version__)"` (sin espacio inicial). La versión fijada en requirements es la del proyecto 2.0; conserva la que ya hayas validado en Windows. No deshabilitar MediaPipe para forzar aprobaciones.
- `start.bat` o abrir `UTPL.Identity.pyproj`, seleccionar `.venv\Scripts\python.exe`, iniciar `run.py` con F5. Sitio `http://localhost:8000`, Swagger `/docs`.
- Docker es opcional; para cámara local, abrir en localhost. No exponer la aplicación en Internet sin controles institucionales adicionales.

## Flujo

1. Consentimiento. Cédula frontal, subida JPG/PNG/WEBP estático o cámara. El backend selecciona el retrato principal si detecta exactamente dos rostros y el segundo es claramente menor y está a la derecha, con separación suficiente. No se descarta por tamaño un retrato ambiguo. Confirma visualmente el recorte antes de avanzar. Esta heurística es específica del diseño observado, no un clasificador documental ni un validador de autenticidad.
2. Selecciona sonrisa (predeterminada, más fácil de sostener en una cámara lenta), un parpadeo, o modo accesible sin gesto. Webcam en espejo, instrucciones grandes, óvalo, 48 segmentos y progreso en función de la fase real (no escaneo 3D). El servidor evalúa un rostro, calidad, centrado, yaw aproximado, continuidad y el gesto. No pide giros complejos. Para parpadear, mantener los ojos cerrados brevemente hasta que se solicite abrirlos; para sonrisa, mantener una sonrisa suave hasta que se indique relajarla. El modo accesible mide variación de rasgos como señal de movimiento, no como demostración de liveness. Los sonidos de cuenta regresiva son opcionales y están apagados por defecto.
3. Tras el gesto, requiere 1.5 segundos de muestras frontales estables y cuenta regresiva 2-1 (configurable), que se reinicia si se pierde la calidad, pose o continuidad temporal. En modo accesible, la captura automática también requiere observar variación de rasgos; si no ocurre, usar la captura manual. La fotografía final se presenta con Usar esta foto / Repetir foto. La selección manual antes de completar los requisitos de liveness conduce a revisión si la similitud es suficiente; no convierte un gesto no verificado en aprobado. Una selfie subida permite comparar, pero nunca acredita liveness.
4. Resultado: Identidad verificada (demo), Revisión manual sugerida, No coincide. Similitud coseno [-1,1] no es probabilidad. Métricas técnicas desplegables. Reiniciar limpia la sesión. No se almacena ninguna fotografía en disco por la aplicación.

## Calibración y webcams

`app/config.py` lee `.env`. Reiniciar tras cambios. Umbrales experimentales sin validación poblacional UTPL: MATCH 0.60, REVIEW 0.40, CONTINUITY 0.40; no se cambiaron frente a V2. Tamaño mínimo rostro de documento 65 px, selfie 140 px; brillo, nitidez y saturación conservados. No se recomienda reducir umbrales para compensar una webcam deficiente. Acercar rostro, iluminar frontalmente y evitar contraluz/reflejos. Ver calidad y resolución real desde el panel desplegable.

`LIVE_ANALYSIS_MAX_SIDE=640` limita imagen de análisis YuNet/MediaPipe (no amplía capturas pequeñas). La calidad y la alineación SFace se obtienen de la imagen recibida, hasta 1280 px para video; documento hasta 1600 px. Reduce trabajo de CPU, pero el rendimiento no se ha medido en el equipo Windows. No se incorporó MediaPipe Web para evitar duplicar modelos e inferencia: el backend recibe una petición por vez. Si pierde gestos, usa sonrisa o modo accesible. `GUIDED_MAX_GAP=1.8` limita separación entre muestras; no se inventan frames perdidos. `GUIDED_STABLE_SECONDS=1.5`, `GUIDED_COUNTDOWN_SECONDS=2`, `GUIDED_BASELINE_FRAMES=3`, `SMILE_PEAK=0.55`, `SMILE_RELEASE=0.30`, `GUIDED_MOTION_DELTA=0.025`. `BLINK_COUNT`, `TURN_DELTA` y `HOLD_FRAMES` corresponden a la antigua máquina de estados, conservada para referencia y pruebas, no gobiernan el flujo V3.

`DOCUMENT_SECONDARY_MAX_RATIO=0.45`: relación área secundaria/principal; `DOCUMENT_SECONDARY_MIN_SEPARATION=0.22`: separación horizontal respecto al ancho de imagen. Se mantiene rechazo estricto a múltiples rostros en captura en vivo. Si el retrato principal no es claro, recapturar. No reutilizar esta regla para otras versiones de cédula sin pruebas.

OCR opcional: instalar Tesseract y datos de idioma español, configurar `OCR_ENABLED=true`, `TESSERACT_CMD` y `OCR_LANGUAGE=spa`. OCR no es evidencia de autenticidad.

## API e integración

POST `/api/v1/sessions` → ID temporal; POST `/sessions/{id}/document` (rutas bajo `/api/v1`); POST `/sessions/{id}/challenge?mode=SMILE|BLINK|ACCESSIBLE`; POST `/sessions/{id}/frame` (imagen binaria, devuelve avance, avisos, cuenta regresiva y `capture_pending` al completar); POST `/sessions/{id}/capture` (captura manual); POST `/sessions/{id}/confirm` (resultado solo después de confirmar); DELETE `/sessions/{id}/capture` (repetir); POST `/sessions/{id}/selfie` (foto estática, revisión o no coincide); GET `/sessions/{id}/result` autenticado para integración; DELETE `/sessions/{id}` (limpiar). Los modos de captura son CAMERA_AUTO, CAMERA_MANUAL, UPLOAD. Conserva status, decision, validado, thresholds y similarity_score. Las integraciones APEX/n8n son plantillas de V2; consultar `integrations/README.md`, requieren validación institucional. El resultado no queda vinculado a una identidad institucional autenticada.

Las imágenes se procesan en memoria; el backend conserva embeddings temporales y metadatos de captura pendiente, no fotos. La UI conserva previews hasta reinicio. Se limpian sesiones al expirar, cancelar o finalizar; los resultados sin imágenes quedan temporalmente disponibles para integración. No guardar imágenes ni identificadores en logs/proxies. La comparación y la prueba activa básica no impiden por sí solas replay, deepfakes o cámaras virtuales; modo accesible y fotos estáticas nunca acreditan liveness. Para producción se necesita autenticación, vínculo a transacción, calibración, validación documental, PAD evaluado, revisión humana, análisis legal y seguridad de datos.

## Pruebas

`python -m pip install -r requirements-dev.txt` (usar el Python de `.venv`) y `python -m pytest -q`. En V3.1: 29 pruebas pasaron con datos sintéticos/motores simulados; sintaxis JS correcta. Se verificó en Chromium headless la ausencia de desbordamiento horizontal del layout estático a 390, 768 y 1440 px. No se ejecutaron inferencias reales ni pruebas con cámara o TLS en dispositivos físicos. Deben ejecutarse las pruebas manuales en Windows descritas en `tests/MANUAL.md`. No se ha comprobado la tasa real de coincidencia, detección de sonrisa ni rendimiento en tu webcam. Integración APEX/n8n no verificada.
