# Aceptación manual V3 (Windows)

Usar muestras consentidas. No utilizar los resultados como autorización institucional.

| Caso | Resultado esperado |
| --- | --- |
| Abrir /api/v1/health | ready true |
| Cédula ecuatoriana con foto grande izquierda y secundaria pequeña derecha | Selección del retrato principal, aviso y recorte visible |
| Documento con dos retratos similares / ambiguos | Mensaje para recapturar, no avanzar |
| Documento borroso o con reflejos | Mensaje accionable, no avanzar si calidad insuficiente |
| Carga JPG, PNG, WEBP estático | Aceptación si se cumplen calidad y rostro |
| Webcam 640x480, 720p, 1080p | Resolución real visible; sin ampliación artificial de frames |
| Rostro fuera de centro, lejos o con contraluz | Aviso grande, estado de ajuste; no captura automática |
| Dos personas en cámara | Aviso de rostro único; no captura automática |
| Sonrisa y relajación | Anillo avanza tras detectar ambos estados |
| Cerrar y abrir los ojos una vez | Anillo avanza después del gesto |
| Fotografía estática frente a cámara en modo activo | No completa reto activo; sin garantía PAD ante ataques complejos |
| Rostro estable 1.5 s + 2-1 | Captura automática y vista previa; aún no hay resultado |
| Moverse durante cuenta regresiva | Se reinicia el conteo |
| Usar esta foto | Resultado final solo al confirmar |
| Repetir foto | Descarta candidato; permite nuevo intento conservando documento |
| Modo accesible sin gesto + manual | Coincidencia calculada, prueba de vida no verificada, revisión si similitud suficiente |
| Selfie subida | Vista previa antes de comparar; nunca acredita liveness |
| Otra persona | No coincide si score inferior a umbral; si no, investigar/calibrar |
| Sonidos activados/desactivados | Tonos opcionales solo durante la captura |
| Navegación teclado, zoom navegador 200% | Botones accesibles, orden lógico, contenido legible |
| Reiniciar/cancelar | Cámara liberada, previews limpiadas, sesión eliminada |

Registrar Windows, navegador, resolución y FPS de cámara, modalidad, código de resultado, score y motivo; no conservar fotos reales o embeddings en informes. Las pruebas manuales aún no se ejecutaron en el entorno de elaboración.

## Aceptación V3.1

- PC, tablet y móvil: confirmar instrucciones dentro de la cámara y sin desbordamiento horizontal; probar ambas orientaciones.
- Webcam 1280x720: rostro de alrededor de 253 px de ancho no debe ser marcado como demasiado lejano únicamente por relación con el ancho panorámico.
- Confirmar que el desenfoque no se aplica a las imágenes procesadas ni a la foto final.
- Verificar que el estado STABLE se muestre como completado cuando se llega a la previsualización automática.
- Registrar tiempo de servidor, latencia y análisis efectivos/s en una ejecución real; comparar con V3.0 sin alterar los umbrales.
- Probar instrucciones de voz solo si existe voz española local; sin voz, las indicaciones visuales deben seguir disponibles.
- Probar HTTPS confiable en dispositivos móviles y liberar cámara al cancelar.

## Aceptación V3.2

- Ejecutar `.venv\Scripts\python.exe scripts\doctor.py` y confirmar estado `LISTO` con SHA-256 válidos para los 3 modelos.
- Probar Drag & Drop, pegado con `Ctrl+V` y subida de foto móvil de alta resolución (> 5 MB) verificando optimización cliente automática.
- Probar cédula rotada 90°/180° y comprobar corrección automática de orientación.
- Probar modo `Gesto aleatorio (servidor)` y confirmar que el servidor asigna sonrisa o parpadeo sin intervención del cliente.
- Verificar que en modo `Sonrisa`, cerrar los ojos durante la cuenta regresiva reinicia la estabilidad y no captura una foto parpadeando.
- Verificar el botón directo `Reintentar prueba` tras agotarse el tiempo, la exportación del reporte técnico JSON (sin imágenes) y el selector de cámara cuando hay más de un dispositivo.
