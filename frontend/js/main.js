// Copyright (c) 2026 Muhammad Ahmar. See LICENSE.
// main.js - starts the app: sign-in, the shell (navigation + top bar), live updates, routing and idle sign-out.
import { api, get, post, ApiError } from "./api.js";
import { initFx, getMode, setMode } from "./fx.js";
import { initSfx, sfx } from "./sfx.js";
import { playIntro } from "./intro.js";
import { renderLanding } from "./landing.js";
import { logoTile } from "./brand.js";
import { showLogin, showForgot, showActivate, showReset, showForcedPassword, googleMessage } from "./auth.js";
import { $, $$, h, icon, clear, toast, setTimezone, segmented, toggle, field, confirmBox, setBusy, closeAllLayers, initials, animateNumber, skeletons } from "./ui.js";

const app = $("#app");
export const bus = new EventTarget();
export const S = { me: null, dash: null, wsOk: false };

// ---------- theme ----------
function applyTheme(t) {
  document.documentElement.dataset.theme = t;
  localStorage.setItem("ugv_theme", t);
  const m = document.querySelector('meta[name="theme-color"]'); if (m) m.content = t === "dark" ? "#08101d" : "#f4f8fc";
}
applyTheme(localStorage.getItem("ugv_theme") || "dark");   // fresh install: dark

// ---------- navigation (what each role sees: SRS 3.2 / 3.4) ----------
const NAV = [
  { r: "home", label: "Overview", ic: "home", roles: ["Admin"], title: "Overview" },
  { r: "live", label: "Live gate", ic: "video", roles: ["Admin", "Guard"], title: "Live gate" },
  { r: "alerts", label: "Alerts", ic: "bell", roles: ["Admin", "Guard"], title: "Alerts", badge: true },
  { r: "events", label: "Events", ic: "list", roles: ["Admin", "Guard"], title: "Events" },
  { r: "search", label: "Search", ic: "search", roles: ["Admin", "Guard"], title: "Search" },
  { r: "reports", label: "Reports", ic: "file", roles: ["Admin", "Guard"], title: "Reports" },
  { sep: "Administration", roles: ["Admin"] },
  { r: "records", label: "Owners & vehicles", ic: "car", roles: ["Admin"], title: "Owners & vehicles" },
  { r: "users", label: "Users", ic: "users", roles: ["Admin"], title: "Users" },
  { r: "audit", label: "Audit history", ic: "shield", roles: ["Admin"], title: "Audit history" },
  { r: "settings", label: "Settings", ic: "sliders", roles: ["Admin"], title: "Settings" },
];
const VIEWS = {
  home: () => import("./views/home.js"), live: () => import("./views/live.js"), alerts: () => import("./views/alerts.js"),
  events: () => import("./views/events.js"), search: () => import("./views/search.js"), reports: () => import("./views/reports.js"),
  records: () => import("./views/records.js"), users: () => import("./views/users.js"), audit: () => import("./views/audit.js"),
  settings: () => import("./views/settings.js"),
};
const defaultRoute = () => (S.me && S.me.role === "Admin" ? "home" : "live");
const allowed = (r) => NAV.some((n) => n.r === r && n.roles.includes(S.me.role));

// ---------- before sign-in: intro -> landing -> sign-in / activation / reset ----------
let flash = null, introShown = false, preAuthOn = false;
const pre = () => location.hash.replace(/^#\/?/, "").split("/");           // ["login","google_not_invited"], ["activate","<token>"], ...

async function preAuth() {
  if (S.me) return;
  const [page, arg] = pre();
  const done = async (me) => { history.replaceState(null, "", location.pathname); await afterLogin(me); };
  stopApp();
  if (page === "activate" && arg) return showActivate(app, arg, done);
  if (page === "reset" && arg) return showReset(app, arg, done);
  if (page === "forgot") return showForgot(app);
  if (page === "login") {
    const g = googleMessage(arg), f = flash; flash = null;
    return showLogin(app, { onSignedIn: async (me) => { sfx.play("login"); await afterLogin(me); }, message: g || (f && f.message) || "", kind: g ? "error" : (f && f.kind) || "error" });
  }
  clear(app);
  if (!introShown && !sessionStorage.getItem("ugv_intro")) { introShown = true; sessionStorage.setItem("ugv_intro", "1"); await playIntro(document.body); if (S.me) return; }
  renderLanding(app, { onSignIn: () => { location.hash = "#/login"; } });
}

async function afterLogin(me) {
  S.me = me; setTimezone(me.timezone);
  if (me.must_change_password) return showForcedPassword(app, me, { onDone: afterLogin, onSignOut: () => signOut() });
  history.replaceState(null, "", location.pathname + "#/" + defaultRoute());
  startApp();
}
export async function signOut(message = "") {
  try { await post("/api/auth/logout"); } catch { /* already signed out */ }
  S.me = null; flash = message ? { message, kind: "ok" } : null; stopApp();
  if (location.hash === "#/login") preAuth(); else location.hash = "#/login";
}
addEventListener("hashchange", () => { if (!S.me) preAuth(); });
window.addEventListener("ugv:unauth", () => { if (S.me) { S.me = null; toast("Your session ended. Please sign in again.", "warn"); flash = { message: "Your session ended. Please sign in again.", kind: "error" }; stopApp(); if (location.hash === "#/login") preAuth(); else location.hash = "#/login"; } });
window.addEventListener("ugv:mustchange", () => { if (S.me) { S.me.must_change_password = true; showForcedPassword(app, S.me, { onDone: afterLogin, onSignOut: () => signOut() }); } });

// ---------- app shell ----------
let shell = null, currentView = null, timers = [], ws = null, wsTimer = 0, wsDelay = 1000, idleTimer = 0, lastAct = Date.now(), idleWarned = false;

function stopApp() {
  timers.forEach(clearInterval); timers = []; clearTimeout(wsTimer); clearInterval(idleTimer);
  if (ws) { ws.onclose = null; try { ws.close(); } catch { /* ignore */ } ws = null; }
  if (currentView && currentView.destroy) { try { currentView.destroy(); } catch { /* ignore */ } }
  currentView = null; shell = null; S.dash = null; S.wsOk = false; closeAllLayers();
}

function startApp() {
  stopApp(); clear(app);
  const me = S.me;
  const list = h("div", { class: "nav-list" }); const ind = h("span", { class: "nav-ind" }); list.append(ind);
  NAV.filter((n) => n.roles.includes(me.role)).forEach((n) => {
    if (n.sep) { list.append(h("div", { class: "nav-sep" }, n.sep)); return; }
    const a = h("a", { class: "nav-item", href: "#/" + n.r, dataset: { r: n.r }, "aria-label": n.label }, icon(n.ic), h("span", { class: "lbl" }, n.label));
    if (n.badge) a.append(h("span", { class: "nav-badge hide", id: "nav-badge" }, "0"));
    list.append(a);
  });
  const signout = h("button", { class: "btn btn-sm btn-block", "aria-label": "Sign out" }, icon("logout", "sm"), h("span", {}, "Sign out"));
  signout.addEventListener("click", () => signOut());
  const nav = h("nav", { class: "nav glass", "aria-label": "Main" },
    h("div", { class: "brand" }, logoTile(44), h("div", {}, h("b", {}, "NPRS"), h("small", {}, "University of Layyah"))),
    list,
    h("div", { class: "nav-foot" }, h("div", { class: "me" }, h("div", { class: "avatar" }, initials(me.username)), h("div", {}, h("b", {}, me.username), h("small", {}, me.role === "Admin" ? "Administrator" : "Security guard"))), signout));

  const title = h("h1", { id: "page-title" }, ""); const sub = h("div", { class: "sub", id: "page-sub" }, "");
  const conn = h("span", { class: "chip", id: "conn", title: "Live connection to the server" }, h("span", { class: "dot" }), h("span", { class: "lbl" }, "Connecting"));
  const themeBtn = h("button", { id: "theme-btn", class: "btn icon-btn", "aria-label": "Switch light / dark", title: "Light / dark" }, icon(document.documentElement.dataset.theme === "dark" ? "sun" : "moon"));
  themeBtn.addEventListener("click", () => { const t = document.documentElement.dataset.theme === "dark" ? "light" : "dark"; applyTheme(t); clear(themeBtn).append(icon(t === "dark" ? "sun" : "moon")); });
  const dsBtn = h("button", { id: "ds-btn", class: "btn icon-btn", "aria-label": "Display and sound", title: "Display & sound", "aria-expanded": "false" }, icon(sfx.on ? "volume" : "volume-x"));
  const popWrap = h("div", { class: "pop-wrap" }, dsBtn);
  dsBtn.addEventListener("click", (e) => { e.stopPropagation(); togglePopover(popWrap, dsBtn); });
  const topbar = h("header", { class: "topbar glass" }, h("div", {}, title, sub), h("div", { class: "top-actions" }, conn, popWrap, themeBtn));
  const content = h("main", { class: "content", id: "content", tabindex: "-1" });
  shell = { nav, list, ind, content, title, sub, conn, dsBtn };
  app.append(h("div", { class: "shell" }, nav, h("div", { class: "main" }, topbar, content)));

  document.addEventListener("pointerdown", closePopoverOutside, true);
  addEventListener("resize", placeIndicator);
  addEventListener("hashchange", route);
  ["pointermove", "keydown", "pointerdown", "scroll", "touchstart"].forEach((ev) => addEventListener(ev, () => { lastAct = Date.now(); idleWarned = false; }, { passive: true, capture: true }));
  lastAct = Date.now();
  idleTimer = setInterval(checkIdle, 15000);
  connectWs();
  timers.push(setInterval(() => { if (!S.wsOk) refreshDash(); }, 8000), setInterval(refreshDash, 30000));
  refreshDash();
  if (!location.hash || !allowed(location.hash.replace(/^#\//, "").split("/")[0])) location.hash = "#/" + defaultRoute(); else route();
}

function checkIdle() {
  if (!S.me) return;
  const limit = (S.me.idle_minutes || 10) * 60000, idle = Date.now() - lastAct;
  if (idle > limit) { signOut(`Signed out after ${S.me.idle_minutes} minutes without activity.`); }
  else if (idle > limit - 60000 && !idleWarned) { idleWarned = true; toast("You will be signed out in about a minute because of inactivity. Move the mouse to stay.", "warn", 8000); }
}

// ---------- display & sound popover ----------
let openPop = null;
function closePopoverOutside(e) { if (openPop && !openPop.contains(e.target)) closePop(); }
function closePop() { if (openPop) { const p = openPop.querySelector(".pop"); p && p.remove(); openPop.querySelector("button").setAttribute("aria-expanded", "false"); openPop = null; } }
function togglePopover(wrap, btn) {
  if (openPop === wrap) { closePop(); return; }
  closePop(); openPop = wrap; btn.setAttribute("aria-expanded", "true");
  const snd = toggle("Sounds", sfx.on, (v) => { sfx.setOn(v); clear(btn).append(icon(v ? "volume" : "volume-x")); });
  const vol = h("input", { type: "range", min: "0", max: "1", step: "0.05", value: String(sfx.vol), "aria-label": "Volume" });
  vol.addEventListener("input", () => sfx.setVol(vol.value)); vol.addEventListener("change", () => sfx.play("tap"));
  const hov = toggle("Hover ticks", sfx.hover, (v) => sfx.setHover(v));
  const tests = h("div", { class: "row wrap gap-s" }, ["tap", "primary", "success", "alert"].map((n) => h("button", { class: "btn btn-sm", "data-sfx": "none", onclick: () => sfx.play(n) }, n === "tap" ? "Click" : n === "primary" ? "Button" : n === "success" ? "Done" : "Alert")));
  const fxSeg = segmented([["full", "Full"], ["lite", "Lite"], ["off", "Off"]], getMode(), (v) => setMode(v), "Liquid effects");
  const thSeg = segmented([["light", "White"], ["dark", "Dark"]], document.documentElement.dataset.theme, (v) => { applyTheme(v); const tb = $("#theme-btn"); tb && clear(tb).append(icon(v === "dark" ? "sun" : "moon")); }, "Theme");
  wrap.append(h("div", { class: "pop glass", role: "dialog", "aria-label": "Display and sound" },
    snd.el, h("div", {}, h("div", { class: "lbl" }, "Volume"), vol), hov.el, tests,
    h("div", {}, h("div", { class: "lbl", style: { marginBottom: "6px" } }, "Liquid effects"), fxSeg, h("p", { class: "hint", style: { marginTop: "6px" } }, "Use Lite or Off on a slow computer.")),
    h("div", {}, h("div", { class: "lbl", style: { marginBottom: "6px" } }, "Theme"), thSeg)));
}

// ---------- routing ----------
function placeIndicator(anim) {
  if (!shell) return;
  const a = $('.nav-item[aria-current="page"]', shell.list), ind = shell.ind;
  if (!a) { ind.classList.remove("on"); return; }
  const mobile = matchMedia("(max-width:760px)").matches;
  ind.style.setProperty("--y", a.offsetTop + "px"); ind.style.setProperty("--x", a.offsetLeft + "px"); ind.style.height = a.offsetHeight + "px";
  if (mobile) { ind.style.top = "0"; }
  ind.classList.add("on");
  if (anim === true) { ind.classList.remove("moving"); void ind.offsetWidth; ind.classList.add("moving"); }
}

const ctxFor = (root, destroyers) => ({
  root, me: S.me, S, bus,
  isAdmin: S.me.role === "Admin",
  setHeader(t, s = "") { shell.title.textContent = t; shell.sub.textContent = s; document.title = `${t} · NPRS`; },
  on(target, type, fn, opts) { target.addEventListener(type, fn, opts); destroyers.push(() => target.removeEventListener(type, fn, opts)); },
  every(ms, fn) { const t = setInterval(fn, ms); destroyers.push(() => clearInterval(t)); },
  later(fn) { destroyers.push(fn); },
  refreshDash, navigate: (r) => { location.hash = "#/" + r; },
});

let routeSeq = 0;
async function route() {
  if (!S.me || !shell) return;
  const name = location.hash.replace(/^#\//, "").split("/")[0] || defaultRoute();
  if (!allowed(name)) { location.hash = "#/" + defaultRoute(); return; }
  const seq = ++routeSeq;
  $$(".nav-item", shell.list).forEach((a) => a.toggleAttribute("aria-current", false));
  $$(".nav-item", shell.list).forEach((a) => { if (a.dataset.r === name) a.setAttribute("aria-current", "page"); });
  placeIndicator(true);
  if (currentView && currentView.destroy) { try { currentView.destroy(); } catch { /* ignore */ } }
  currentView = null; closeAllLayers();
  const item = NAV.find((n) => n.r === name);
  shell.title.textContent = item.title; shell.sub.textContent = ""; document.title = `${item.title} · NPRS`;
  const root = h("div", { class: "view" }, h("div", { class: "stack" }, skeletons(3, 90)));
  clear(shell.content).append(root);
  const destroyers = [];
  try {
    const mod = await VIEWS[name]();
    if (seq !== routeSeq) return;
    const view = h("div", { class: "view" }); shell.content.replaceChildren(view); shell.content.scrollTop = 0;
    const result = await mod.default(ctxFor(view, destroyers));
    if (seq !== routeSeq) { destroyers.forEach((f) => f()); return; }
    currentView = { destroy() { destroyers.forEach((f) => { try { f(); } catch { /* ignore */ } }); result && result.destroy && result.destroy(); } };
  } catch (e) {
    if (seq !== routeSeq) return;
    console.error(e);
    const retry = h("button", { class: "btn btn-primary" }, "Try again"); retry.addEventListener("click", route);
    shell.content.replaceChildren(h("div", { class: "view" }, h("div", { class: "card" }, h("div", { class: "empty" }, icon("alert", "ic-big"), h("b", {}, "This screen could not load"), h("span", { class: "small" }, e.message || "Unknown error"), retry))));
    currentView = { destroy() { destroyers.forEach((f) => f()); } };
  }
}

// ---------- live updates ----------
function setConn(ok) {
  S.wsOk = ok; if (!shell) return;
  shell.conn.className = "chip " + (ok ? "ok pulse" : "warn");
  shell.conn.lastChild.textContent = ok ? "Live" : "Reconnecting";
}
function connectWs() {
  if (!S.me) return;
  try {
    ws = new WebSocket(`${location.protocol === "https:" ? "wss" : "ws"}://${location.host}/ws/events`);
  } catch { wsTimer = setTimeout(connectWs, wsDelay); return; }
  ws.onopen = () => { wsDelay = 1000; setConn(true); refreshDash(); };
  ws.onmessage = (m) => {
    let msg; try { msg = JSON.parse(m.data); } catch { return; }
    if (msg.type === "alert" && S.me && S.me.sound_alerts) sfx.play("alert");
    bus.dispatchEvent(new CustomEvent("ws", { detail: msg }));
    refreshDash();
  };
  ws.onclose = () => { setConn(false); if (S.me) { wsTimer = setTimeout(connectWs, wsDelay); wsDelay = Math.min(15000, wsDelay * 1.7); } };
  ws.onerror = () => { try { ws.close(); } catch { /* ignore */ } };
}

let dashInflight = null, dashAgain = false;
/** Reload the dashboard. A call that arrives while one is running gets a promise that finishes after a FRESH reload,
 *  so "save, then refresh the screen" never shows stale data. */
export function refreshDash() {
  if (!S.me) return Promise.resolve(null);
  if (dashInflight) { dashAgain = true; return dashInflight; }
  dashInflight = (async () => {
    try {
      do {
        dashAgain = false;
        S.dash = await get("/api/dashboard");
        const n = S.dash.open_alerts_count, b = $("#nav-badge");
        if (b) { b.classList.toggle("hide", !n); if (n) animateNumber(b, n); }
        bus.dispatchEvent(new CustomEvent("dash", { detail: S.dash }));
      } while (dashAgain);
    } catch (e) { if (e instanceof ApiError && e.status === 0) setConn(false); }
    finally { dashInflight = null; }
    return S.dash;
  })();
  return dashInflight;
}

// ---------- boot ----------
(async function boot() {
  initFx(); initSfx();
  try {
    const me = await get("/api/auth/session");
    // an invitation / reset link always wins, even if somebody else is signed in on this browser
    if (me.signed_in && !(["activate", "reset"].includes(pre()[0]) && pre()[1])) await afterLogin(me); else await preAuth();
  } catch (e) {
    await preAuth();
  }
})();
