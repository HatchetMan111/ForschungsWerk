// Kleiner Fetch-Wrapper mit Cookie-Auth und deutschen Fehlermeldungen.
export class ApiError extends Error {
  constructor(message, status) {
    super(message);
    this.status = status;
  }
}

function describeDetail(detail, fallback) {
  if (!detail) return fallback;
  if (typeof detail === "string") return detail;
  if (Array.isArray(detail)) {
    return detail
      .map((item) => {
        const loc = Array.isArray(item.loc) ? item.loc.filter((x) => x !== "body").join(".") : "";
        return `${loc ? loc + ": " : ""}${item.msg || JSON.stringify(item)}`;
      })
      .join("; ");
  }
  if (typeof detail === "object") return detail.message || JSON.stringify(detail);
  return String(detail);
}

export async function api(path, { method = "GET", body, signal } = {}) {
  const opts = { method, credentials: "same-origin", signal, headers: {} };
  if (body instanceof FormData) {
    opts.body = body;
  } else if (body !== undefined) {
    opts.headers["Content-Type"] = "application/json";
    opts.body = JSON.stringify(body);
  }
  let res;
  try {
    res = await fetch(path, opts);
  } catch (err) {
    if (err.name === "AbortError") throw err;
    throw new ApiError("Server nicht erreichbar. Bitte Verbindung prüfen.", 0);
  }
  const contentType = res.headers.get("content-type") || "";
  const isJson = contentType.includes("application/json");
  let data = null;
  if (isJson) {
    try {
      data = await res.json();
    } catch {
      data = null;
    }
  } else {
    data = await res.text();
  }
  if (res.status === 401) {
    window.dispatchEvent(new CustomEvent("fw-unauthorized"));
  }
  if (!res.ok) {
    throw new ApiError(describeDetail(data?.detail ?? data, `Anfrage fehlgeschlagen (HTTP ${res.status})`), res.status);
  }
  return data;
}

export function uploadFile(projectId, file) {
  const form = new FormData();
  form.append("file", file);
  return api(`/api/projects/${projectId}/upload`, { method: "POST", body: form });
}

export function fileUrl(projectId, path, { download = false } = {}) {
  const p = new URLSearchParams({ path });
  if (download) p.set("download", "1");
  return `/api/projects/${projectId}/file?${p.toString()}`;
}

export function threadEventsUrl(threadId) {
  return `/api/threads/${threadId}/events`;
}
