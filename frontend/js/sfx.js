// Copyright (c) 2026 Muhammad Ahmar. See LICENSE.
// sfx.js - click / event sounds made with the Web Audio API (no sound files, works offline).
// Every kind of click has its own sound; pitch is nudged a little each time so it never feels robotic.
const KEY = "ugv_sfx";
const state = Object.assign({ on: false, vol: 0.55, hover: false }, safeParse(localStorage.getItem(KEY)));   // fresh install: sounds off
let ctx = null, master = null, lastHover = 0;

function safeParse(s) { try { return JSON.parse(s) || {}; } catch { return {}; } }
function save() { try { localStorage.setItem(KEY, JSON.stringify(state)); } catch { /* private mode */ } }

function ensure() {
  if (!ctx) {
    const AC = window.AudioContext || window.webkitAudioContext;
    if (!AC) return false;
    ctx = new AC();
    master = ctx.createGain();
    const comp = ctx.createDynamicsCompressor();     // keeps overlapping sounds from clipping
    master.connect(comp); comp.connect(ctx.destination);
    master.gain.value = state.vol;
  }
  if (ctx.state === "suspended") ctx.resume();
  return true;
}

const jitter = (v, amt = 0.04) => v * (1 + (Math.random() * 2 - 1) * amt);

// one shaped tone: pitch glides f0 -> f1, quick attack, exponential fade
function tone({ f0, f1 = f0, dur = 0.1, type = "sine", gain = 0.22, delay = 0, attack = 0.005, lp = 0 }) {
  const t0 = ctx.currentTime + delay;
  const o = ctx.createOscillator(), g = ctx.createGain();
  o.type = type;
  o.frequency.setValueAtTime(jitter(f0), t0);
  o.frequency.exponentialRampToValueAtTime(Math.max(30, jitter(f1)), t0 + dur);
  g.gain.setValueAtTime(0.0001, t0);
  g.gain.exponentialRampToValueAtTime(gain, t0 + attack);
  g.gain.exponentialRampToValueAtTime(0.0001, t0 + dur);
  let node = o;
  if (lp) { const f = ctx.createBiquadFilter(); f.type = "lowpass"; f.frequency.value = lp; o.connect(f); node = f; }
  node.connect(g); g.connect(master);
  o.start(t0); o.stop(t0 + dur + 0.03);
}
// filtered noise burst (whoosh / splash)
function noise({ dur = 0.15, gain = 0.12, f0 = 600, f1 = 2400, q = 1.2, delay = 0 }) {
  const t0 = ctx.currentTime + delay, n = Math.floor(ctx.sampleRate * dur);
  const buf = ctx.createBuffer(1, n, ctx.sampleRate), d = buf.getChannelData(0);
  for (let i = 0; i < n; i++) d[i] = Math.random() * 2 - 1;
  const src = ctx.createBufferSource(); src.buffer = buf;
  const f = ctx.createBiquadFilter(); f.type = "bandpass"; f.Q.value = q;
  f.frequency.setValueAtTime(f0, t0); f.frequency.exponentialRampToValueAtTime(f1, t0 + dur);
  const g = ctx.createGain();
  g.gain.setValueAtTime(0.0001, t0); g.gain.exponentialRampToValueAtTime(gain, t0 + 0.02); g.gain.exponentialRampToValueAtTime(0.0001, t0 + dur);
  src.connect(f); f.connect(g); g.connect(master); src.start(t0);
}

const SOUNDS = {
  tap()      { tone({ f0: 820, f1: 400, dur: 0.075, gain: 0.2 }); tone({ f0: 1700, f1: 1000, dur: 0.03, gain: 0.05 }); },           // water drop
  soft()     { tone({ f0: 520, f1: 330, dur: 0.06, gain: 0.13, type: "triangle", lp: 2200 }); },                                     // quiet tick
  primary()  { tone({ f0: 430, f1: 700, dur: 0.09, gain: 0.2 }); tone({ f0: 640, f1: 1050, dur: 0.11, gain: 0.2, delay: 0.075 }); }, // two-note bloop
  tab()      { tone({ f0: 620, f1: 1180, dur: 0.1, gain: 0.17, lp: 3500 }); noise({ dur: 0.07, gain: 0.025, f0: 1800, f1: 4000 }); }, // bubble
  nav()      { tone({ f0: 500, f1: 920, dur: 0.11, gain: 0.16, lp: 3000 }); tone({ f0: 1000, f1: 1500, dur: 0.05, gain: 0.05, delay: 0.04 }); },
  on()       { tone({ f0: 520, f1: 640, dur: 0.08, gain: 0.17 }); tone({ f0: 780, f1: 980, dur: 0.1, gain: 0.17, delay: 0.07 }); },
  off()      { tone({ f0: 760, f1: 600, dur: 0.08, gain: 0.15 }); tone({ f0: 520, f1: 380, dur: 0.1, gain: 0.15, delay: 0.07 }); },
  danger()   { tone({ f0: 210, f1: 90, dur: 0.18, gain: 0.3, type: "triangle" }); noise({ dur: 0.08, gain: 0.05, f0: 300, f1: 140 }); },
  success()  { [523.25, 659.25, 783.99].forEach((f, i) => tone({ f0: f, f1: f * 1.01, dur: 0.2, gain: 0.15, delay: i * 0.075, lp: 4200 })); },
  error()    { tone({ f0: 240, f1: 200, dur: 0.12, gain: 0.2, type: "triangle" }); tone({ f0: 210, f1: 170, dur: 0.16, gain: 0.2, type: "triangle", delay: 0.13 }); },
  alert()    { [659.25, 783.99, 659.25, 880].forEach((f, i) => tone({ f0: f, f1: f, dur: 0.22, gain: 0.2, delay: i * 0.16, lp: 3800 })); },
  open()     { noise({ dur: 0.2, gain: 0.07, f0: 400, f1: 2600 }); tone({ f0: 360, f1: 640, dur: 0.12, gain: 0.07, lp: 2500 }); },
  close()    { noise({ dur: 0.16, gain: 0.06, f0: 2400, f1: 420 }); },
  login()    { [392, 523.25, 659.25, 880].forEach((f, i) => tone({ f0: f, dur: 0.28, gain: 0.14, delay: i * 0.09, lp: 4000 })); noise({ dur: 0.3, gain: 0.03, f0: 500, f1: 3000 }); },
  splash()   { noise({ dur: 0.22, gain: 0.09, f0: 900, f1: 3200, q: 0.8 }); tone({ f0: 900, f1: 300, dur: 0.14, gain: 0.12 }); },
  hover()    { tone({ f0: 1250, f1: 1350, dur: 0.035, gain: 0.04, lp: 3000 }); },
};

export function play(name) {
  if (!state.on || !SOUNDS[name]) return;
  if (name === "hover") { const n = performance.now(); if (!state.hover || n - lastHover < 90) return; lastHover = n; }
  try { if (ensure()) SOUNDS[name](); } catch { /* audio blocked: stay silent, never break the app */ }
}

// choose the sound that suits the element that was clicked
export function soundFor(el) {
  const t = el.closest("[data-sfx],button,a,.switch,.check,input,select,.row-click,.io-item,.attn-item,.alert-card,summary,label");
  if (!t) return null;
  if (t.dataset.sfx) return t.dataset.sfx === "none" ? null : t.dataset.sfx;
  if (t.matches("[disabled],.loading")) return "error";
  if (t.matches(".btn-danger")) return "danger";
  if (t.matches(".btn-primary")) return "primary";
  if (t.matches(".nav-item")) return "nav";
  if (t.matches(".seg button")) return "tab";
  if (t.matches(".switch,.switch *,.check,input[type=checkbox],input[type=radio]")) return t.querySelector?.("input")?.checked ? "off" : "on";
  if (t.matches("input[type=text],input[type=password],input[type=search],input[type=number],input[type=date],input[type=month],input[type=time],textarea,select")) return "soft";
  if (t.matches(".btn-ghost,.btn-soft,.icon-btn")) return "soft";
  return "tap";
}

export const sfx = {
  get on() { return state.on; }, get vol() { return state.vol; }, get hover() { return state.hover; },
  setOn(v) { state.on = !!v; save(); if (v) play("on"); },
  setVol(v) { state.vol = Math.min(1, Math.max(0, +v)); if (master) master.gain.value = state.vol; save(); },
  setHover(v) { state.hover = !!v; save(); },
  play,
};

// global listeners: pointerdown gives instant feedback; keyboard activation (Enter / Space) also gets its sound
export function initSfx() {
  document.addEventListener("pointerdown", (e) => {
    if (e.button !== 0 && e.pointerType === "mouse") return;
    const n = soundFor(e.target);
    if (n) { play(n); e.target.__sfxAt = performance.now(); }
  }, true);
  document.addEventListener("click", (e) => {
    if (e.detail !== 0) return;                      // real mouse/touch click already played on pointerdown
    const n = soundFor(e.target);
    if (n) play(n);
  }, true);
  document.addEventListener("pointerover", (e) => {
    if (!state.hover) return;
    const t = e.target.closest(".btn,.nav-item,.io-item,.seg button");
    if (t && !t.contains(e.relatedTarget)) play("hover");
  }, true);
}
