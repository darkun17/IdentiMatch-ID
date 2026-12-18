(function () {

    "use strict";

    /* ======================================================
       1. CONFIGURACIÓN
       ====================================================== */

    const VERSION = "0.10.12";

    const CDN =
        "https://cdn.jsdelivr.net/npm/@mediapipe/tasks-vision@" +
        VERSION;

    const MODELO =
        "https://storage.googleapis.com/mediapipe-models/" +
        "face_landmarker/face_landmarker/float16/1/" +
        "face_landmarker.task";

    const PROCESO_APEX = "VALIDAR_LIVENESS_N8N";

    const ETAPAS = [
        "Parpadea dos veces mirando de frente",
        "Gira lentamente tu cabeza hacia un lado",
        "Gira tu cabeza hacia el lado contrario",
        "Mira de frente y permanece quieto"
    ];

    const ACCIONES = [
        "parpadeo",
        "giro_1",
        "giro_2",
        "frontal"
    ];

    /* ======================================================
       2. VARIABLES
       ====================================================== */

    let detector = null;
    let detectorPromise = null;

    let stream = null;
    let activo = false;
    let completado = false;

    let fase = 0;
    let parpadeos = 0;
    let ojosCerrados = false;

    let referencia = 0;
    let muestrasReferencia = 0;

    let primerSentido = 0;
    let sentidoTemporal = 0;
    let consecutivos = 0;

    let ultimoFrame = 0;
    let ultimoTiempoVideo = -1;
    let animationId = null;

    let solicitudId = null;
    let capturas = [];

    const $ = id => document.getElementById(id);

    /* ======================================================
       3. MENSAJES
       ====================================================== */

    function instruccion(mensaje) {
        $("instruccionLiveness").textContent = mensaje;
    }

    function progreso() {
        $("progresoLiveness").textContent =
            "Paso " + Math.min(fase + 1, 5) + " de 5";
    }

    function resultado(mensaje, correcto) {

        const elemento = $("resultadoLiveness");

        elemento.textContent = mensaje;

        elemento.style.color =
            correcto === true ? "#16803c" :
            correcto === false ? "#c52c37" :
            "#004270";
    }

    /* ======================================================
       4. INICIALIZAR MEDIAPIPE
       ====================================================== */

    async function inicializarDetector() {

        if (detector) {
            return detector;
        }

        if (detectorPromise) {
            return detectorPromise;
        }

        detectorPromise = (async function () {

            console.log("[MediaPipe] Cargando librería");

            const {
                FilesetResolver,
                FaceLandmarker
            } = await import(
                CDN + "/vision_bundle.mjs"
            );

            console.log("[MediaPipe] Cargando WASM");

            const vision =
                await FilesetResolver.forVisionTasks(
                    CDN + "/wasm"
                );

            console.log("[MediaPipe] Cargando modelo");

            detector =
                await FaceLandmarker.createFromOptions(
                    vision,
                    {
                        baseOptions: {
                            modelAssetPath: MODELO,
                            delegate: "CPU"
                        },

                        runningMode: "VIDEO",

                        numFaces: 2,

                        outputFaceBlendshapes: true,

                        minFaceDetectionConfidence: 0.6,

                        minFacePresenceConfidence: 0.6,

                        minTrackingConfidence: 0.6
                    }
                );

            console.log("[MediaPipe] Detector disponible");

            return detector;

        })();

        try {

            return await detectorPromise;

        } catch (error) {

            detector = null;
            detectorPromise = null;

            console.error(
                "[MediaPipe] Error de inicialización",
                error
            );

            throw error;
        }
    }

    /* ======================================================
       5. DETENER CÁMARA
       ====================================================== */

    function detenerCamara() {

        activo = false;

        if (animationId !== null) {

            cancelAnimationFrame(animationId);
            animationId = null;

        }

        if (stream) {

            stream.getTracks().forEach(function (track) {
                track.stop();
            });

            stream = null;
        }

        const video = $("videoCamara");

        if (video) {

            video.pause();
            video.srcObject = null;

        }
    }

    /* ======================================================
       6. REINICIAR VARIABLES
       ====================================================== */

    function reiniciarVariables() {

        fase = 0;

        parpadeos = 0;
        ojosCerrados = false;

        referencia = 0;
        muestrasReferencia = 0;

        primerSentido = 0;
        sentidoTemporal = 0;
        consecutivos = 0;

        ultimoFrame = 0;
        ultimoTiempoVideo = -1;

        capturas = [];

        activo = false;
        completado = false;

        solicitudId = crypto.randomUUID();

        $("btnValidar").disabled = true;

        $("btnCapturarCedula").disabled = false;
        $("btnCapturarCedula").style.display = "none";

        $("guiaCedula").style.display = "none";

        $("guiaRostro").classList.remove(
            "guia-rostro-con-cedula"
        );

        $("contadorCaptura").textContent = "";

        $("progresoLiveness").textContent =
            "Paso 0 de 5";

        resultado("", null);
    }

    /* ======================================================
       7. CAPTURAR FOTOGRAFÍA
       ====================================================== */

    function capturarFoto(accion) {

        const video = $("videoCamara");
        const canvas = $("canvasCaptura");

        if (
            !video.videoWidth ||
            !video.videoHeight ||
            video.readyState < 2 ||
            !stream ||
            !stream.getVideoTracks().some(
                track => track.readyState === "live"
            )
        ) {

            throw new Error(
                "La cámara no está disponible"
            );

        }

        canvas.width = video.videoWidth;
        canvas.height = video.videoHeight;

        const ctx = canvas.getContext("2d");

        ctx.drawImage(
            video,
            0,
            0,
            canvas.width,
            canvas.height
        );

        return {

            accion: accion,

            fechaCaptura: new Date().toISOString(),

            mime: "image/jpeg",

            ancho: canvas.width,

            alto: canvas.height,

            imagenBase64: canvas
                .toDataURL("image/jpeg", 0.85)
                .split(",")[1]

        };
    }

    /* ======================================================
       8. SOLICITAR CÉDULA
       ====================================================== */

    function solicitarCedula() {

        activo = false;

        $("guiaRostro").classList.add(
            "guia-rostro-con-cedula"
        );

        $("guiaCedula").style.display = "flex";

        $("btnCapturarCedula").disabled = false;

        $("btnCapturarCedula").style.display =
            "inline-block";

        instruccion(
            "Coloca tu cédula junto a tu rostro, " +
            "sin cubrir tu cara y con los datos visibles."
        );

        $("progresoLiveness").textContent =
            "Paso 5 de 5";

    }

    /* ======================================================
       9. AVANZAR ETAPA
       ====================================================== */

    function siguienteEtapa() {

        if (fase >= ACCIONES.length) {
            return;
        }

        capturas.push(
            capturarFoto(ACCIONES[fase])
        );

        console.log(
            "[Liveness] Captura realizada:",
            ACCIONES[fase]
        );

        fase++;

        consecutivos = 0;
        sentidoTemporal = 0;

        if (fase >= ACCIONES.length) {

            // Mantener encendida la cámara.
            solicitarCedula();

            return;
        }

        progreso();

        instruccion(ETAPAS[fase]);
    }

    /* ======================================================
       10. ANALIZAR MOVIMIENTOS FACIALES
       ====================================================== */

    function analizar(result) {

        if (!activo || fase >= ETAPAS.length) {
            return;
        }

        if (
            !result.faceLandmarks ||
            result.faceLandmarks.length !== 1
        ) {

            consecutivos = 0;
            ojosCerrados = false;
            sentidoTemporal = 0;

            instruccion(
                "Coloca un único rostro frente a la cámara"
            );

            return;
        }

        instruccion(ETAPAS[fase]);

        const puntos = result.faceLandmarks[0];

        const categorias =
            result.faceBlendshapes?.[0]?.categories || [];

        function score(nombre) {

            return categorias.find(
                item => item.categoryName === nombre
            )?.score || 0;

        }

        const blinkL = score("eyeBlinkLeft");
        const blinkR = score("eyeBlinkRight");

        const mejilla1 = puntos[234].x;
        const mejilla2 = puntos[454].x;
        const nariz = puntos[1].x;

        const ancho = Math.abs(
            mejilla2 - mejilla1
        );

        if (ancho < 0.01) {
            return;
        }

        const centro =
            (mejilla1 + mejilla2) / 2;

        const orientacion =
            (nariz - centro) / ancho;

        /* --------------------------------------------------
           ETAPA 1: PARPADEAR DOS VECES
           -------------------------------------------------- */

        if (fase === 0) {

            const cerrado =
                blinkL > 0.55 && blinkR > 0.55;

            const abierto =
                blinkL < 0.25 && blinkR < 0.25;

            if (abierto) {

                referencia =
                    (
                        referencia * muestrasReferencia +
                        orientacion
                    ) /
                    (muestrasReferencia + 1);

                muestrasReferencia++;
            }

            if (cerrado && muestrasReferencia >= 3) {

                ojosCerrados = true;

            } else if (abierto && ojosCerrados) {

                ojosCerrados = false;
                parpadeos++;

                console.log(
                    "[Liveness] Parpadeos:",
                    parpadeos
                );

                if (parpadeos >= 2) {

                    siguienteEtapa();

                }
            }

            return;
        }

        const desviacion =
            orientacion - referencia;

        /* --------------------------------------------------
           ETAPA 2: GIRAR HACIA UN LADO
           -------------------------------------------------- */

        if (fase === 1) {

            if (Math.abs(desviacion) > 0.12) {

                const sentido =
                    Math.sign(desviacion);

                consecutivos =
                    sentido === sentidoTemporal
                        ? consecutivos + 1
                        : 1;

                sentidoTemporal = sentido;

                if (consecutivos >= 6) {

                    primerSentido = sentido;

                    siguienteEtapa();

                }

            } else {

                consecutivos = 0;
                sentidoTemporal = 0;

            }

            return;
        }

        /* --------------------------------------------------
           ETAPA 3: GIRAR HACIA EL OTRO LADO
           -------------------------------------------------- */

        if (fase === 2) {

            const correcto =
                Math.abs(desviacion) > 0.12 &&
                Math.sign(desviacion) === -primerSentido;

            consecutivos =
                correcto ? consecutivos + 1 : 0;

            if (consecutivos >= 6) {

                siguienteEtapa();

            }

            return;
        }

        /* --------------------------------------------------
           ETAPA 4: MIRAR DE FRENTE
           -------------------------------------------------- */

        if (fase === 3) {

            const frontal =
                Math.abs(desviacion) < 0.07 &&
                blinkL < 0.25 &&
                blinkR < 0.25;

            consecutivos =
                frontal ? consecutivos + 1 : 0;

            if (consecutivos >= 8) {

                siguienteEtapa();

            }
        }
    }

    /* ======================================================
       11. PROCESAR VIDEO
       ====================================================== */

    function analizarVideo() {

        if (!activo) {
            return;
        }

        const video = $("videoCamara");

        const ahora = performance.now();

        if (
            video.readyState >= 2 &&
            ahora - ultimoFrame >= 50 &&
            video.currentTime !== ultimoTiempoVideo
        ) {

            ultimoFrame = ahora;
            ultimoTiempoVideo = video.currentTime;

            try {

                const deteccion =
                    detector.detectForVideo(
                        video,
                        ahora
                    );

                analizar(deteccion);

            } catch (error) {

                console.error(
                    "[Liveness] Error de detección",
                    error
                );

                detenerCamara();

                instruccion(
                    "Error procesando el rostro. Intenta nuevamente."
                );

                $("btnIniciarLiveness").disabled = false;

                return;
            }
        }

        if (activo) {

            animationId =
                requestAnimationFrame(analizarVideo);

        }
    }

    /* ======================================================
       12. INICIAR VERIFICACIÓN
       ====================================================== */

    async function iniciar() {

        const boton = $("btnIniciarLiveness");

        if (boton.disabled) {
            return;
        }

        boton.disabled = true;

        detenerCamara();

        try {

            reiniciarVariables();

            instruccion(
                "Cargando detector facial..."
            );

            if (!navigator.mediaDevices?.getUserMedia) {

                throw new Error(
                    "La cámara requiere una conexión HTTPS"
                );

            }

            await inicializarDetector();

            instruccion(
                "Activando cámara..."
            );

            stream =
                await navigator.mediaDevices.getUserMedia({

                    audio: false,

                    video: {

                        facingMode: "user",

                        width: {
                            ideal: 1280
                        },

                        height: {
                            ideal: 720
                        }

                    }

                });

            const video = $("videoCamara");

            video.srcObject = stream;

            await video.play();

            activo = true;

            progreso();

            instruccion(ETAPAS[0]);

            animationId =
                requestAnimationFrame(analizarVideo);

        } catch (error) {

            console.error(
                "[Liveness] Error de inicio",
                error
            );

            detenerCamara();

            boton.disabled = false;

            instruccion(
                "No se pudo iniciar la cámara: " +
                error.message
            );

        }
    }

    /* ======================================================
       13. CAPTURAR ROSTRO Y CÉDULA
       ====================================================== */

    async function capturarRostroCedula() {

        const contador = $("contadorCaptura");

        const boton = $("btnCapturarCedula");

        if (
            boton.disabled ||
            completado ||
            fase !== 4 ||
            capturas.length !== 4
        ) {

            return;

        }

        boton.disabled = true;

        instruccion(
            "Mantén tu rostro y tu cédula en posición"
        );

        try {

            for (let i = 3; i > 0; i--) {

                contador.textContent = i;

                await new Promise(
                    resolve => setTimeout(resolve, 1000)
                );

            }

            const evidencia =
                capturarFoto("rostro_cedula");

            capturas.push(evidencia);

            completado = true;
            fase = 5;

            detenerCamara();

            instruccion(
                "Captura realizada correctamente"
            );

            $("progresoLiveness").textContent =
                "5 de 5 pasos completados";

            $("btnValidar").disabled = false;

            $("btnCapturarCedula").style.display =
                "none";

            $("guiaCedula").style.display = "none";

            $("btnIniciarLiveness").disabled = false;

            $("btnIniciarLiveness").textContent =
                "Repetir captura";

            console.log(
                "[Liveness] Evidencias capturadas:",
                capturas.length
            );

        } catch (error) {

            console.error(
                "[Liveness] Error de captura",
                error
            );

            instruccion(
                "No se pudo realizar la captura. Intenta nuevamente."
            );

            boton.disabled = false;

            $("btnIniciarLiveness").disabled = false;

        } finally {

            contador.textContent = "";

        }
    }

    /* ======================================================
       14. ENVIAR EVIDENCIAS A N8N
       ====================================================== */

    async function capturarYValidar() {

        const boton = $("btnValidar");

        const botonInicio = $("btnIniciarLiveness");

        if (boton.disabled) {
            return;
        }

        if (
            !completado ||
            capturas.length !== 5
        ) {

            resultado(
                "Completa primero la captura de evidencias.",
                false
            );

            return;
        }

        boton.disabled = true;
        botonInicio.disabled = true;

        let aprobado = false;

        resultado(
            "Enviando evidencias para validar identidad...",
            null
        );

        try {

            const payload = {

                solicitudId: solicitudId,

                fecha: new Date().toISOString(),

                tipoDocumento: "CEDULA",

                capturas: capturas

            };

            const json = JSON.stringify(payload);

            let partes = apex.server.chunk(json);

            if (!Array.isArray(partes)) {

                partes = [partes];

            }

            const respuesta =
                await apex.server.process(

                    PROCESO_APEX,

                    {
                        f01: partes
                    },

                    {
                        dataType: "json"
                    }

                );

            aprobado =
                respuesta === true ||
                respuesta?.validado === true;

            if (aprobado) {

                resultado(
                    "Identidad validada correctamente",
                    true
                );

                instruccion(
                    "Proceso de verificación finalizado"
                );

                // Eliminar las imágenes de la memoria.
                capturas = [];

                $("canvasCaptura").width = 0;
                $("canvasCaptura").height = 0;

                completado = false;

            } else {

                resultado(
                    "No se pudo validar la identidad",
                    false
                );

            }

        } catch (error) {

            console.error(
                "[Liveness] Error de comunicación",
                error
            );

            resultado(
                "Error de comunicación con el servicio de validación",
                false
            );

        } finally {

            boton.disabled = aprobado;

            botonInicio.disabled = false;

        }
    }

    /* ======================================================
       15. CONFIGURAR EVENTOS
       ====================================================== */

    function preparar() {

        const panel = $("panelLiveness");

        if (!panel) {
            return;
        }

        if (panel.dataset.livenessInicializado === "true") {
            return;
        }

        panel.dataset.livenessInicializado = "true";

        $("btnIniciarLiveness").addEventListener(
            "click",
            iniciar
        );

        $("btnCapturarCedula").addEventListener(
            "click",
            capturarRostroCedula
        );

        $("btnValidar").addEventListener(
            "click",
            capturarYValidar
        );

        window.addEventListener(
            "pagehide",
            detenerCamara
        );

        console.log(
            "[Liveness] Componente inicializado"
        );

    }

    /* ======================================================
       16. EJECUTAR COMPONENTE
       ====================================================== */

    if (document.readyState === "loading") {

        document.addEventListener(
            "DOMContentLoaded",
            preparar
        );

    } else {

        preparar();

    }

})();
 