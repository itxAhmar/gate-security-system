// Copyright (c) 2026 Muhammad Ahmar. See LICENSE.
// ui.js - small helpers shared by every screen. Everything that shows server data is built with h()/textContent,
// never innerHTML, so a vehicle owner called "<img onerror=...>" can only ever appear as plain text (no script injection).
import { sfx, play } from "./sfx.js";

export const $ = (s, r = document) => r.querySelector(s);
export const $$ = (s, r = document) => [...r.querySelectorAll(s)];

/** Tiny hyperscript: h("div",{class:"x",onclick:fn},"text",child). */
export function h(tag, attrs, ...kids) {
  const el = document.createElement(tag);
  if (attrs && (typeof attrs !== "object" || attrs instanceof Node || Array.isArray(attrs))) { kids.unshift(attrs); attrs = null; }
  for (const [k, v] of Object.entries(attrs || {})) {
    if (v === null || v === undefined || v === false) continue;
    if (k === "class") el.className = v;
    else if (k === "style" && typeof v === "object") Object.assign(el.style, v);
    else if (k === "dataset") Object.assign(el.dataset, v);
    else if (k.startsWith("on") && typeof v === "function") el.addEventListener(k.slice(2).toLowerCase(), v);
    else if (k === "value" || k === "checked" || k === "disabled" || k === "selected") el[k] = v;
    else el.setAttribute(k, v === true ? "" : v);
  }
  append(el, kids);
  return el;
}
export function append(el, kids) {
  for (const k of kids.flat(Infinity)) {
    if (k === null || k === undefined || k === false) continue;
    el.append(k instanceof Node ? k : document.createTextNode(String(k)));
  }
  return el;
}
export const clear = (el) => { while (el.firstChild) el.removeChild(el.firstChild); return el; };
export function icon(name, cls = "") {
  const s = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  s.setAttribute("class", "ic " + cls); s.setAttribute("aria-hidden", "true");
  const u = document.createElementNS("http://www.w3.org/2000/svg", "use"); u.setAttribute("href", "#i-" + name);
  s.append(u); return s;
}
/** The water-drop logo (a real SVG element: document.createElement("svg") would not draw). */
export function dropLogo(cls = "") {
  const s = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  s.setAttribute("class", cls); s.setAttribute("aria-hidden", "true");
  const u = document.createElementNS("http://www.w3.org/2000/svg", "use"); u.setAttribute("href", "#i-drop");
  s.append(u); return s;
}
export const debounce = (fn, ms = 250) => { let t; return (...a) => { clearTimeout(t); t = setTimeout(() => fn(...a), ms); }; };
export const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
export const initials = (name) => String(name || "?").trim().split(/\s+/).slice(0, 2).map((w) => w[0]).join("").toUpperCase() || "?";

// ---------- time (always in the server's configured time zone, so screen, reports and CSV agree) ----------
let TZ = "Asia/Karachi";
const fmtCache = {};
export function setTimezone(tz) { if (tz) { TZ = tz; Object.keys(fmtCache).forEach((k) => delete fmtCache[k]); } }
export const getTimezone = () => TZ;
function F(key, opts) { return fmtCache[key] || (fmtCache[key] = new Intl.DateTimeFormat("en-GB", { timeZone: TZ, ...opts })); }
export const fmtTime = (ts) => ts ? F("t", { hour: "2-digit", minute: "2-digit", second: "2-digit", hour12: false }).format(ts) : "";
export const fmtTimeShort = (ts) => ts ? F("ts", { hour: "2-digit", minute: "2-digit", hour12: false }).format(ts) : "";
export const fmtDate = (ts) => ts ? F("d", { day: "2-digit", month: "short", year: "numeric" }).format(ts) : "";
export const fmtDateTime = (ts) => ts ? `${fmtDate(ts)}, ${fmtTime(ts)}` : "";
export function isoDay(ts = Date.now()) {          // YYYY-MM-DD in the server time zone
  const p = Object.fromEntries(F("iso", { year: "numeric", month: "2-digit", day: "2-digit" }).formatToParts(ts).map((x) => [x.type, x.value]));
  return `${p.year}-${p.month}-${p.day}`;
}
export function relTime(ts) {
  const s = Math.max(0, Math.round((Date.now() - ts) / 1000));
  if (s < 10) return "just now"; if (s < 60) return s + " s ago";
  const m = Math.round(s / 60); if (m < 60) return m + " min ago";
  const hr = Math.round(m / 60); if (hr < 24) return hr + " h ago";
  return fmtDate(ts);
}
export function fmtDuration(ms) {
  if (ms === null || ms === undefined || ms < 0) return "";
  const m = Math.floor(ms / 60000); return m < 60 ? `${m} min` : `${Math.floor(m / 60)} h ${m % 60} min`;
}

// ---------- domain labels ----------
export const TYPE_LABEL = { Car: "Car", Bike: "Motorcycle", Van: "Bus / Van" };
export const typeIcon = (t) => ({ Car: "car", Bike: "bike", Van: "bus" }[t] || "car");
export function plateChip(plate, size = "") {
  if (!plate || plate === "-") return h("span", { class: `plate none ${size}` }, "— — —");
  return h("span", { class: `plate ${size}` }, plate);
}
export function statusChip(status) {
  const m = { MATCHED: ["ok", "check", "Matched"], UNKNOWN: ["bad", "alert", "Unknown"], UNCLEAR: ["warn", "eye-off", "Unreadable"] }[status] || ["", "info", status || "—"];
  return h("span", { class: "chip " + m[0] }, icon(m[1]), m[2]);
}
export function dirChip(d) {
  if (d === "ENTRY") return h("span", { class: "chip ok" }, icon("in"), "Entry");
  if (d === "EXIT") return h("span", { class: "chip info" }, icon("out"), "Exit");
  return h("span", { class: "chip" }, "Direction unknown");
}
export const sourceChip = (s) => s === "test_video" ? h("span", { class: "chip warn", title: "This event came from the test video, not a real camera" }, icon("film"), "Test video") : null;
export const alertStatusChip = (s) => h("span", { class: "chip " + ({ ACTIVE: "bad pulse", INVESTIGATING: "warn", ACKNOWLEDGED: "info", CLEARED: "ok" }[s] || "") }, h("span", { class: "dot" }), ({ ACTIVE: "Active", INVESTIGATING: "Investigating", ACKNOWLEDGED: "Acknowledged", CLEARED: "Cleared" }[s] || s));
export const decisionLabel = { ALLOWED: "Allowed", REFUSED: "Refused", REFERRED: "Referred to authority" };

export function animateNumber(el, to) {
  const from = Number(el.dataset.v ?? 0); to = Number(to) || 0; el.dataset.v = to;
  if (from === to || matchMedia("(prefers-reduced-motion: reduce)").matches) { el.textContent = to; return; }
  const t0 = performance.now(), dur = 650;
  const step = (t) => { const k = Math.min(1, (t - t0) / dur), e = 1 - Math.pow(1 - k, 3); el.textContent = Math.round(from + (to - from) * e); if (k < 1) requestAnimationFrame(step); };
  requestAnimationFrame(step);
}

// ---------- toasts ----------
export function toast(message, type = "info", ms = 4300) {
  const root = $("#toasts"); if (!root) return;
  const ic = { ok: "check", bad: "x", warn: "alert", info: "info" }[type] || "info";
  const el = h("div", { class: `toast ${type}`, role: type === "bad" ? "alert" : "status" }, h("span", { class: "ti" }, icon(ic, "sm")), h("span", {}, message));
  root.append(el);
  if (type === "ok") play("success"); else if (type === "bad") play("error"); else if (type === "warn") play("soft");
  while (root.children.length > 4) root.firstChild.remove();
  const kill = () => { el.classList.add("out"); setTimeout(() => el.remove(), 380); };
  const t = setTimeout(kill, ms); el.addEventListener("click", () => { clearTimeout(t); kill(); });
  return el;
}

// ---------- modals, drawers, confirmations ----------
const openLayers = [];
function trapFocus(layer, e) {
  if (e.key !== "Tab") return;
  const f = $$("a[href],button:not([disabled]),input:not([disabled]),select:not([disabled]),textarea:not([disabled]),[tabindex]:not([tabindex='-1'])", layer).filter((x) => x.offsetParent !== null);
  if (!f.length) return;
  const first = f[0], last = f[f.length - 1];
  if (e.shiftKey && document.activeElement === first) { e.preventDefault(); last.focus(); }
  else if (!e.shiftKey && document.activeElement === last) { e.preventDefault(); first.focus(); }
}
function layer(kind, { title, subtitle, body, actions, size = "", dismissible = true, onClose }) {
  const prev = document.activeElement;
  const panel = h("div", { class: `${kind} ${size}${kind === "modal" ? "" : ""}`, role: "dialog", "aria-modal": "true", "aria-label": title || "Dialog" });
  const back = h("div", { class: "modal-back" + (kind === "drawer" ? " drawer-back" : "") }, panel);
  let closed = false;
  const api = {
    el: panel, back,
    close(result) {
      if (closed) return; closed = true;
      back.classList.add("closing"); play("close");
      setTimeout(() => { back.remove(); const i = openLayers.indexOf(api); if (i >= 0) openLayers.splice(i, 1); prev && prev.focus && prev.isConnected && prev.focus(); onClose && onClose(result); }, 240);
    },
    setBusy(btn, v) { setBusy(btn, v); },
  };
  if (title) {
    panel.append(h("div", { class: "row", style: { alignItems: "flex-start", marginBottom: "14px" } },
      h("div", { class: "grow" }, h("h2", {}, title), subtitle ? h("p", { class: "muted small" }, subtitle) : null),
      dismissible ? h("button", { class: "btn btn-ghost icon-btn btn-sm", "aria-label": "Close", onclick: () => api.close() }, icon("x")) : null));
  }
  const content = typeof body === "function" ? body(api) : body;
  if (content) panel.append(content);
  if (actions) panel.append(h("div", { class: "modal-actions" }, typeof actions === "function" ? actions(api) : actions));
  back.addEventListener("pointerdown", (e) => { if (dismissible && e.target === back) api.close(); });
  back.addEventListener("keydown", (e) => { if (e.key === "Escape" && dismissible) { e.stopPropagation(); api.close(); } else trapFocus(panel, e); });
  $("#modal-root").append(back); openLayers.push(api); play("open");
  setTimeout(() => { const f = panel.querySelector("[autofocus],input:not([type=hidden]),select,textarea") || panel.querySelector(".btn-primary") || panel; f.focus && f.focus({ preventScroll: true }); }, 60);
  return api;
}
export const modal = (o) => layer("modal", o);
export const drawer = (o) => layer("drawer", o);
export const closeAllLayers = () => [...openLayers].forEach((l) => l.close());
export function confirmBox({ title, message, confirmText = "Confirm", danger = false, cancelText = "Cancel" }) {
  return new Promise((resolve) => {
    let result = false;
    layer("modal", { title, size: "", onClose: () => resolve(result),
      body: h("p", { class: "muted" }, message),
      actions: (m) => [h("button", { class: "btn", onclick: () => m.close() }, cancelText),
        h("button", { class: "btn " + (danger ? "btn-danger" : "btn-primary"), "data-sfx": danger ? "danger" : "primary", onclick: () => { result = true; m.close(); } }, confirmText)] });
  });
}
export function lightbox(src, alt = "") {
  const img = h("img", { class: "lightbox", src, alt });
  const back = h("div", { class: "modal-back", style: { cursor: "zoom-out" } }, img);
  back.addEventListener("pointerdown", () => { back.classList.add("closing"); setTimeout(() => back.remove(), 240); });
  document.addEventListener("keydown", function esc(e) { if (e.key === "Escape") { back.remove(); document.removeEventListener("keydown", esc); } });
  $("#modal-root").append(back); play("open");
}

export function setBusy(btn, v) { if (!btn) return; btn.classList.toggle("loading", !!v); btn.disabled = !!v; }
export async function withBusy(btn, fn) { setBusy(btn, true); try { return await fn(); } finally { setBusy(btn, false); } }

// ---------- form building blocks ----------
export function field(label, input, hint, cls = "") {
  const id = "f" + Math.random().toString(36).slice(2, 8);
  if (input.setAttribute && !input.id) input.id = id;
  return h("div", { class: "field " + cls }, h("label", { for: input.id || id }, label), input, hint ? h("span", { class: "hint" }, hint) : null);
}
export function selectBox(options, value, attrs = {}) {
  const s = h("select", { class: "input", ...attrs }, options.map(([v, l]) => h("option", { value: v }, l)));
  s.value = value ?? options[0][0]; return s;
}
export function toggle(label, checked, onChange, hint) {
  const i = h("input", { type: "checkbox", checked: !!checked });
  i.addEventListener("change", () => onChange && onChange(i.checked));
  return { input: i, el: h("label", { class: "switch" }, i, h("span", { class: "track" }, h("span", { class: "knob" })), h("span", {}, label, hint ? h("span", { class: "hint", style: { display: "block" } }, hint) : null)) };
}

/** Segmented control with a liquid thumb that stretches while it slides. options: [[value,label],...] */
export function segmented(options, value, onChange, label = "Options") {
  const wrap = h("div", { class: "seg", role: "group", "aria-label": label });
  const thumb = h("span", { class: "thumb" }); wrap.append(thumb);
  const btns = options.map(([v, l]) => {
    const b = h("button", { type: "button", "aria-pressed": String(v === value), dataset: { v } }, l);
    b.addEventListener("click", () => { if (value === v) return; value = v; btns.forEach((x) => x.setAttribute("aria-pressed", String(x === b))); place(true); onChange(v); });
    wrap.append(b); return b;
  });
  function place(anim) {
    const a = btns.find((b) => b.getAttribute("aria-pressed") === "true"); if (!a || !a.offsetWidth) return false;
    thumb.style.width = a.offsetWidth + "px"; thumb.style.transform = `translateX(${a.offsetLeft}px)`;
    if (anim) { thumb.classList.remove("moving"); void thumb.offsetWidth; thumb.classList.add("moving"); }
    return true;
  }
  let tries = 0; const first = () => { if (!place(false) && tries++ < 20) requestAnimationFrame(first); }; requestAnimationFrame(first);
  if ("ResizeObserver" in window) new ResizeObserver(() => place(false)).observe(wrap);
  wrap.set = (v) => { value = v; btns.forEach((x) => x.setAttribute("aria-pressed", String(x.dataset.v === v))); place(true); };
  return wrap;
}

export const skeletons = (n = 3, h2 = 64) => Array.from({ length: n }, () => h("div", { class: "skeleton", style: { height: h2 + "px", marginBottom: "10px" } }));
export function emptyState(ic, text, sub) {
  return h("div", { class: "empty" }, icon(ic, "ic-big"), h("b", {}, text), sub ? h("span", { class: "small" }, sub) : null);
}
export function imgWithFallback(src, alt, cls, onclick) {
  const i = h("img", { class: cls || "", alt, loading: "lazy", src });
  i.addEventListener("error", () => { const p = h("div", { class: (cls || "") + " pic-missing", style: { display: "grid", placeItems: "center", color: "var(--ink-3)", fontSize: "12px", background: "var(--hair)", borderRadius: "10px", minHeight: "40px" } }, "No picture"); i.replaceWith(p); });
  if (onclick) i.addEventListener("click", onclick);
  return i;
}
export { sfx };

// ---------- local day boundaries in the server time zone (for the date filters) ----------
function tzOffsetMs(ts, tz) {
  const p = Object.fromEntries(new Intl.DateTimeFormat("en-US", { timeZone: tz, hourCycle: "h23", year: "numeric", month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit", second: "2-digit" }).formatToParts(ts).map((x) => [x.type, x.value]));
  return Date.UTC(+p.year, +p.month - 1, +p.day, +p.hour, +p.minute, +p.second) - Math.floor(ts / 1000) * 1000;
}
export function zonedMs(dateStr, h = 0, mi = 0, s = 0) {
  const [y, m, d] = dateStr.split("-").map(Number);
  let guess = Date.UTC(y, m - 1, d, h, mi, s);
  guess -= tzOffsetMs(guess, TZ); guess = Date.UTC(y, m - 1, d, h, mi, s) - tzOffsetMs(guess, TZ);   // second pass handles daylight-saving zones
  return guess;
}
export const dayStartMs = (dateStr) => zonedMs(dateStr, 0, 0, 0);
export const dayEndMs = (dateStr) => zonedMs(dateStr, 23, 59, 59) + 999;
export function downloadUrl(url) { const a = h("a", { href: url, download: "" }); document.body.append(a); a.click(); a.remove(); }
