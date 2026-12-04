// Copyright (c) 2026 Muhammad Ahmar. See LICENSE.
// fx.js - the liquid feel: a gooey water trail that follows the cursor, splash rings on click,
// a light that follows the pointer over buttons/cards, and a squishy ripple inside buttons.
// Everything sleeps when nothing moves (no idle CPU) and can be turned down to "Lite" or "Off".
const KEY = "ugv_fx";
const reduce = matchMedia("(prefers-reduced-motion: reduce)").matches;
let mode = localStorage.getItem(KEY) || (reduce ? "off" : "lite");   // fresh install: Lite (Full is one click away in Display & sound)
const root = document.documentElement;
let canvas, ctx, W = 0, H = 0, dpr = 1;
const SCALE = 5;                                   // the trail is simulated at 1/5 size, then smoothed up
let low, lctx, lw = 0, lh = 0;
let trail = [], rings = [], drops = [], raf = 0, last = { x: -99, y: -99 }, lastT = 0;

export function getMode() { return mode; }
export function setMode(m) {
  mode = m; root.dataset.fx = m;
  try { localStorage.setItem(KEY, m); } catch { /* ignore */ }
  if (m !== "full") { trail = []; rings = []; drops = []; if (ctx) ctx.clearRect(0, 0, W, H); }
}
export function cycleMode() { const order = ["full", "lite", "off"]; const n = order[(order.indexOf(mode) + 1) % 3]; setMode(n); return n; }

function resize() {
  dpr = Math.min(window.devicePixelRatio || 1, 1.5);
  W = innerWidth; H = innerHeight;
  canvas.width = Math.round(W * dpr); canvas.height = Math.round(H * dpr);
  lw = Math.ceil(W / SCALE); lh = Math.ceil(H / SCALE);
  low.width = lw; low.height = lh;
}
const rgb = () => getComputedStyle(root).getPropertyValue("--fx-rgb").trim() || "10,150,180";

function frame(t) {
  raf = 0;
  try { draw(t); } catch (e) { trail = []; rings = []; drops = []; console.warn("fx stopped:", e.message); }
  if (trail.length || rings.length || drops.length) raf = requestAnimationFrame(frame);
}
function draw(t) {
  const dt = Math.min(48, t - lastT || 16); lastT = t;
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  ctx.clearRect(0, 0, W, H);

  // ---- gooey trail: soft blobs -> threshold -> smooth up-scale = a blob of liquid with a lighter rim
  trail.forEach((p) => { p.life -= dt / 700; p.r *= 1 - dt * 0.0011; });
  trail = trail.filter((p) => p.life > 0 && p.r > 1.5);
  if (trail.length) {
    lctx.clearRect(0, 0, lw, lh);
    for (const p of trail) {
      const x = p.x / SCALE, y = p.y / SCALE, r = (p.r / SCALE) * 1.9;
      const g = lctx.createRadialGradient(x, y, 0, x, y, r);
      g.addColorStop(0, "rgba(0,0,0,1)"); g.addColorStop(1, "rgba(0,0,0,0)");
      lctx.fillStyle = g; lctx.globalAlpha = Math.min(1, p.life * 1.6);
      lctx.beginPath(); lctx.arc(x, y, r, 0, 6.2832); lctx.fill();
    }
    lctx.globalAlpha = 1;
    const img = lctx.getImageData(0, 0, lw, lh), d = img.data;
    const [cr, cg, cb] = rgb().split(",").map(Number);
    for (let i = 3; i < d.length; i += 4) {
      const a = d[i];
      if (a > 120) { d[i - 3] = cr; d[i - 2] = cg; d[i - 1] = cb; d[i] = 70 + Math.min(40, (a - 120) / 3); }          // body
      else if (a > 74) { d[i - 3] = Math.min(255, cr + 70); d[i - 2] = Math.min(255, cg + 70); d[i - 1] = Math.min(255, cb + 50); d[i] = 120; } // bright rim
      else d[i] = 0;
    }
    lctx.putImageData(img, 0, 0);
    ctx.imageSmoothingEnabled = true; ctx.imageSmoothingQuality = "high";
    ctx.drawImage(low, 0, 0, lw, lh, 0, 0, W, H);
  }

  // ---- splash rings + droplets on click
  const c = rgb();
  rings.forEach((r) => { r.age += dt; r.r = r.max * (1 - Math.pow(1 - Math.max(0, Math.min(1, r.age / r.dur)), 3)); });   // age < 0 = waiting for its turn
  rings = rings.filter((r) => r.age < r.dur);
  for (const r of rings) {
    if (r.age < 0) continue;
    const k = 1 - r.age / r.dur;
    ctx.lineWidth = 2.2 * k + 0.6; ctx.strokeStyle = `rgba(${c},${0.55 * k})`;
    ctx.beginPath(); ctx.ellipse(r.x, r.y, r.r, r.r * 0.8, 0, 0, 6.2832); ctx.stroke();
  }
  drops.forEach((p) => { p.vy += dt * 0.0016; p.x += p.vx * dt; p.y += p.vy * dt; p.life -= dt / 520; });
  drops = drops.filter((p) => p.life > 0);
  for (const p of drops) { ctx.fillStyle = `rgba(${c},${0.55 * p.life})`; ctx.beginPath(); ctx.arc(p.x, p.y, p.r * p.life + 0.6, 0, 6.2832); ctx.fill(); }

}
const wake = () => { if (!raf) { lastT = performance.now(); raf = requestAnimationFrame(frame); } };

function addTrail(x, y, fast) {
  const dx = x - last.x, dy = y - last.y, dist = Math.hypot(dx, dy);
  if (dist < 5) return;
  const steps = Math.min(8, Math.ceil(dist / 9));
  for (let i = 1; i <= steps; i++) {            // fill the gap so quick moves stay one smooth stream
    const k = i / steps;
    trail.push({ x: last.x + dx * k, y: last.y + dy * k, r: 9 + Math.min(11, dist * 0.12) + (fast ? 3 : 0), life: 1 });
  }
  if (trail.length > 70) trail.splice(0, trail.length - 70);
  last = { x, y };
  wake();
}

function splash(x, y) {
  rings.push({ x, y, r: 0, max: 46, age: 0, dur: 620 }, { x, y, r: 0, max: 84, age: -90, dur: 820 });
  for (let i = 0; i < 7; i++) {
    const a = Math.random() * 6.2832, s = 0.12 + Math.random() * 0.22;
    drops.push({ x, y, vx: Math.cos(a) * s, vy: Math.sin(a) * s - 0.15, r: 2 + Math.random() * 3, life: 1 });
  }
  wake();
}

export function initFx() {
  canvas = document.getElementById("fx");
  if (!canvas) return;
  ctx = canvas.getContext("2d");
  low = document.createElement("canvas"); lctx = low.getContext("2d", { willReadFrequently: true });
  root.dataset.fx = mode;
  resize(); addEventListener("resize", resize);
  document.addEventListener("visibilitychange", () => { if (document.hidden) { trail = []; rings = []; drops = []; } });

  let moveRaf = 0, pending = null;
  document.addEventListener("pointermove", (e) => {
    if (e.pointerType === "touch") return;
    // the light that follows the pointer over any liquid element (cards, buttons, nav)
    const el = e.target.closest?.(".btn,.card,.nav-item");
    if (el) { const r = el.getBoundingClientRect(); el.style.setProperty("--mx", (e.clientX - r.left) + "px"); el.style.setProperty("--my", (e.clientY - r.top) + "px"); }
    if (mode !== "full") return;
    pending = e;
    if (!moveRaf) moveRaf = requestAnimationFrame(() => { moveRaf = 0; if (pending) addTrail(pending.clientX, pending.clientY, Math.abs(pending.movementX) + Math.abs(pending.movementY) > 30); });
  }, { passive: true });
  document.addEventListener("pointerleave", () => { last = { x: -99, y: -99 }; });
  document.addEventListener("pointerdown", (e) => {
    last = { x: e.clientX, y: e.clientY };
    if (mode === "full") splash(e.clientX, e.clientY);
    // squishy ripple inside the pressed button
    const b = e.target.closest?.(".btn,.nav-item,.seg button,.icon-btn");
    if (b && mode !== "off") {
      const r = b.getBoundingClientRect(), s = Math.max(r.width, r.height) * 2;
      const rp = document.createElement("span");
      rp.className = "ripple"; rp.style.cssText = `width:${s}px;height:${s}px;left:${e.clientX - r.left - s / 2}px;top:${e.clientY - r.top - s / 2}px`;
      if (getComputedStyle(b).position === "static") b.style.position = "relative";
      b.appendChild(rp); setTimeout(() => rp.remove(), 700);
    }
  }, true);
}
