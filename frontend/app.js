import { apiRequest, downloadTechnicalReport, prepareUploadBlob } from './js/api.js?v=383';
import {
  CAPTURE_MODE_LABELS,
  CUE_ICONS,
  DIRECTION_MAP,
  MODE_LABELS,
  STAGE_LABELS,
  explain,
} from './js/messages.js?v=383';

const $ = (id) => document.getElementById(id);

const PROFILE_LABELS = {
  standard: 'Estándar',
  visual: 'Asistencia visual',
  motor: 'Sin gestos / motriz',
  easy: 'Lectura fácil',
};

const state = {
  sid: null,
  stream: null,
  wakeLock: null,
  loop: 0,
  active: false,
  epoch: 0,
  docPreview: '',
  result: null,
  health: null,
  busy: false,
  pendingBlob: null,
  pendingPreview: '',
  pendingUpload: false,
  manualRequested: false,
  selectedDocDeviceId: '',
  selectedLiveDeviceId: '',
  hasMultipleCameras: false,
  lastCameraRes: '',
  lastProcessingRate: '',
  assistProfile: 'standard',
  textScale: 0,
  highContrast: false,
  lastStage: '',
  docProbeLoop: 0,
  ws: null,
};

const STORAGE_KEY = 'utpl_assist_profile';

function saveStoredProfile(profile) {
  try {
    localStorage.setItem(STORAGE_KEY, profile);
  } catch {
    // Ignore storage restrictions
  }
}

function loadStoredProfile() {
  try {
    const saved = localStorage.getItem(STORAGE_KEY);
    if (saved && saved in PROFILE_LABELS) return saved;
  } catch {
    // Ignore storage restrictions
  }
  return 'standard';
}

const text = (id, value) => {
  const el = $(id);
  if (el && el.textContent !== value) el.textContent = value;
};

const selectedMode = () => document.querySelector('input[name="captureMode"]:checked').value;
const sessionPath = () => '/sessions/' + encodeURIComponent(state.sid);

function setCaptureModeRadio(val) {
  const radio = document.querySelector(`input[name="captureMode"][value="${val}"]`);
  if (radio) {
    radio.checked = true;
    syncModeSummary();
  }
}

function setCue(iconKey) {
  const el = $('gestureCue');
  if (el && el.dataset.icon !== iconKey) {
    el.dataset.icon = iconKey;
    el.innerHTML = CUE_ICONS[iconKey] || CUE_ICONS.camera;
  }
}

function setDirectionArrow(warningCode) {
  const activeDir = DIRECTION_MAP[warningCode] || '';
  for (const dir of ['up', 'down', 'left', 'right']) {
    const id = 'dir' + dir[0].toUpperCase() + dir.slice(1);
    $(id).classList.toggle('active', dir === activeDir);
  }
}

function syncModeSummary() {
  text('currentMode', 'Modo: ' + (MODE_LABELS[selectedMode()] || selectedMode()));
}

function openSettings() {
  if (!$('captureOptions').open) $('captureOptions').showModal();
}

function closeSettings() {
  if ($('captureOptions').open) $('captureOptions').close();
}

// Voice & progressive audio earcons
let audioCtx = null;
let lastTone = null;
let lastSpoken = '';
let voiceTimer = null;
let queuedVoice = '';
let cachedSpanishVoice = null;

function refreshVoices() {
  if (!('speechSynthesis' in window)) return;
  const voices = speechSynthesis.getVoices();
  cachedSpanishVoice =
    voices.find((v) => v.localService && v.lang.toLowerCase().startsWith('es')) ||
    voices.find((v) => v.lang.toLowerCase().startsWith('es')) ||
    null;
}

if ('speechSynthesis' in window) {
  refreshVoices();
  speechSynthesis.addEventListener('voiceschanged', refreshVoices);
}

function speakNow(message, force = false) {
  if (!$('voiceEnabled').checked || !('speechSynthesis' in window) || !message) return;
  if (!force && message === lastSpoken) return;
  if (!cachedSpanishVoice) refreshVoices();
  if (!cachedSpanishVoice) return;
  lastSpoken = message;
  speechSynthesis.cancel();
  const u = new SpeechSynthesisUtterance(message);
  u.voice = cachedSpanishVoice;
  u.lang = cachedSpanishVoice.lang;
  u.rate = state.assistProfile === 'easy' ? 0.9 : 0.97;
  speechSynthesis.speak(u);
}

function guideVoice(message) {
  if (message === queuedVoice) return;
  queuedVoice = message;
  clearTimeout(voiceTimer);
  if (!$('voiceEnabled').checked || !('speechSynthesis' in window) || message === lastSpoken) return;
  voiceTimer = setTimeout(() => {
    if (!state.active || !$('voiceEnabled').checked) return;
    speakNow(message);
  }, 240);
}

function enableSound() {
  if (!$('soundEnabled').checked) return;
  try {
    audioCtx = audioCtx || new (window.AudioContext || window.webkitAudioContext)();
    audioCtx.resume().catch(() => {});
  } catch {
    // AudioContext unavailable
  }
}

function playTone(freq, duration = 0.14, gainVal = 0.07, delay = 0) {
  if (!$('soundEnabled').checked || !audioCtx || audioCtx.state !== 'running') return;
  try {
    const start = audioCtx.currentTime + delay;
    const osc = audioCtx.createOscillator();
    const gain = audioCtx.createGain();
    osc.frequency.value = freq;
    gain.gain.setValueAtTime(gainVal, start);
    gain.gain.exponentialRampToValueAtTime(0.001, start + duration);
    osc.connect(gain).connect(audioCtx.destination);
    osc.start(start);
    osc.stop(start + duration + 0.01);
  } catch {
    // Ignore audio scheduling errors
  }
}

function playCue(key) {
  if (key === lastTone) return;
  lastTone = key;
  if (key === 'done') {
    playTone(660, 0.12, 0.07, 0);
    playTone(880, 0.18, 0.08, 0.11);
  } else if (key === 'gesture') {
    playTone(587, 0.11, 0.06, 0);
    playTone(784, 0.14, 0.06, 0.1);
  } else if (key === 'aligned') {
    playTone(523, 0.1, 0.05, 0);
  } else if (key.startsWith('countdown-')) {
    playTone(520, 0.14, 0.07, 0);
  }
}

// Accessibility profile management
function syncA11yUI() {
  const assisted =
    state.assistProfile !== 'standard' ||
    state.highContrast ||
    state.textScale > 0 ||
    $('voiceEnabled').checked;
  $('a11yBar').hidden = !assisted;
  text('a11yProfileBadge', PROFILE_LABELS[state.assistProfile] || 'Asistencia activa');

  document.body.classList.toggle('a11y-contrast', state.highContrast);
  document.body.classList.toggle('a11y-large', state.textScale === 1);
  document.body.classList.toggle('a11y-xlarge', state.textScale === 2);

  const voiceOn = $('voiceEnabled').checked;
  $('a11yVoiceBtn').setAttribute('aria-pressed', String(voiceOn));
  $('a11yVoiceBtn').textContent = voiceOn ? 'Voz: activa' : 'Voz: apagada';

  $('a11yContrastBtn').setAttribute('aria-pressed', String(state.highContrast));
  $('a11yTextBtn').textContent = ['Texto: normal', 'Texto: grande', 'Texto: muy grande'][state.textScale];
}

function applyAssistProfile(profile, announce = false, persist = true) {
  state.assistProfile = profile;
  if (persist) saveStoredProfile(profile);
  const radio = document.querySelector(`input[name="assistProfile"][value="${profile}"]`);
  if (radio) radio.checked = true;

  if (profile === 'standard') {
    state.highContrast = false;
    state.textScale = 0;
    $('voiceEnabled').checked = false;
    $('soundEnabled').checked = false;
    $('allowClosedEyes').checked = false;
    $('docAutoCapture').checked = false;
    setCaptureModeRadio('SMILE');
    if ('speechSynthesis' in window) speechSynthesis.cancel();
  } else if (profile === 'visual') {
    state.highContrast = true;
    state.textScale = 1;
    $('voiceEnabled').checked = true;
    $('soundEnabled').checked = true;
    $('allowClosedEyes').checked = true;
    $('docAutoCapture').checked = true;
    enableSound();
    // Inclusive smile allows active liveness without requiring open eyes (blind / closed eyes friendly).
    setCaptureModeRadio('SMILE');
  } else if (profile === 'motor') {
    state.highContrast = false;
    state.textScale = 0;
    $('voiceEnabled').checked = false;
    $('soundEnabled').checked = true;
    $('allowClosedEyes').checked = true;
    $('docAutoCapture').checked = false;
    enableSound();
    setCaptureModeRadio('ACCESSIBLE');
  } else if (profile === 'easy') {
    state.highContrast = true;
    state.textScale = 1;
    $('voiceEnabled').checked = false;
    $('soundEnabled').checked = true;
    $('allowClosedEyes').checked = false;
    $('docAutoCapture').checked = false;
    enableSound();
    setCaptureModeRadio('SMILE');
  }

  syncA11yUI();
  if (announce && $('voiceEnabled').checked) {
    speakNow(
      'Asistencia visual y guía por voz activadas. Modo inclusivo sin exigir ojos abiertos. Marca la casilla y pulsa Comenzar verificación.',
      true,
    );
  }
}

// Oval focus ring setup
const segments = [];
for (let i = 0; i < 48; i++) {
  const angle = (i / 48) * 2 * Math.PI - Math.PI / 2;
  const line = document.createElementNS('http://www.w3.org/2000/svg', 'line');
  const a = Math.cos(angle);
  const b = Math.sin(angle);
  line.setAttribute('x1', String(150 + 97 * a));
  line.setAttribute('y1', String(150 + 122 * b));
  line.setAttribute('x2', String(150 + 109 * a));
  line.setAttribute('y2', String(150 + 136 * b));
  $('ringSegments').append(line);
  segments.push(line);
}

function syncFocusMask() {
  const el = $('liveCamera');
  const side = Math.min(el.clientWidth, el.clientHeight);
  el.style.setProperty('--mask-rx', (side * 84) / 300 + 'px');
  el.style.setProperty('--mask-ry', (side * 110) / 300 + 'px');
}

if ('ResizeObserver' in window) {
  new ResizeObserver(syncFocusMask).observe($('liveCamera'));
}

function updateRing(progress, stateName = 'neutral') {
  const clamped = Math.max(0, Math.min(1, progress || 0));
  segments.forEach((line, i) => line.classList.toggle('lit', i < Math.floor(clamped * 48)));
  $('liveCamera').dataset.state = stateName;
  const percent = Math.round(clamped * 100);
  $('progressBar').style.width = percent + '%';
  $('liveProgress').setAttribute('aria-valuenow', String(percent));
  return percent;
}

function setTimeoutBadge(seconds) {
  const badge = $('timeoutBadge');
  if (seconds == null || !state.active) {
    badge.hidden = true;
    return;
  }
  badge.hidden = false;
  badge.textContent = `${seconds} s`;
  badge.classList.toggle('low', seconds <= 15);
}

function updateGestureMeter(r) {
  const show = !r.warning && (r.stage === 'SMILE' || r.stage === 'BLINK');
  $('gestureMeterWrap').hidden = !show;
  if (!show) return;
  const pct = r.gesture_detected ? 100 : Math.round((r.gesture_level || 0) * 100);
  $('gestureMeterBar').style.width = pct + '%';
  text(
    'gestureMeterLabel',
    r.gesture_detected
      ? r.stage === 'SMILE'
        ? '¡Sonrisa detectada! Relaja'
        : '¡Parpadeo detectado! Abre los ojos'
      : `${pct} %`,
  );
}

// UI helpers
function setImg(id, src) {
  const img = $(id);
  if (img.src && img.src.startsWith('blob:')) URL.revokeObjectURL(img.src);
  if (src) {
    img.src = src;
    img.hidden = false;
  } else {
    img.removeAttribute('src');
    img.hidden = true;
  }
}

function showHealth(msg, type = 'neutral') {
  const el = $('health');
  el.textContent = msg;
  el.className = 'health-pill ' + type;
}

function showNotice(id, msg, type = 'neutral') {
  const el = $(id);
  el.textContent = msg;
  el.className = 'notice ' + type;
}

function appendCheck(containerId, label, value = '', status = '') {
  const row = document.createElement('div');
  row.className = 'check ' + status;
  const mark = document.createElement('span');
  mark.className = 'mark';
  mark.textContent = status === 'good' ? '✓' : status === 'warn' ? '!' : '·';
  const name = document.createElement('span');
  name.textContent = label;
  const val = document.createElement('span');
  val.textContent = value ?? '';
  row.append(mark, name, val);
  $(containerId).append(row);
}

function renderQuality(containerId, q) {
  $(containerId).replaceChildren();
  if (!q) return;
  appendCheck(containerId, 'Calidad facial', q.passed ? 'Adecuada' : 'Revisar', q.passed ? 'good' : 'warn');
  appendCheck(containerId, 'Tamaño del rostro', `${q.face_width} × ${q.face_height} px`);
  appendCheck(containerId, 'Iluminación', String(q.brightness));
  appendCheck(containerId, 'Nitidez', String(q.sharpness));
  if (q.auto_rotated_deg) {
    appendCheck(containerId, 'Orientación corregida', `${q.auto_rotated_deg}°`, 'good');
  }
  if (q.exposure_enhanced) {
    appendCheck(containerId, 'Exposición compensada', 'Auto-iluminación', 'good');
  }
  for (const reason of q.reasons || []) {
    appendCheck(containerId, explain(reason), '', 'warn');
  }
}

function showSection(id) {
  closeSettings();
  for (const sec of ['consent', 'doc', 'live', 'result']) {
    $(sec).hidden = sec !== id;
  }
  const stepNum = { consent: 1, doc: 1, live: 2, result: 3 }[id];
  for (let i = 1; i <= 3; i++) {
    const el = $('step' + i);
    el.className = 'step ' + (i < stepNum ? 'done' : i === stepNum ? 'active' : '');
    if (i === stepNum) el.setAttribute('aria-current', 'step');
    else el.removeAttribute('aria-current');
  }

  if (state.assistProfile !== 'standard' || $('voiceEnabled').checked) {
    const headingId = { consent: 'consentHeading', doc: 'docHeading', live: 'liveHeading', result: 'resultHeading' }[id];
    const heading = $(headingId);
    if (heading) heading.focus();
    const announcements = {
      doc: 'Paso uno: captura tu cédula. Puedes subir una imagen o usar la cámara.',
      live: 'Paso dos: validación facial. Pulsa Activar cámara y sigue las indicaciones.',
      result: 'Paso tres: resultado de la verificación disponible.',
    };
    if (announcements[id]) speakNow(announcements[id], true);
  }
}

function setCameraControls(active, stopped = false) {
  $('manualPhoto').disabled = !active && !stopped;
  $('liveStop').disabled = !active && !stopped;
  $('modeField').disabled = active || stopped;
  $('liveCameraSelect').disabled = active || stopped;
  $('liveStart').disabled = active || stopped;
  $('liveStart').hidden = active || stopped;
  $('liveRetry').hidden = !stopped;
  $('liveRetry').disabled = !stopped;
  $('liveStop').hidden = !active && !stopped;
  $('settingsLocked').hidden = !active && !stopped;
  $('selfieFile').disabled = active || stopped;
  $('selfieButton').classList.toggle('disabled', active || stopped);
  $('live').classList.toggle('camera-running', active || stopped);
}

function clearPreview() {
  setImg('livePreview', null);
  $('livePreview').classList.remove('mirrored');
  state.pendingBlob = null;
  state.pendingPreview = '';
  state.pendingUpload = false;
  $('captureReview').hidden = true;
  $('reviewActions').hidden = true;
  $('captureShell').classList.remove('reviewing');
  $('changeMode').hidden = false;
  $('selfieFile').disabled = false;
  $('selfieButton').classList.remove('disabled');
  $('liveCamera').hidden = false;
  $('cameraActions').hidden = false;
  $('gestureMeterWrap').hidden = true;
}

// Wake Lock & Camera management
async function acquireWakeLock() {
  if (!('wakeLock' in navigator)) return;
  try {
    state.wakeLock = await navigator.wakeLock.request('screen');
  } catch {
    state.wakeLock = null;
  }
}

function releaseWakeLock() {
  if (state.wakeLock) {
    state.wakeLock.release().catch(() => {});
    state.wakeLock = null;
  }
}

async function populateCameras() {
  if (!navigator.mediaDevices?.enumerateDevices) return;
  try {
    const devices = (await navigator.mediaDevices.enumerateDevices()).filter(
      (d) => d.kind === 'videoinput',
    );
    state.hasMultipleCameras = devices.length > 1;
    for (const [selId, key] of [
      ['docCameraSelect', 'selectedDocDeviceId'],
      ['liveCameraSelect', 'selectedLiveDeviceId'],
    ]) {
      const sel = $(selId);
      const current = state[key] || sel.value;
      sel.replaceChildren();
      const autoOpt = document.createElement('option');
      autoOpt.value = '';
      autoOpt.textContent = 'Automática';
      sel.append(autoOpt);
      devices.forEach((d, idx) => {
        const opt = document.createElement('option');
        opt.value = d.deviceId;
        opt.textContent = d.label || `Cámara ${idx + 1}`;
        sel.append(opt);
      });
      if (current && devices.some((d) => d.deviceId === current)) {
        sel.value = current;
      }
    }
    $('docCameraRow').hidden = !state.hasMultipleCameras || $('docCam').hidden;
    $('liveCameraRow').hidden = !state.hasMultipleCameras;
  } catch {
    // Ignore device enumeration errors
  }
}

function closeSocket() {
  if (state.ws) {
    try {
      state.ws.close();
    } catch {
      // Ignore close errors
    }
    state.ws = null;
  }
}

function openFrameSocket() {
  closeSocket();
  if (!('WebSocket' in window) || !state.sid) return Promise.resolve(null);
  const proto = location.protocol === 'https:' ? 'wss:' : 'ws:';
  const url = `${proto}//${location.host}/api/v1${sessionPath()}/ws`;
  return new Promise((resolve) => {
    let settled = false;
    const finish = (ws) => {
      if (settled) return;
      settled = true;
      clearTimeout(timer);
      resolve(ws);
    };
    const timer = setTimeout(() => finish(null), 2500);
    try {
      const ws = new WebSocket(url);
      ws.onopen = () => {
        state.ws = ws;
        finish(ws);
      };
      ws.onerror = () => finish(null);
      ws.onclose = () => {
        if (state.ws === ws) state.ws = null;
        finish(null);
      };
    } catch {
      finish(null);
    }
  });
}

function sendFrameOverSocket(ws, blob) {
  return new Promise((resolve, reject) => {
    if (!ws || ws.readyState !== WebSocket.OPEN) {
      reject(new Error('WS_CLOSED'));
      return;
    }
    const timer = setTimeout(() => {
      cleanup();
      reject(new Error('WS_TIMEOUT'));
    }, 10000);
    const onMessage = (ev) => {
      cleanup();
      try {
        resolve(JSON.parse(ev.data));
      } catch {
        reject(new Error('SERVICE_ERROR'));
      }
    };
    const onFail = () => {
      cleanup();
      reject(new Error('WS_CLOSED'));
    };
    const cleanup = () => {
      clearTimeout(timer);
      ws.removeEventListener('message', onMessage);
      ws.removeEventListener('error', onFail);
      ws.removeEventListener('close', onFail);
    };
    ws.addEventListener('message', onMessage);
    ws.addEventListener('error', onFail);
    ws.addEventListener('close', onFail);
    ws.send(blob);
  });
}

function checkEnvironment() {
  const ua = navigator.userAgent || '';
  const isInApp = /WhatsApp|FBAN|FBAV|Instagram|Line\/|MicroMessenger|wv\)|WebView|Teams/i.test(ua);
  const insecure = !window.isSecureContext && !['localhost', '127.0.0.1'].includes(location.hostname);
  if (isInApp) {
    $('envAlert').hidden = false;
    text(
      'envAlertText',
      'Estás abriendo este enlace dentro de una aplicación (ej. WhatsApp o Teams), donde la cámara suele estar bloqueada. Ábrelo en Chrome o Safari.',
    );
  } else if (insecure) {
    $('envAlert').hidden = false;
    text(
      'envAlertText',
      'El navegador bloquea la cámara en conexiones sin HTTPS. Abre el enlace seguro (https://) o sube tus fotos manualmente.',
    );
  } else {
    $('envAlert').hidden = true;
  }
}

function cameraErrorMessage(err) {
  const name = err?.name || '';
  if (name === 'NotAllowedError' || name === 'PermissionDeniedError') {
    return 'Permiso de cámara denegado. Habilita la cámara en el ícono del candado de la barra de direcciones y recarga.';
  }
  if (name === 'NotFoundError' || name === 'DevicesNotFoundError') {
    return 'No se detectó ninguna cámara en este dispositivo. Puedes subir una foto en "Subir archivo" o en "Opciones".';
  }
  if (name === 'NotReadableError' || name === 'TrackStartError') {
    return 'La cámara está ocupada por otra aplicación (Zoom, Teams, WhatsApp). Ciérrala e intenta de nuevo.';
  }
  if (name === 'OverconstrainedError') {
    return 'Tu cámara no admitió la resolución solicitada. Intenta nuevamente o elige otra cámara.';
  }
  if (name === 'SecurityError') {
    return 'La cámara requiere HTTPS o abrir el enlace en Chrome o Safari.';
  }
  return err?.message || 'No se pudo iniciar la cámara.';
}

async function waitForVideoReady(video, timeoutMs = 3500) {
  const deadline = performance.now() + timeoutMs;
  while (performance.now() < deadline) {
    if (video.videoWidth > 0 && video.videoHeight > 0 && video.readyState >= 2) return true;
    await new Promise((r) => setTimeout(r, 40));
  }
  return video.videoWidth > 0 && video.videoHeight > 0;
}

function stopCamera(resetControls = true) {
  clearTimeout(voiceTimer);
  closeSocket();
  if ('speechSynthesis' in window) speechSynthesis.cancel();
  releaseWakeLock();
  lastSpoken = '';
  queuedVoice = '';
  state.lastStage = '';
  state.active = false;
  state.loop++;
  state.docProbeLoop++;
  if (state.stream) {
    state.stream.getTracks().forEach((t) => t.stop());
    state.stream = null;
  }
  for (const id of ['docVideo', 'liveVideo']) {
    const v = $(id);
    v.pause();
    v.srcObject = null;
    if (resetControls) v.load();
  }
  if (!resetControls) return;

  text('cameraLabel', 'Cámara lista');
  setTimeoutBadge(null);
  setDirectionArrow('');
  $('gestureMeterWrap').hidden = true;
  state.manualRequested = false;
  setCameraControls(false, false);
  text('liveStart', 'Activar cámara');
  $('countdown').hidden = true;
  $('docCam').hidden = true;
  $('docAutoRow').hidden = true;
  $('docCameraRow').hidden = true;
  $('docSnap').hidden = true;
  $('docStop').hidden = true;
}

async function openCamera(video, facingMode, deviceId = '') {
  stopCamera(false);
  // Ensure the target video container is visible BEFORE play() so Chrome does not throttle it.
  if (video === $('docVideo')) {
    $('docPlaceholder').hidden = true;
    $('docImage').hidden = true;
    $('docCam').hidden = false;
  } else if (video === $('liveVideo')) {
    $('liveCamera').hidden = false;
  }
  const epoch = state.epoch;
  const loop = state.loop;
  if (!navigator.mediaDevices?.getUserMedia) {
    throw new Error('Tu navegador no permite acceso a la cámara aquí. Abre este enlace en Chrome o Safari con HTTPS.');
  }

  video.muted = true;
  video.playsInline = true;

  const attempts = [];
  if (deviceId) {
    attempts.push({
      audio: false,
      video: {
        deviceId: { exact: deviceId },
        width: { ideal: facingMode === 'environment' ? 1600 : 1280 },
        height: { ideal: facingMode === 'environment' ? 1200 : 720 },
      },
    });
  }
  attempts.push({
    audio: false,
    video: {
      facingMode: { ideal: facingMode },
      width: { ideal: facingMode === 'environment' ? 1600 : 1280 },
      height: { ideal: facingMode === 'environment' ? 1200 : 720 },
    },
  });
  attempts.push({ audio: false, video: { facingMode } });
  attempts.push({ audio: false, video: true });

  let stream = null;
  let lastErr = null;
  for (const constraints of attempts) {
    try {
      stream = await navigator.mediaDevices.getUserMedia(constraints);
      break;
    } catch (err) {
      lastErr = err;
      if (err?.name === 'NotAllowedError' || err?.name === 'PermissionDeniedError' || err?.name === 'SecurityError') {
        break;
      }
    }
  }
  if (!stream) {
    throw new Error(cameraErrorMessage(lastErr));
  }

  if (epoch !== state.epoch || loop !== state.loop) {
    stream.getTracks().forEach((t) => t.stop());
    throw new Error('Captura cancelada.');
  }

  state.stream = stream;
  video.srcObject = stream;
  // Never hang indefinitely on video.play() when autoplay already started the stream.
  try {
    const playPromise = video.play();
    if (playPromise && typeof playPromise.then === 'function') {
      await Promise.race([playPromise, new Promise((r) => setTimeout(r, 1500))]);
    }
  } catch (err) {
    if (video.paused && !video.videoWidth) {
      stream.getTracks().forEach((t) => t.stop());
      state.stream = null;
      throw new Error(cameraErrorMessage(err));
    }
  }

  const ready = await waitForVideoReady(video, 3500);
  if (epoch !== state.epoch || loop !== state.loop) {
    stream.getTracks().forEach((t) => t.stop());
    throw new Error('Captura cancelada.');
  }
  if (!ready) {
    stream.getTracks().forEach((t) => t.stop());
    state.stream = null;
    throw new Error('La cámara no entregó imagen. Verifica permisos o prueba otra cámara.');
  }

  populateCameras();

  if (video === $('liveVideo')) {
    const fps = stream.getVideoTracks()[0]?.getSettings?.().frameRate || '—';
    const res = `Resolución real: ${video.videoWidth} × ${video.videoHeight} px · ${fps} FPS`;
    state.lastCameraRes = res;
    text('cameraResolution', res);
    const aspect = video.videoWidth / video.videoHeight;
    if (Number.isFinite(aspect) && aspect > 0.3 && aspect < 3.5) {
      $('liveCamera').style.setProperty('--video-aspect', String(aspect));
    }
    syncFocusMask();
    acquireWakeLock();
  }
}

function captureFrameBlob(video, maxSide = 1600, quality = 0.88) {
  if (!video.videoWidth || video.readyState < 2) {
    throw new Error('Cámara no disponible.');
  }
  const canvas = $('capture');
  const scale = Math.min(1, maxSide / Math.max(video.videoWidth, video.videoHeight));
  canvas.width = Math.round(video.videoWidth * scale);
  canvas.height = Math.round(video.videoHeight * scale);
  canvas.getContext('2d').drawImage(video, 0, 0, canvas.width, canvas.height);
  // Fast hardware/SIMD JPEG encoding keeps browser UI completely smooth.
  return new Promise((resolve, reject) =>
    canvas.toBlob(
      (b) => {
        canvas.width = 0;
        canvas.height = 0;
        if (b) resolve(b);
        else reject(new Error('No se pudo capturar la imagen.'));
      },
      'image/jpeg',
      quality,
    ),
  );
}

// Reset flow
async function resetAll() {
  state.epoch++;
  stopCamera();
  const sid = state.sid;
  state.sid = null;
  state.docPreview = '';
  state.result = null;
  state.busy = false;
  state.lastCameraRes = '';
  state.lastProcessingRate = '';

  for (const id of ['docImage', 'docCrop', 'resultDoc', 'resultSelfie']) setImg(id, null);
  for (const id of ['docChecks', 'liveChecks', 'gestures', 'resultChecks', 'ocr', 'json']) {
    $(id).replaceChildren();
  }
  $('gestures').dataset.key = '';
  $('docPortraitBox').classList.remove('is-loading');
  $('docCropEmpty').hidden = false;
  $('docPlaceholder').hidden = false;
  $('ocr').hidden = true;
  clearPreview();
  updateRing(0);
  setCue('camera');
  text('progressText', '0 % · Preparación');
  text('cameraResolution', '');
  text('processingRate', '');
  closeSettings();
  $('next').disabled = true;
  $('docFile').value = '';
  $('selfieFile').value = '';
  $('agree').checked = false;
  $('begin').disabled = true;
  $('liveStart').disabled = false;
  $('docOpen').disabled = false;
  showNotice('docMessage', 'Selecciona o captura una imagen para continuar.');
  text('instruction', 'Activa tu cámara');
  text('liveMessage', 'Mira de frente con buena iluminación frontal.');
  showSection('consent');

  if (sid) {
    await apiRequest('/sessions/' + encodeURIComponent(sid), 'DELETE').catch(() => {});
  }
}

// Health check
async function loadHealth() {
  try {
    state.health = await apiRequest('/health');
    showHealth(
      state.health.ready ? 'Motor listo' : explain(state.health.code),
      state.health.ready ? 'ok' : 'bad',
    );
    $('begin').disabled = !state.health.ready || !$('agree').checked;
  } catch (e) {
    showHealth(explain(e.message), 'bad');
  }
}

// Step 1: Document analysis
async function analyzeDocument(rawFile) {
  if (!rawFile || state.busy) return;
  const epoch = state.epoch;
  state.busy = true;
  stopCamera();
  $('next').disabled = true;
  $('docOpen').disabled = true;
  $('docFile').disabled = true;
  $('docFileLabel').classList.add('disabled');
  $('docPlaceholder').hidden = true;
  setImg('docCrop', null);
  $('docCropEmpty').hidden = false;
  $('docPortraitBox').classList.add('is-loading');
  $('docChecks').replaceChildren();
  $('ocr').hidden = true;
  state.docPreview = '';
  showNotice('docMessage', 'Analizando el documento…');

  try {
    const maxBytes = state.health?.max_image_bytes || 5242880;
    const { blob, resized } = await prepareUploadBlob(rawFile, maxBytes, 1280);
    if (epoch !== state.epoch) return;
    setImg('docImage', URL.createObjectURL(blob));
    if (resized) {
      showNotice('docMessage', 'Imagen optimizada automáticamente. Analizando…');
    }

    const r = await apiRequest(sessionPath() + '/document', 'POST', blob);
    if (epoch !== state.epoch) return;

    setImg('docCrop', r.preview);
    $('docCropEmpty').hidden = !r.preview;
    renderQuality('docChecks', r.quality);

    if (r.ocr && r.ocr.status !== 'DISABLED' && r.ocr.status !== 'NOT_EXECUTED') {
      $('ocr').hidden = false;
      const ids = (r.ocr.id_candidates || []).map(
        (v) => v.value + (v.checksum_valid ? ' (dígito válido)' : ' (revisar)'),
      );
      const expText = r.ocr.expiration_date
        ? `Vence: ${r.ocr.expiration_date} (${r.ocr.is_expired ? 'vencida' : 'vigente'})`
        : '';
      const parts = [r.ocr.nombres, r.ocr.apellidos, ...ids, expText].filter(Boolean);
      $('ocr').textContent =
        'OCR orientativo: ' + (parts.length ? parts.join(' · ') : r.ocr.status);
    }

    if (r.accepted) {
      state.docPreview = r.preview;
      $('next').disabled = false;
      const msg = r.quality.secondary_portrait_ignored
        ? 'Retrato principal seleccionado correctamente (imagen de seguridad ignorada).'
        : 'Retrato detectado con buena calidad. Confirma para continuar.';
      showNotice('docMessage', msg, 'ok');
      speakNow('Retrato de la cédula detectado con buena calidad. Pulsa Confirmar retrato y continuar.', true);
    } else {
      const reasons = (r.quality.reasons || []).map(explain).join(' ');
      showNotice('docMessage', 'Repite la captura: ' + reasons, 'bad');
      speakNow('No se pudo validar el documento. ' + reasons, true);
    }
  } catch (e) {
    if (epoch === state.epoch) {
      if (!$('docImage').src) $('docPlaceholder').hidden = false;
      const msg = explain(e.message);
      showNotice('docMessage', msg, 'bad');
      speakNow(msg, true);
    }
  } finally {
    if (epoch === state.epoch) {
      state.busy = false;
      $('docPortraitBox').classList.remove('is-loading');
      $('docOpen').disabled = false;
      $('docFile').disabled = false;
      $('docFileLabel').classList.remove('disabled');
      $('docFile').value = '';
    }
  }
}

// Step 2: Live capture & guided feedback
function updateStage(r) {
  const warn = r.warning;
  const gestureMode = r.gesture_mode || r.mode;
  setDirectionArrow(warn);
  updateGestureMeter(r);

  if (!warn && r.stage !== state.lastStage) {
    if (state.lastStage === 'BASELINE' && (r.stage === 'SMILE' || r.stage === 'BLINK' || r.stage === 'STABLE')) {
      playCue('aligned');
    } else if ((state.lastStage === 'SMILE' || state.lastStage === 'BLINK') && r.stage === 'STABLE') {
      playCue('gesture');
    }
    state.lastStage = r.stage;
  }

  const title = warn
    ? explain(warn)
    : r.stage === 'BLINK' && r.gesture_detected
      ? 'Ahora abre los ojos'
      : r.stage === 'SMILE' && r.gesture_detected
        ? '¡Muy bien! Relaja tu sonrisa'
        : STAGE_LABELS[r.stage] || 'Preparando cámara';

  text('instruction', title);
  guideVoice(title);

  const sub = warn
    ? 'Ajusta suavemente tu posición.'
    : r.stage === 'BLINK'
      ? r.gesture_detected
        ? 'Abre ambos ojos y mira de frente.'
        : 'Cierra ambos ojos un instante.'
      : r.stage === 'SMILE'
        ? r.gesture_detected
          ? 'Vuelve a una expresión natural mirando de frente.'
          : 'Sonríe ligeramente hasta llenar la barra.'
        : r.stage === 'COUNTDOWN'
          ? 'No necesitas pulsar ningún botón.'
          : gestureMode === 'ACCESSIBLE'
            ? 'Modo sin gestos activo: mantén la mirada al frente o captura manualmente.'
            : 'Mantén tu rostro centrado dentro del óvalo.';
  text('liveMessage', sub);

  if (warn) setCue('warn');
  else if (r.stage === 'SMILE') setCue('smile');
  else if (r.stage === 'BLINK') setCue('blink');
  else if (r.stage === 'CAPTURE_READY') setCue('check');
  else setCue('face');

  const visualState = warn
    ? 'adjust'
    : r.stage === 'COUNTDOWN' || r.stage === 'CAPTURE_READY'
      ? 'ready'
      : r.stage === 'BASELINE'
        ? 'adjust'
        : 'working';
  const percent = updateRing(r.progress, visualState);
  const phaseLabel =
    r.stage === 'COUNTDOWN'
      ? 'Capturando'
      : r.stage === 'STABLE'
        ? 'Estabilidad'
        : r.stage === 'BASELINE'
          ? 'Encuadre'
          : 'Prueba guiada';
  text('progressText', `${percent} % · ${phaseLabel}`);

  setTimeoutBadge(r.remaining_timeout);

  $('countdown').hidden = r.countdown == null || Boolean(warn);
  if (!$('countdown').hidden) {
    text('countdown', String(r.countdown));
    playCue('countdown-' + r.countdown);
  } else if (lastTone?.startsWith('countdown-')) {
    lastTone = null;
  }

  const passed = r.passed || [];
  const signature = JSON.stringify([passed, r.stage, gestureMode]);
  if ($('gestures').dataset.key !== signature) {
    $('gestures').dataset.key = signature;
    $('gestures').replaceChildren();
    appendCheck(
      'gestures',
      'Encuadre',
      passed.includes('BASELINE') ? 'Listo' : 'En curso',
      passed.includes('BASELINE') ? 'good' : 'warn',
    );
    appendCheck(
      'gestures',
      'Gesto sencillo',
      gestureMode === 'ACCESSIBLE'
        ? 'No requerido (asistido)'
        : passed.includes(gestureMode)
          ? 'Listo'
          : gestureMode === 'SMILE'
            ? 'Sonrisa'
            : 'Parpadeo',
      passed.includes(gestureMode) ? 'good' : '',
    );
    appendCheck(
      'gestures',
      'Captura estable',
      passed.includes('STABLE') ? 'Lista' : 'Pendiente',
      passed.includes('STABLE') ? 'good' : '',
    );
  }

  if (r.quality) renderQuality('liveChecks', r.quality);
}

async function confirmPendingCapture() {
  if (state.busy || !state.pendingBlob) return;
  state.busy = true;
  $('usePhoto').disabled = true;
  $('repeatPhoto').disabled = true;
  const epoch = state.epoch;
  let rejectedUpload = false;

  try {
    const blob = state.pendingBlob;
    const r = state.pendingUpload
      ? await apiRequest(sessionPath() + '/selfie', 'POST', blob)
      : await apiRequest(sessionPath() + '/confirm', 'POST');
    if (epoch !== state.epoch) return;

    if (!r.result) {
      rejectedUpload = true;
      renderQuality('liveChecks', r.quality);
      setCue('warn');
      text('instruction', 'La fotografía no cumple calidad mínima');
      const reasonText = (r.quality?.reasons || []).map(explain).join(' ');
      text('captureReviewText', reasonText);
      speakNow('La fotografía no cumple calidad mínima. ' + reasonText, true);
      $('repeatPhoto').focus();
      return;
    }

    const previewSrc = r.preview || state.pendingPreview || URL.createObjectURL(blob);
    clearPreview();
    renderResult(r.result, previewSrc);
  } catch (e) {
    if (epoch === state.epoch) {
      setCue('warn');
      text('instruction', explain(e.message));
    }
  } finally {
    if (epoch === state.epoch) {
      state.busy = false;
      $('usePhoto').disabled = rejectedUpload;
      $('repeatPhoto').disabled = false;
    }
  }
}

function showCandidate(blob, verified, upload = false, stageData = null) {
  closeSettings();
  if (stageData) updateStage(stageData);
  text(
    'progressText',
    verified ? '100 % · Captura completada' : '100 % · Fotografía lista para revisión',
  );
  if (!upload) playCue('done');
  stopCamera();

  state.pendingBlob = blob;
  state.pendingPreview = stageData?.preview || '';
  state.pendingUpload = upload;

  if (!upload && verified && $('autoConfirm').checked) {
    confirmPendingCapture();
    return;
  }

  $('liveCamera').hidden = true;
  $('cameraActions').hidden = true;
  $('captureReview').hidden = false;
  $('reviewActions').hidden = false;
  $('captureShell').classList.add('reviewing');
  $('changeMode').hidden = true;
  $('selfieFile').disabled = true;
  $('selfieButton').classList.add('disabled');

  const previewUrl = URL.createObjectURL(blob);
  setImg('livePreview', previewUrl);
  $('livePreview').classList.toggle('mirrored', !upload);

  updateRing(1, 'ready');
  setCue('check');
  text('instruction', 'Fotografía capturada');
  text(
    'liveMessage',
    state.assistProfile === 'visual'
      ? 'Calidad facial e iluminación verificadas. Pulsa Enter para confirmar o R para repetir.'
      : 'Comprueba que tu rostro se vea nítido y confirma para ver el resultado.',
  );
  text(
    'captureReviewText',
    verified
      ? 'Captura y gesto básico completados correctamente.'
      : 'La fotografía se puede comparar; pasará a revisión asistida.',
  );
  $('usePhoto').disabled = false;
  $('repeatPhoto').disabled = false;
  $('usePhoto').focus();

  if ($('voiceEnabled').checked) {
    speakNow(
      verified
        ? 'Fotografía capturada con buena calidad e iluminación. Pulsa Enter para confirmar o R para repetir.'
        : 'Fotografía capturada para revisión asistida. Pulsa Enter para confirmar o R para repetir.',
      true,
    );
  }
}

async function sendManualCapture(blob, loop, epoch) {
  try {
    const r = await apiRequest(sessionPath() + '/capture', 'POST', blob);
    if (loop !== state.loop || epoch !== state.epoch) return false;
    if (r.capture_pending) {
      renderQuality('liveChecks', r.quality);
      showCandidate(blob, r.liveness_verified, false, r);
      return true;
    }
    if (r.stage) {
      updateStage(r);
    } else if (r.warning) {
      text('instruction', explain(r.warning));
      setCue('warn');
    }
    return false;
  } catch (e) {
    if (loop === state.loop && epoch === state.epoch) {
      text('instruction', explain(e.message));
      setCue('warn');
    }
    return false;
  }
}

async function frameLoop(loop, epoch) {
  let previousTime = -1;
  let lastSample = 0;
  let avgMs = 0;
  let ws = null;
  // Connect WebSocket in background so Frame #1 starts immediately over HTTP with zero delay.
  openFrameSocket().then((sock) => {
    if (sock && state.active && loop === state.loop && epoch === state.epoch) {
      ws = sock;
    } else if (sock) {
      try {
        sock.close();
      } catch {
        // Ignore
      }
    }
  });

  while (state.active && loop === state.loop && epoch === state.epoch) {
    const started = performance.now();
    try {
      const video = $('liveVideo');
      if (!video.videoWidth || video.readyState < 2) {
        await new Promise((r) => setTimeout(r, 50));
        continue;
      }
      if (video.currentTime === previousTime && !state.manualRequested) {
        await new Promise((r) => setTimeout(r, 14));
        continue;
      }
      previousTime = video.currentTime;
      const highDetail =
        state.manualRequested || state.lastStage === 'STABLE' || state.lastStage === 'COUNTDOWN';
      const blob = await captureFrameBlob(video, highDetail ? 960 : 800, highDetail ? 0.88 : 0.82);
      if (loop !== state.loop || epoch !== state.epoch) return;

      if (state.manualRequested) {
        state.manualRequested = false;
        const done = await sendManualCapture(blob, loop, epoch);
        if (done) return;
        $('manualPhoto').disabled = false;
      } else {
        let r;
        let transport = 'HTTP';
        if (ws && ws.readyState === WebSocket.OPEN) {
          try {
            r = await sendFrameOverSocket(ws, blob);
            transport = 'WS';
            if (r.error) throw new Error(r.error);
          } catch (wsErr) {
            if (wsErr.message !== 'WS_CLOSED' && wsErr.message !== 'WS_TIMEOUT') throw wsErr;
            ws = null;
            r = await apiRequest(sessionPath() + '/frame', 'POST', blob);
          }
        } else {
          r = await apiRequest(sessionPath() + '/frame', 'POST', blob);
        }
        if (loop !== state.loop || epoch !== state.epoch) return;

        if (r.capture_pending) {
          showCandidate(blob, r.liveness_verified, false, r);
          return;
        }
        if (!r.skipped) {
          updateStage(r);
          const end = performance.now();
          const rtt = end - started;
          if (lastSample) {
            const interval = end - lastSample;
            avgMs = avgMs ? avgMs * 0.8 + interval * 0.2 : interval;
            const rateStr = `${transport} · ${(1000 / avgMs).toFixed(1)} img/s · red ${rtt.toFixed(0)} ms · servidor ${r.processing_ms ?? '—'} ms`;
            state.lastProcessingRate = rateStr;
            text('processingRate', rateStr);
            if (rtt > 700 && !r.warning && r.stage !== 'COUNTDOWN') {
              text('liveMessage', 'Conexión lenta detectada. Mantén la pose 1 s o usa "Tomar foto manual".');
            }
          }
          lastSample = end;
        }
        if (r.stopped) {
          state.active = false;
          closeSocket();
          closeSettings();
          setTimeoutBadge(null);
          setDirectionArrow('');
          $('gestureMeterWrap').hidden = true;
          text('cameraLabel', 'Prueba detenida');
          setCameraControls(false, true);
          text('liveMessage', 'Puedes pulsar "Reintentar prueba" o tomar una fotografía manual.');
          speakNow('Se agotó el tiempo. Pulsa Reintentar prueba para continuar.', true);
          return;
        }
      }
    } catch (e) {
      if (loop === state.loop && epoch === state.epoch) {
        stopCamera();
        closeSettings();
        setCue('warn');
        const msg = explain(e.message);
        text('instruction', msg);
        speakNow(msg, true);
      }
      return;
    }

    const minIntervalMs = (state.health?.min_frame_interval ?? 0.08) * 1000;
    const wait = Math.max(0, minIntervalMs - (performance.now() - started));
    if (wait > 0) await new Promise((resolve) => setTimeout(resolve, wait));
  }
}

async function startChallengeOnCurrentStream(epoch) {
  const closedParam = $('allowClosedEyes').checked ? '&allow_closed_eyes=true' : '';
  const r = await apiRequest(
    sessionPath() + '/challenge?mode=' + encodeURIComponent(selectedMode()) + closedParam,
    'POST',
  );
  if (epoch !== state.epoch) return;
  state.active = true;
  state.lastStage = r.stage;
  state.loop++;
  closeSettings();
  setCameraControls(true, false);
  text('cameraLabel', '● Cámara activa');
  updateStage(r);
  frameLoop(state.loop, epoch);
}

async function startLive() {
  if (state.busy || state.active) return;
  enableSound();
  lastTone = null;
  state.busy = true;
  $('liveStart').disabled = true;
  text('liveStart', 'Iniciando cámara…');
  text('cameraLabel', 'Iniciando…');
  text('instruction', 'Iniciando cámara…');
  text('liveMessage', 'Concediendo acceso y preparando la prueba.');
  const epoch = state.epoch;
  try {
    clearPreview();
    updateRing(0);
    await openCamera($('liveVideo'), 'user', state.selectedLiveDeviceId);
    if (epoch !== state.epoch) return;
    text('instruction', 'Conectando con el servicio…');
    await startChallengeOnCurrentStream(epoch);
  } catch (e) {
    if (epoch === state.epoch) {
      stopCamera();
      closeSettings();
      setCue('warn');
      const msg = explain(e.message);
      text('instruction', msg);
      speakNow(msg, true);
    }
  } finally {
    if (epoch === state.epoch) {
      state.busy = false;
      text('liveStart', 'Activar cámara');
    }
  }
}

async function retryChallenge() {
  if (state.busy || !state.stream) return;
  enableSound();
  lastTone = null;
  state.busy = true;
  $('liveRetry').disabled = true;
  const epoch = state.epoch;
  try {
    updateRing(0);
    await startChallengeOnCurrentStream(epoch);
  } catch (e) {
    if (epoch === state.epoch) {
      stopCamera();
      setCue('warn');
      text('instruction', explain(e.message));
    }
  } finally {
    if (epoch === state.epoch) state.busy = false;
  }
}

// Step 3: Result rendering
function renderResult(r, selfiePreview) {
  stopCamera();
  state.result = r;
  showSection('result');

  setImg('resultDoc', state.docPreview);
  setImg('resultSelfie', selfiePreview);
  $('resultSelfieEmpty').hidden = Boolean(selfiePreview);

  setImg('docImage', null);
  setImg('docCrop', null);
  $('ocr').replaceChildren();
  $('docFile').value = '';

  const good = r.status === 'MATCH';
  const bad = r.status === 'NO_MATCH';
  $('verdict').className = 'verdict verdict-bar ' + (good ? 'good' : bad ? 'bad' : 'warn');
  $('statusIcon').innerHTML = good ? CUE_ICONS.check : bad ? CUE_ICONS.cross : CUE_ICONS.warn;
  const decisionText = good
    ? 'Identidad verificada (demo)'
    : bad
      ? 'No coincide'
      : 'Revisión asistida sugerida';
  text('decision', decisionText);
  text('reason', explain(r.reason_code));
  text('statusCode', `${r.status} · ${r.reason_code}`);

  text('score', r.similarity_score === null ? '—' : r.similarity_score.toFixed(4));

  const t = r.thresholds;
  const lowPct = Math.max(0, Math.min(100, t.review * 100));
  const highPct = Math.max(lowPct, Math.min(100, t.match * 100));
  $('scale').style.background = `linear-gradient(to right, #cf6c69 0% ${lowPct}%, #dfb44a ${lowPct}% ${highPct}%, #4ea373 ${highPct}% 100%)`;

  $('scoreMarker').hidden = r.similarity_score === null;
  if (r.similarity_score !== null) {
    const markerPct = Math.max(0, Math.min(100, r.similarity_score * 100));
    $('scoreMarker').style.left = markerPct + '%';
  }
  text('reviewThreshold', `Revisión: ${t.review.toFixed(2)}`);
  text('matchThreshold', `Aceptación: ${t.match.toFixed(2)}`);

  $('resultChecks').replaceChildren();
  appendCheck(
    'resultChecks',
    'Calidad documento',
    r.document_quality?.passed ? 'Superada' : 'No superada',
    r.document_quality?.passed ? 'good' : 'warn',
  );
  appendCheck(
    'resultChecks',
    'Calidad selfie',
    r.live_quality?.passed ? 'Superada' : 'No evaluada',
    r.live_quality?.passed ? 'good' : 'warn',
  );
  appendCheck(
    'resultChecks',
    'Prueba de vida',
    r.liveness.status === 'PASSED' ? 'Básica superada' : 'No verificada',
    r.liveness.status === 'PASSED' ? 'good' : 'warn',
  );
  appendCheck(
    'resultChecks',
    'Continuidad facial',
    r.liveness.identity_continuity ? 'Superada' : 'No verificada',
    r.liveness.identity_continuity ? 'good' : 'warn',
  );
  appendCheck(
    'resultChecks',
    'Modo de captura',
    CAPTURE_MODE_LABELS[r.capture_mode] || r.capture_mode,
  );
  if (r.liveness.best_frame_used) {
    appendCheck('resultChecks', 'Selección de mejor cuadro', 'Aplicada', 'good');
  }

  $('json').textContent = JSON.stringify(r, null, 2);
  speakNow(`${decisionText}. ${explain(r.reason_code)}`, true);

  if (state.health?.apex_origin && window.parent !== window) {
    window.parent.postMessage(
      { type: 'UTPL_IDENTITY_RESULT', sessionId: state.sid },
      state.health.apex_origin,
    );
  }
}

// Accessibility & profile bindings
$('profileFieldset').addEventListener('change', (e) => {
  if (e.target.name === 'assistProfile') {
    applyAssistProfile(e.target.value, e.target.value === 'visual');
  }
});

$('quickVoiceSkip').onclick = () => {
  applyAssistProfile('visual', true);
  $('agree').focus();
};

$('a11yVoiceBtn').onclick = () => {
  $('voiceEnabled').checked = !$('voiceEnabled').checked;
  if ($('voiceEnabled').checked) {
    enableSound();
    speakNow('Guía por voz activada.', true);
  } else if ('speechSynthesis' in window) {
    speechSynthesis.cancel();
  }
  syncA11yUI();
};

$('a11yContrastBtn').onclick = () => {
  state.highContrast = !state.highContrast;
  syncA11yUI();
};

$('a11yTextBtn').onclick = () => {
  state.textScale = (state.textScale + 1) % 3;
  syncA11yUI();
};

window.addEventListener('keydown', (e) => {
  if (e.altKey || e.ctrlKey || e.metaKey) return;
  const tag = document.activeElement?.tagName;
  if (tag === 'INPUT' || tag === 'TEXTAREA' || tag === 'SELECT') return;
  const key = e.key.toLowerCase();
  if (key === 'v' && !$('live').hidden) {
    $('voiceEnabled').checked = !$('voiceEnabled').checked;
    if ($('voiceEnabled').checked) speakNow('Guía por voz activada.', true);
    else if ('speechSynthesis' in window) speechSynthesis.cancel();
    syncA11yUI();
  } else if (key === 'r' && !$('reviewActions').hidden && !$('repeatPhoto').disabled) {
    $('repeatPhoto').click();
  }
});

// Event bindings
$('openSettings').onclick = openSettings;
$('changeMode').onclick = openSettings;
$('closeSettings').onclick = closeSettings;
$('saveSettings').onclick = closeSettings;
$('modeField').addEventListener('change', syncModeSummary);
syncModeSummary();

$('soundEnabled').addEventListener('change', () => {
  if ($('soundEnabled').checked) enableSound();
});

$('voiceEnabled').onchange = () => {
  lastSpoken = '';
  queuedVoice = '';
  if (!$('voiceEnabled').checked && 'speechSynthesis' in window) {
    speechSynthesis.cancel();
  } else if (state.active) {
    guideVoice($('instruction').textContent);
  }
  syncA11yUI();
};

$('agree').onchange = () => {
  $('begin').disabled = !state.health?.ready || !$('agree').checked;
};

$('begin').onclick = async () => {
  if (state.busy) return;
  state.busy = true;
  $('begin').disabled = true;
  try {
    const r = await apiRequest('/sessions', 'POST');
    state.sid = r.session_id;
    showSection('doc');
    populateCameras();
  } catch (e) {
    showHealth(explain(e.message), 'bad');
  } finally {
    state.busy = false;
    $('begin').disabled = !state.health?.ready || !$('agree').checked;
  }
};

// Document file, Drag & Drop, Paste, and Camera
$('docFile').onchange = (e) => {
  if (e.target.files[0]) analyzeDocument(e.target.files[0]);
};

const dropzone = $('docPlaceholder');
dropzone.onclick = () => {
  if (!state.busy) $('docFile').click();
};
dropzone.onkeydown = (e) => {
  if ((e.key === 'Enter' || e.key === ' ') && !state.busy) {
    e.preventDefault();
    $('docFile').click();
  }
};
for (const ev of ['dragenter', 'dragover']) {
  dropzone.addEventListener(ev, (e) => {
    e.preventDefault();
    dropzone.classList.add('drag-over');
  });
}
for (const ev of ['dragleave', 'drop']) {
  dropzone.addEventListener(ev, (e) => {
    e.preventDefault();
    dropzone.classList.remove('drag-over');
  });
}
dropzone.addEventListener('drop', (e) => {
  const file = e.dataTransfer?.files?.[0];
  if (file) analyzeDocument(file);
});

window.addEventListener('paste', (e) => {
  if ($('doc').hidden || state.busy) return;
  const item = Array.from(e.clipboardData?.items || []).find((i) => i.type.startsWith('image/'));
  const file = item?.getAsFile();
  if (file) analyzeDocument(file);
});

$('docCameraSelect').onchange = async (e) => {
  state.selectedDocDeviceId = e.target.value;
  if (!$('docCam').hidden && !state.busy) {
    const epoch = state.epoch;
    try {
      await openCamera($('docVideo'), 'environment', state.selectedDocDeviceId);
      $('docCam').hidden = false;
      $('docAutoRow').hidden = false;
      $('docCameraRow').hidden = !state.hasMultipleCameras;
      $('docSnap').hidden = false;
      $('docStop').hidden = false;
      state.docProbeLoop++;
      docProbeLoop(state.docProbeLoop, epoch);
    } catch (err) {
      showNotice('docMessage', explain(err.message), 'bad');
    }
  }
};

$('liveCameraSelect').onchange = (e) => {
  state.selectedLiveDeviceId = e.target.value;
};

async function docProbeLoop(probeId, epoch) {
  let consecutiveReady = 0;
  let lastDocSpoken = '';
  while (probeId === state.docProbeLoop && epoch === state.epoch && !$('docCam').hidden && state.stream) {
    if (!$('docAutoCapture').checked || state.busy) {
      await new Promise((r) => setTimeout(r, 350));
      continue;
    }
    try {
      const probeBlob = await captureFrameBlob($('docVideo'), 800, 0.82);
      if (probeId !== state.docProbeLoop || epoch !== state.epoch) return;
      const r = await apiRequest(sessionPath() + '/document-probe', 'POST', probeBlob);
      if (probeId !== state.docProbeLoop || epoch !== state.epoch) return;

      if (r.ready) {
        consecutiveReady++;
        $('docCamHint').classList.add('ready');
        text('docCamHint', '¡Cédula detectada! Mantén firme…');
        if (consecutiveReady >= 2) {
          playCue('done');
          speakNow('Cédula detectada con buena calidad. Capturando.', true);
          const crisp = await captureFrameBlob($('docVideo'), 1280, 0.86);
          await analyzeDocument(crisp);
          return;
        }
      } else {
        consecutiveReady = 0;
        $('docCamHint').classList.remove('ready');
        const hint = r.warning === 'DOCUMENT_FACE_NOT_FOUND'
          ? 'Muestra el frente de tu cédula a la cámara'
          : explain(r.warning) || 'Ajusta la posición de la cédula';
        text('docCamHint', hint);
        if (hint !== lastDocSpoken) {
          lastDocSpoken = hint;
          speakNow(hint);
        }
      }
    } catch {
      // Transient frame/probe error; keep probing gently
    }
    await new Promise((r) => setTimeout(r, 600));
  }
}

$('docOpen').onclick = async () => {
  if (state.busy) return;
  state.busy = true;
  $('docOpen').disabled = true;
  const epoch = state.epoch;
  try {
    enableSound();
    $('docCam').hidden = false;
    await openCamera($('docVideo'), 'environment', state.selectedDocDeviceId);
    $('docCam').hidden = false;
    $('docAutoRow').hidden = false;
    $('docCameraRow').hidden = !state.hasMultipleCameras;
    $('docPlaceholder').hidden = true;
    $('docImage').hidden = true;
    $('docSnap').hidden = false;
    $('docStop').hidden = false;
    $('next').disabled = true;
    $('docCamHint').classList.remove('ready');
    const autoOn = $('docAutoCapture').checked;
    text('docCamHint', autoOn ? 'Inclina levemente la cédula para evitar reflejos…' : 'Inclina un poco la cédula (sin reflejos) y pulsa Capturar');
    showNotice(
      'docMessage',
      autoOn
        ? 'Inclina levemente la cédula para evitar brillo en el holograma. Se capturará automáticamente.'
        : 'Inclina levemente la cédula para evitar reflejos del holograma y pulsa "Capturar documento".',
    );
    speakNow('Cámara de documento activa. Coloca el frente de tu cédula frente a la cámara.', true);
    state.docProbeLoop++;
    if (autoOn) docProbeLoop(state.docProbeLoop, epoch);
  } catch (e) {
    stopCamera();
    $('docPlaceholder').hidden = Boolean(state.docPreview);
    $('docImage').hidden = !state.docPreview;
    showNotice('docMessage', explain(e.message), 'bad');
  } finally {
    state.busy = false;
    $('docOpen').disabled = false;
  }
};

$('docAutoCapture').onchange = () => {
  state.docProbeLoop++;
  if ($('docAutoCapture').checked && !$('docCam').hidden && state.stream) {
    text('docCamHint', 'Muestra el frente de tu cédula a la cámara…');
    docProbeLoop(state.docProbeLoop, state.epoch);
  } else {
    $('docCamHint').classList.remove('ready');
    text('docCamHint', 'Encuadra la cédula y pulsa Capturar documento');
  }
};

$('docSnap').onclick = async () => {
  try {
    await analyzeDocument(await captureFrameBlob($('docVideo'), 1280, 0.86));
  } catch (e) {
    showNotice('docMessage', explain(e.message), 'bad');
  }
};

$('docStop').onclick = () => {
  stopCamera();
  $('docPlaceholder').hidden = Boolean(state.docPreview);
  $('docImage').hidden = !state.docPreview;
  $('next').disabled = !state.docPreview;
};

$('next').onclick = () => {
  if (!state.docPreview) return;
  stopCamera();
  showSection('live');
  setCue('camera');
};

// Live controls
$('liveStart').onclick = startLive;
$('liveRetry').onclick = retryChallenge;

$('liveStop').onclick = () => {
  stopCamera();
  closeSettings();
  updateRing(0);
  setCue('camera');
  text('instruction', 'Cámara detenida');
  text('liveMessage', 'Activa la cámara para comenzar nuevamente o cambia el modo.');
};

$('manualPhoto').onclick = async () => {
  if (state.busy || !state.stream) return;
  $('manualPhoto').disabled = true;
  if (state.active) {
    state.manualRequested = true;
    text('liveMessage', 'Preparando fotografía manual…');
    return;
  }
  const epoch = state.epoch;
  const loop = state.loop;
  state.busy = true;
  try {
    const blob = await captureFrameBlob($('liveVideo'), 960, 0.88);
    const done = await sendManualCapture(blob, loop, epoch);
    if (!done && loop === state.loop) $('manualPhoto').disabled = false;
  } catch (e) {
    text('instruction', explain(e.message));
    if (loop === state.loop) $('manualPhoto').disabled = false;
  } finally {
    if (epoch === state.epoch) state.busy = false;
  }
};

$('selfieFile').onchange = async (e) => {
  const file = e.target.files[0];
  e.target.value = '';
  if (!file || state.busy) return;
  try {
    const maxBytes = state.health?.max_image_bytes || 5242880;
    const { blob } = await prepareUploadBlob(file, maxBytes, 1600);
    showCandidate(blob, false, true);
  } catch (err) {
    closeSettings();
    setCue('warn');
    text('instruction', explain(err.message));
  }
};

$('repeatPhoto').onclick = async () => {
  if (state.busy) return;
  state.busy = true;
  const epoch = state.epoch;
  try {
    await apiRequest(sessionPath() + '/capture', 'DELETE');
    if (epoch !== state.epoch) return;
    clearPreview();
    updateRing(0);
    setCue('camera');
    closeSettings();
    text('instruction', 'Activa la cámara para repetir la foto');
    text('liveMessage', 'Puedes cambiar el modo de captura desde Opciones.');
    $('liveStart').focus();
  } catch (e) {
    text('instruction', explain(e.message));
  } finally {
    if (epoch === state.epoch) state.busy = false;
  }
};

$('usePhoto').onclick = confirmPendingCapture;

$('exportReport').onclick = () => {
  if (!state.result) return;
  downloadTechnicalReport(state.result, {
    version: state.health?.version,
    cameraResolution: state.lastCameraRes,
    processingRate: state.lastProcessingRate,
  });
};

$('copyLinkBtn').onclick = async () => {
  try {
    await navigator.clipboard.writeText(location.href);
    text('copyLinkBtn', 'Enlace copiado');
    setTimeout(() => text('copyLinkBtn', 'Copiar enlace'), 2000);
  } catch {
    prompt('Copia este enlace y ábrelo en Chrome o Safari:', location.href);
  }
};

setCameraControls(false, false);
setCue('camera');
checkEnvironment();
applyAssistProfile(loadStoredProfile(), false, false);
document.querySelectorAll('.reset').forEach((btn) => {
  btn.onclick = resetAll;
});
$('restart').onclick = resetAll;

window.addEventListener('pagehide', () => {
  stopCamera();
  const preserveForApex = Boolean(state.result && state.health?.apex_origin);
  if (state.sid && !preserveForApex) {
    fetch('/api/v1' + sessionPath(), { method: 'DELETE', keepalive: true }).catch(() => {});
    state.sid = null;
  }
});

loadHealth();
