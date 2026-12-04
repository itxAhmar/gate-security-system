// Copyright (c) 2026 Muhammad Ahmar. See LICENSE.
// auth.js - sign-in, forgot password, invitation activation, password reset, forced password change.
// Layout follows the NPRS UI/UX deck (slides 11-15): dark page, brand header, white card, green primary button.
import { h, clear, toast, icon } from "./ui.js";
import { get, post } from "./api.js";
import { LOGO, logoTile, googleG } from "./brand.js";

const MESSAGES = {
  google_off: "Google sign-in is not set up on this server. Use your e-mail and password.",
  google_cancelled: "Google sign-in was cancelled.",
  google_state: "The Google sign-in expired or was not started here. Please try again.",
  google_failed: "Google sign-in could not be completed. Please try again or use your password.",
  google_unverified: "Google has not verified this e-mail address.",
  google_not_invited: "This Google account has not been invited. Ask an administrator to invite your e-mail address.",
  google_activate_first: "Your invitation is not activated yet. Open the invitation e-mail and create your password first.",
  google_disabled: "This account is disabled. Please contact an administrator.",
  google_mismatch: "This Google account does not match the one linked to this user. Contact an administrator.",
};
export const googleMessage = (code) => MESSAGES[code] || "";

const RULES = (getPw, extra) => [["At least 8 characters", (p) => p.length >= 8], ["A letter and a digit", (p) => /[A-Za-z]/.test(p) && /\d/.test(p)], ...(extra || [])];

function page(app, card, { back = true } = {}) {
  clear(app);
  const brand = h("div", { class: "auth-brand" }, logoTile(64), h("div", {}, h("b", {}, "NPRS"), h("small", {}, "Vehicle Access Logging · University of Layyah")));
  const kids = [brand, card];
  if (back) kids.push(h("a", { class: "auth-back", href: "#/" }, "← Back to the NPRS home page"));
  const el = h("div", { class: "pre" }, h("div", { class: "auth-page" }, ...kids));
  app.append(el);
  return el;
}
const notice = () => h("div", { class: "auth-notice" }, h("b", {}, "NOTICE"), "This gate is monitored by cameras. Vehicle images and plate numbers are recorded for access control and premises security.");
const fld = (label, input, hint) => h("div", { class: "fld" }, h("label", {}, label), input, hint ? h("p", { class: "hint", style: { margin: "6px 0 0" } }, hint) : null);
function pwInput(name, autocomplete, eye = false) {
  const i = h("input", { class: "in", type: "password", name, autocomplete, required: true, maxlength: "128" });
  const b = h("button", { type: "button", class: eye ? "lg-eye" : null, "aria-label": "Show password" }, eye ? icon("eye") : "Show");
  b.addEventListener("click", () => {
    const s = i.type === "password"; i.type = s ? "text" : "password";
    if (eye) clear(b).append(icon(s ? "eye-off" : "eye")); else b.textContent = s ? "Hide" : "Show";
    b.setAttribute("aria-label", s ? "Hide password" : "Show password");
  });
  return { input: i, el: h("div", { class: "pw" }, i, b) };
}
function busy(btn, on, text) { btn.disabled = on; if (on) { btn.dataset.t = btn.innerHTML; btn.innerHTML = text || "Please wait…"; } else if (btn.dataset.t) btn.innerHTML = btn.dataset.t; }
function rulesList(pwEl, rules) {
  const lis = rules.map(([t]) => h("li", {}, t));
  const upd = () => rules.forEach(([, f], i) => lis[i].classList.toggle("ok", !!f(pwEl.value)));
  pwEl.addEventListener("input", upd);
  return { el: h("ul", { class: "rules", "aria-live": "polite" }, lis), upd };
}

// ---------------- sign in (liquid-glass login page) ----------------
export async function showLogin(app, { onSignedIn, message = "", kind = "error" }) {
  const user = h("input", { class: "in", name: "username", autocomplete: "username", required: true, autocapitalize: "none", spellcheck: "false", maxlength: "120", placeholder: "Email or Username", "aria-label": "Email or Username" });
  const pw = pwInput("password", "current-password", true);
  pw.input.setAttribute("placeholder", "Password"); pw.input.setAttribute("aria-label", "Password");
  const remember = h("input", { type: "checkbox", name: "remember", id: "lg-remember" });
  const err = h("div", { class: kind === "ok" ? "lg-err ok" : "lg-err", role: "alert" }, message);
  const btn = h("button", { class: "lg-login-btn", type: "submit" }, icon("in"), h("span", {}, "Login"));
  const googleSlot = h("div", {});
  const form = h("form", { novalidate: true },
    h("div", { class: "lg-field" }, icon("user"), user),
    h("div", { class: "lg-field" }, icon("lock"), pw.el),
    err,
    h("div", { class: "lg-row" }, h("label", { for: "lg-remember" }, remember, "Remember Me"), h("a", { href: "#/forgot" }, "Forgot Password?")),
    btn, googleSlot);
  form.addEventListener("submit", async (e) => {
    e.preventDefault(); err.textContent = ""; err.className = "lg-err";
    if (!user.value.trim() || !pw.input.value) { err.textContent = "Enter your email or username and password."; return; }
    busy(btn, true, "Signing in…");
    try { const me = await post("/api/auth/login", { username: user.value.trim(), password: pw.input.value, remember_me: remember.checked }); await onSignedIn(me); }
    catch (ex) { err.textContent = ex.message; pw.input.classList.add("bad"); setTimeout(() => pw.input.classList.remove("bad"), 450); pw.input.select(); }
    finally { busy(btn, false); }
  });
  const building = h("div", { class: "lg-building", id: "lg-building" },
    h("img", { src: "/assets/brand/building-side.webp", alt: "University of Layyah Faculty of Computer and Engineering", decoding: "async" }),
    h("div", { class: "lg-ring" }));
  const root = h("div", { class: "pre lg-login" },
    h("img", { class: "lg-mark", src: LOGO.l512, alt: "" }),
    h("div", { class: "lg-stage" },
      h("div", { class: "lg-hero" },
        h("div", { class: "lg-brand" }, logoTile(150),
          h("div", { class: "lg-brand-txt" }, h("b", {}, "UNIVERSITY"), h("b", {}, "OF LAYYAH"), h("small", {}, "EST. 2022")),
          h("span", { class: "lg-sep" }),
          h("div", { class: "lg-tag" }, "Secure", h("i"), "Smart", h("i"), "Seamless")),
        building,
        h("div", { class: "lg-chips" },
          h("div", { class: "lg-chip" }, icon("shield"), "Secure Access"),
          h("div", { class: "lg-chip" }, icon("zap"), "Smart Campus"),
          h("div", { class: "lg-chip" }, icon("gate"), "Digital University"))),
      h("div", { class: "lg-card-col" },
        h("div", { class: "lg-card" }, logoTile(132),
          h("div", { class: "lg-card-name" }, "UNIVERSITY OF LAYYAH"),
          h("div", { class: "lg-card-year" }, "— 2022 —"),
          h("h1", {}, "Gate Security System"),
          h("p", { class: "lg-sub" }, "Login to Continue"),
          form,
          h("div", { class: "lg-note" }, icon("info"), h("div", {}, h("b", {}, "Invitation Only Access"), h("span", {}, "Please use your university invited email."))),
          h("p", { class: "lg-foot" }, "© 2025 University of Layyah. All rights reserved. Built by Muhammad Ahmar.")),
        h("div", { class: "lg-under" },
          h("a", { href: "#/" }, "← Back to the NPRS home page"),
          h("div", {}, "This gate is monitored by cameras. Vehicle images and plate numbers are recorded for access control and premises security.")))));
  clear(app); app.append(root);
  setTimeout(() => user.focus(), 80);
  // mouse tilt + click pulse on the building (no auto-rotation; honours reduced motion)
  if (!matchMedia("(prefers-reduced-motion: reduce)").matches) {
    building.addEventListener("pointermove", (e) => {
      const r = building.getBoundingClientRect(), x = (e.clientX - r.left) / r.width - .5, y = (e.clientY - r.top) / r.height - .5;
      building.style.setProperty("--ry", `${x * 7}deg`); building.style.setProperty("--rx", `${-y * 4}deg`);
    });
    building.addEventListener("pointerleave", () => { building.style.setProperty("--rx", "0deg"); building.style.setProperty("--ry", "0deg"); });
    building.addEventListener("pointerdown", () => { building.classList.remove("pressed"); void building.offsetWidth; building.classList.add("pressed"); });
    building.addEventListener("animationend", () => building.classList.remove("pressed"));
  }
  try {                                                             // Google button is always shown (the design has it);
    const p = await get("/api/auth/providers");                     // it links to Google only when the server has it configured
    clear(googleSlot);
    googleSlot.append(h("div", { class: "lg-or" }, "or"));
    if (p.google) googleSlot.append(h("a", { class: "lg-google", href: "/api/auth/google/start" }, googleG(), "Continue with Google"));
    else {
      const gBtn = h("button", { class: "lg-google", type: "button" }, googleG(), "Continue with Google");
      gBtn.addEventListener("click", () => { err.textContent = "Google sign-in is not set up on this server yet. An administrator can set it up — see docs/GOOGLE_OAUTH.md."; err.className = "lg-err"; });
      googleSlot.append(gBtn);
    }
  } catch { /* server not ready: password sign-in still shown */ }
}

// ---------------- forgot password ----------------
export function showForgot(app) {
  const email = h("input", { class: "in", type: "email", name: "email", autocomplete: "email", required: true, maxlength: "120" });
  const err = h("div", { class: "err", role: "alert" }), okm = h("div", { class: "ok", role: "status" });
  const btn = h("button", { class: "btn-ul green block", type: "submit" }, "Send reset link");
  const form = h("form", { novalidate: true }, fld("E-mail address *", email), err, okm, btn, h("div", { class: "links" }, h("a", { href: "#/login" }, "← Back to sign in")));
  form.addEventListener("submit", async (e) => {
    e.preventDefault(); err.textContent = ""; okm.textContent = "";
    if (!email.value.includes("@")) { err.textContent = "Enter the e-mail address of your account."; return; }
    busy(btn, true, "Sending…");
    try { const r = await post("/api/auth/forgot", { email: email.value.trim() }); okm.textContent = r.message; }
    catch (ex) { err.textContent = ex.message; } finally { busy(btn, false); }
  });
  page(app, h("div", { class: "auth-card" }, h("h1", {}, "Forgot password"), h("p", { class: "sub" }, "Enter your account e-mail. If it belongs to an active account we will send a link to choose a new password. You can also ask an Administrator to reset it."), form), { back: false });
  setTimeout(() => email.focus(), 80);
}

// ---------------- invitation activation / reset (token links) ----------------
async function tokenScreen(app, { token, verifyPath, title, lead, button, submitPath, needEmail, onSignedIn }) {
  page(app, h("div", { class: "auth-card" }, h("h1", {}, title), h("p", { class: "sub" }, "Checking your link…")), { back: false });
  let info;
  try { info = await post(verifyPath, { token }); }
  catch (ex) {
    page(app, h("div", { class: "auth-card" }, h("h1", {}, "Link not valid"), h("p", { class: "sub" }, ex.message), h("a", { class: "btn-ul green block", href: "#/login" }, "Go to sign in")), { back: false });
    return;
  }
  const email = h("input", { class: "in", type: "email", name: "email", autocomplete: "off", required: true, placeholder: "Type the invited e-mail address", maxlength: "120" });
  const p1 = pwInput("new-password", "new-password"), p2 = pwInput("new-password2", "new-password");
  const rules = RULES(null, [["Both passwords match", (p) => p && p === p2.input.value]]);
  const rl = rulesList(p1.input, rules); p2.input.addEventListener("input", rl.upd);
  const err = h("div", { class: "err", role: "alert" });
  const btn = h("button", { class: "btn-ul green block", type: "submit" }, button);
  const meta = needEmail
    ? h("div", { class: "auth-meta" }, h("div", {}, h("span", {}, "Name  "), h("b", {}, info.name)), h("div", {}, h("span", {}, "E-mail  "), h("b", {}, info.email)), h("div", {}, h("span", {}, "Role  "), h("b", {}, info.role === "Admin" ? "Administrator" : "Security Guard")))
    : h("div", { class: "auth-meta" }, h("div", {}, h("span", {}, "Account  "), h("b", {}, info.email)));
  const form = h("form", { novalidate: true }, meta, needEmail ? fld("Confirm your e-mail address *", email, "This must be the address the invitation was sent to.") : null,
    fld("New password *", p1.el), fld("Repeat the password *", p2.el), rl.el, err, btn);
  form.addEventListener("submit", async (e) => {
    e.preventDefault(); err.textContent = "";
    if (p1.input.value !== p2.input.value) { err.textContent = "The two passwords are not the same."; return; }
    busy(btn, true, "Saving…");
    try { const me = await post(submitPath, needEmail ? { token, password: p1.input.value, confirm_email: email.value.trim() } : { token, password: p1.input.value }); toast("Password saved", "ok"); await onSignedIn(me); }
    catch (ex) { err.textContent = ex.message; } finally { busy(btn, false); }
  });
  page(app, h("div", { class: "auth-card" }, h("h1", {}, title), h("p", { class: "sub" }, lead), form), { back: false });
}
export const showActivate = (app, token, onSignedIn) => tokenScreen(app, { token, onSignedIn, verifyPath: "/api/auth/invite/verify", submitPath: "/api/auth/invite/activate", needEmail: true,
  title: "Activate your account", lead: "Welcome to NPRS. Confirm your e-mail and choose a password. Your role was set by the administrator.", button: "Activate account" });
export const showReset = (app, token, onSignedIn) => tokenScreen(app, { token, onSignedIn, verifyPath: "/api/auth/reset/verify", submitPath: "/api/auth/reset", needEmail: false,
  title: "Choose a new password", lead: "Pick a new password for your account.", button: "Save new password" });

// ---------------- forced change after an administrator reset ----------------
export function showForcedPassword(app, me, { onDone, onSignOut }) {
  const cur = pwInput("current", "current-password"), n1 = pwInput("n1", "new-password"), n2 = pwInput("n2", "new-password");
  const rules = RULES(null, [["Different from the current password", (p) => p && p !== cur.input.value], ["Both new passwords match", (p) => p && p === n2.input.value]]);
  const rl = rulesList(n1.input, rules); [cur.input, n2.input].forEach((i) => i.addEventListener("input", rl.upd));
  const err = h("div", { class: "err", role: "alert" }), btn = h("button", { class: "btn-ul green block", type: "submit" }, "Save new password");
  const out = h("button", { class: "linkbtn", type: "button" }, "Sign out"); out.addEventListener("click", onSignOut);
  const form = h("form", { novalidate: true }, fld("Current password *", cur.el), fld("New password *", n1.el), fld("Repeat the new password *", n2.el), rl.el, err, btn, h("div", { class: "links" }, out));
  form.addEventListener("submit", async (e) => {
    e.preventDefault(); err.textContent = "";
    if (n1.input.value !== n2.input.value) { err.textContent = "The two new passwords are not the same."; return; }
    busy(btn, true, "Saving…");
    try { await post("/api/auth/change-password", { current_password: cur.input.value, new_password: n1.input.value }); toast("Password changed", "ok"); await onDone(await get("/api/auth/me")); }
    catch (ex) { err.textContent = ex.message; } finally { busy(btn, false); }
  });
  page(app, h("div", { class: "auth-card" }, h("h1", {}, "Choose a new password"), h("p", { class: "sub" }, `Hello ${me.username}. Your password was reset by an Administrator, so it must be changed before anything else opens.`), form), { back: false });
  setTimeout(() => cur.input.focus(), 80);
}
