// Copyright (c) 2026 Muhammad Ahmar. See LICENSE.
// fx.js - click effects only: splash rings on click (Full) and a squishy ripple
// inside buttons. The liquid cursor trail that followed the mouse was removed
// and its code deleted in v3.7.3 - it must not come back. Background blobs are
// pure CSS. Everything sleeps when nothing is clicked (no idle CPU).
const KEY = "ugv_fx";
const reduce = matchMedia("(prefers-reduced-motion: reduce)").matches;
let mode = localStorage.getItem(KEY) || (reduce ? "off" : "lite");
const root = document.documentElement;
let canvas, ctx, W = 0, H = 0, dpr = 1;
let rings = [], drops = [], raf = 0, lastT = 0;

export function getMode() { return mode; }
export function setMode(m) {
  mode = m; root.dataset.fx = m;
  try { localStorage.setItem(KEY, m); } catch { /* ignore */ }
  if (m !== "full") { rings = []; drops = []; if (ctx) ctx.clearRect(0, 0, W, H); }
}
export function cycleMode() { const order = ["full", "lite", "off"]; const n = order[(order.indexOf(mode) + 1) % 3]; setMode(n); return n; }

function resize() {
  dpr = Math.min(window.devicePixelRatio || 1, 1.5);
  W = innerWidth; H = innerHeight;
  canvas.width = Math.round(W * dpr); canvas.height = Math.round(H * dpr);
}
const rgb = () => getComputedStyle(root).getPropertyValue("--fx-rgb").trim() || "10,150,180";

function frame(t) {
  raf = 0;
  try { draw(t); } catch (e) { rings = []; drops = []; console.warn("fx stopped:", e.message); }
  if (rings.length || drops.length) raf = requestAnimationFrame(frame);
}
function draw(t) {
  const dt = Math.min(48, t - lastT || 16); lastT = t;
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  ctx.clearRect(0, 0, W, H);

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
  root.dataset.fx = mode;
  resize(); addEventListener("resize", resize);
  document.addEventListener("visibilitychange", () => { if (document.hidden) { rings = []; drops = []; } });

  document.addEventListener("pointerdown", (e) => {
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
