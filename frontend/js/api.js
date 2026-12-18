const ALLOWED_TYPES = new Set(['image/jpeg', 'image/png', 'image/webp']);

export async function apiRequest(path, method = 'GET', body = null, timeoutMs = 12000) {
  const canRetry =
    method === 'GET' ||
    (method === 'POST' && !body && (path === '/sessions' || path.includes('/challenge')));
  const maxAttempts = canRetry ? 2 : 1;

  for (let attempt = 1; attempt <= maxAttempts; attempt++) {
    const controller = new AbortController();
    const waitMs = attempt === 1 && canRetry ? Math.min(timeoutMs, 6000) : timeoutMs;
    const timer = setTimeout(() => controller.abort(), waitMs);
    const opts = { method, cache: 'no-store', headers: {}, signal: controller.signal };
    if (body) {
      opts.body = body;
      opts.headers['Content-Type'] = body.type || 'application/octet-stream';
    } else if (method === 'POST') {
      // Explicit Content-Length avoids reverse-proxy / Dev Tunnel stalls on empty POST bodies.
      opts.body = '{}';
      opts.headers['Content-Type'] = 'application/json';
    }

    let res;
    try {
      res = await fetch('/api/v1' + path, opts);
    } catch (err) {
      clearTimeout(timer);
      if (attempt < maxAttempts) continue;
      throw new Error(err?.name === 'AbortError' ? 'NETWORK_TIMEOUT' : 'SERVICE_ERROR');
    } finally {
      clearTimeout(timer);
    }

    const data = await res.json().catch(() => ({ detail: 'SERVICE_ERROR' }));
    if (!res.ok) {
      if (attempt < maxAttempts && res.status >= 502 && res.status <= 504) continue;
      throw new Error(typeof data.detail === 'string' ? data.detail : 'SERVICE_ERROR');
    }
    return data;
  }
  throw new Error('SERVICE_ERROR');
}

/**
 * Validate MIME type and optimize document/selfie uploads client-side (~120-200 KB)
 * so external users over mobile data or tunnels get fast uploads with crisp facial detail.
 */
export async function prepareUploadBlob(file, maxBytes = 5242880, maxSide = 1280) {
  if (!file) throw new Error('IMAGE_SIZE_INVALID');
  if (file.type && !ALLOWED_TYPES.has(file.type)) {
    throw new Error('IMAGE_FORMAT_INVALID');
  }

  let bitmap = null;
  try {
    bitmap = await createImageBitmap(file);
  } catch {
    if (file.size > maxBytes) throw new Error('IMAGE_SIZE_INVALID');
    return { blob: file, resized: false };
  }

  try {
    const needsOptimize =
      Math.max(bitmap.width, bitmap.height) > maxSide ||
      file.size > 350_000 ||
      bitmap.width * bitmap.height > 4_000_000;
    if (!needsOptimize) {
      return { blob: file, resized: false };
    }

    const scale = Math.min(1, maxSide / Math.max(bitmap.width, bitmap.height));
    const canvas = document.createElement('canvas');
    canvas.width = Math.max(32, Math.round(bitmap.width * scale));
    canvas.height = Math.max(32, Math.round(bitmap.height * scale));
    const ctx = canvas.getContext('2d');
    ctx.drawImage(bitmap, 0, 0, canvas.width, canvas.height);

    const compressed = await new Promise((resolve, reject) =>
      canvas.toBlob(
        (b) => (b ? resolve(b) : reject(new Error('IMAGE_FORMAT_INVALID'))),
        'image/jpeg',
        0.85,
      ),
    );
    canvas.width = 0;
    canvas.height = 0;

    if (compressed.size > maxBytes) {
      throw new Error('IMAGE_SIZE_INVALID');
    }
    return { blob: compressed, resized: true };
  } finally {
    bitmap.close();
  }
}

export function downloadTechnicalReport(result, telemetry = {}) {
  const payload = {
    generated_at: new Date().toISOString(),
    app_version: telemetry.version || '3.2.0',
    user_agent: navigator.userAgent,
    camera: telemetry.cameraResolution || null,
    processing: telemetry.processingRate || null,
    result,
  };
  const blob = new Blob([JSON.stringify(payload, null, 2)], { type: 'application/json' });
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url;
  a.download = `utpl-identity-report-${new Date().toISOString().slice(0, 19).replace(/[:T]/g, '-')}.json`;
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}
