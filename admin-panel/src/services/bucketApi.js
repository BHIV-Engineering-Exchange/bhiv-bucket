// Backend URL comes from the frontend env file (admin-panel/.env).
// If it is not set, requests use the same origin that serves the UI.
const configuredBaseUrl = (import.meta.env.VITE_BUCKET_API_URL || "").trim();
const DEFAULT_BASE_URL = configuredBaseUrl.replace(/\/+$/, "");

export const STALE_AFTER_MS = 60_000;

export function getFreshnessState(observedAt, hasError, dataAvailable = true) {
  if (hasError) return "FAILED";
  if (!dataAvailable) return "NOT_AVAILABLE";
  if (!observedAt) return "UNKNOWN";
  return Date.now() - observedAt > STALE_AFTER_MS ? "STALE" : "HEALTHY";
}

async function requestJson(baseUrl, path, { method = "GET", body = null, timeoutMs = 15000 } = {}) {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), timeoutMs);
  const url = `${baseUrl.replace(/\/+$/, "")}${path}`;

  try {
    const res = await fetch(url, {
      method,
      headers: body ? { "Content-Type": "application/json" } : undefined,
      body: body ? JSON.stringify(body) : undefined,
      signal: controller.signal,
    });
    const text = await res.text();
    let data = null;
    try {
      data = text ? JSON.parse(text) : null;
    } catch {
      data = text;
    }
    if (!res.ok) {
      const msg =
        (data && (data.detail?.message || data.detail || data.error)) ||
        `HTTP ${res.status}`;
      throw new Error(typeof msg === "string" ? msg : JSON.stringify(msg));
    }
    return {
      ok: true,
      data,
      observedAt: Date.now(),
      sourceEndpoint: `${method} ${path}`,
      error: null,
    };
  } catch (err) {
    const message =
      err.name === "AbortError" ? `Request timed out (${timeoutMs / 1000}s)` : err.message;
    return {
      ok: false,
      data: null,
      observedAt: Date.now(),
      sourceEndpoint: `${method} ${path}`,
      error: message,
    };
  } finally {
    clearTimeout(timer);
  }
}

export const bucketApi = {
  defaultBaseUrl: DEFAULT_BASE_URL,
  getHealth: (baseUrl) => requestJson(baseUrl, "/health"),
  getLatestHash: (baseUrl) => requestJson(baseUrl, "/bucket/latest-hash"),
  getStorageStats: (baseUrl) => requestJson(baseUrl, "/bucket/storage-stats"),
  getSchemaInfo: (baseUrl) => requestJson(baseUrl, "/bucket/schema-info"),
  getCertification: (baseUrl) => requestJson(baseUrl, "/bucket/certification"),
  listArtifacts: (baseUrl, { limit = 20, offset = 0, traceId = "" } = {}) => {
    const params = new URLSearchParams();
    if (traceId.trim()) {
      params.set("trace_id", traceId.trim());
    } else {
      params.set("limit", String(limit));
      params.set("offset", String(offset));
    }
    return requestJson(baseUrl, `/bucket/artifacts?${params.toString()}`, { timeoutMs: 30000 });
  },
  getArtifact: (baseUrl, artifactId) =>
    requestJson(baseUrl, `/bucket/artifact/${encodeURIComponent(artifactId.trim())}`),
  validateReplay: (baseUrl) =>
    requestJson(baseUrl, "/bucket/validate-replay", { method: "POST", timeoutMs: 120000 }),
  validateStructure: (baseUrl, envelope) =>
    requestJson(baseUrl, "/bucket/validate-structure", { method: "POST", body: envelope }),
  getRecentAudit: (baseUrl, limit = 25) =>
    requestJson(baseUrl, `/audit/recent?limit=${limit}`, { timeoutMs: 20000 }),
  getFailedAudit: (baseUrl, limit = 25) =>
    requestJson(baseUrl, `/audit/failed?limit=${limit}`, { timeoutMs: 20000 }),
  getArtifactAudit: (baseUrl, artifactId) =>
    requestJson(baseUrl, `/audit/artifact/${encodeURIComponent(artifactId.trim())}?limit=25`),
  getScaleStatus: (baseUrl) => requestJson(baseUrl, "/metrics/scale-status"),
  getConstitutionalStatus: (baseUrl) => requestJson(baseUrl, "/constitutional/status"),
};
