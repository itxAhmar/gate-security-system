// Copyright (c) 2026 Muhammad Ahmar. See LICENSE.
// api.js - one place that talks to the server. Every request carries the X-UGV header (CSRF guard) and the session cookie.
export class ApiError extends Error {
  constructor(message, status = 0, code = "") { super(message); this.status = status; this.code = code; }
}

function niceField(name) { return String(name || "").replace(/_/g, " ").replace(/^\w/, (c) => c.toUpperCase()); }

function messageFrom(data, status) {
  if (data && typeof data.detail === "string") return data.detail;
  if (data && Array.isArray(data.detail)) {                    // FastAPI validation errors
    return data.detail.map((d) => {
      const field = niceField(Array.isArray(d.loc) ? d.loc[d.loc.length - 1] : "");
      const msg = String(d.msg || "is not valid").replace(/^Value error, /, "");
      return field ? `${field}: ${msg}` : msg;
    }).join(" · ");
  }
  if (status === 503) return "The server is not ready or the database is unavailable. Nothing was saved.";
  if (status >= 500) return "The server had a problem. Please try again.";
  return "Something went wrong (" + status + ")";
}

export async function api(path, { method = "GET", body, form, signal, raw = false } = {}) {
  const headers = { "X-UGV": "1" };
  let payload;
  if (form) payload = form;
  else if (body !== undefined) { headers["Content-Type"] = "application/json"; payload = JSON.stringify(body); }
  let res;
  try {
    res = await fetch(path, { method, headers, body: payload, credentials: "same-origin", signal });
  } catch (e) {
    if (e.name === "AbortError") throw e;
    throw new ApiError("Cannot reach the server. Check the connection and try again.", 0, "network");
  }
  if (raw && res.ok) return res;
  let data = null;
  const ct = res.headers.get("content-type") || "";
  if (ct.includes("application/json")) { try { data = await res.json(); } catch { /* empty */ } }
  if (!res.ok) {
    const code = res.headers.get("x-error-code") || "";
    if (res.status === 401 && !path.startsWith("/api/auth/login")) window.dispatchEvent(new CustomEvent("ugv:unauth"));
    if (code === "password_change_required") window.dispatchEvent(new CustomEvent("ugv:mustchange"));
    throw new ApiError(messageFrom(data, res.status), res.status, code);
  }
  return data;
}

export const get = (p, o) => api(p, o);
export const post = (p, body, o) => api(p, { method: "POST", body: body ?? {}, ...o });
export const put = (p, body) => api(p, { method: "PUT", body });
export const patch = (p, body) => api(p, { method: "PATCH", body });
export const del = (p) => api(p, { method: "DELETE" });
export const upload = (p, file, field = "file") => { const f = new FormData(); f.append(field, file); return api(p, { method: "POST", form: f }); };
export const qs = (o) => { const p = new URLSearchParams(); Object.entries(o).forEach(([k, v]) => { if (v !== "" && v !== null && v !== undefined && v !== false) p.set(k, v === true ? "true" : v); }); const s = p.toString(); return s ? "?" + s : ""; };
