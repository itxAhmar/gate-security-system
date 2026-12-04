// Copyright (c) 2026 Muhammad Ahmar. See LICENSE.
// home.js - the administrator's first screen: system status, today at a glance, and a short "ready for live use" checklist.
import { get } from "../api.js";
import { h, icon, clear, animateNumber, fmtTime, fmtTimeShort, fmtDate } from "../ui.js";

export default async function mount(ctx) {
  ctx.setHeader("Overview", "How the system is doing");
  const hour = Number(fmtTimeShort(Date.now()).slice(0, 2)); const hello = hour < 12 ? "Good morning" : hour < 18 ? "Good afternoon" : "Good evening";
  const kpi = (cls, ic, label) => { const v = h("div", { class: "v" }, "0"); return { v, el: h("div", { class: "kpi " + cls }, h("div", { class: "k" }, icon(ic, "sm"), label), v) }; };
  const k = { inside: kpi("info", "car", "Inside now"), en: kpi("ok", "in", "Entries today"), ex: kpi("info", "out", "Exits today"), un: kpi("", "alert", "Unknown today"), uc: kpi("", "eye-off", "Unreadable today"), al: kpi("", "bell", "Open alerts") };
  const status = h("div", { class: "row wrap" }), checklist = h("div", { class: "col" }), recent = h("div", { class: "col gap-s" });
  const quick = [["records", "car", "Owners & vehicles", "Add or edit approved vehicles"], ["reports", "file", "Reports", "Daily and monthly activity"], ["users", "users", "Users", "Guards and administrators"], ["audit", "shield", "Audit history", "Who changed what"], ["settings", "sliders", "Settings", "Camera, rules, backup"]];
  ctx.root.append(h("div", { class: "stack stagger" },
    h("div", { class: "card" }, h("div", { class: "row wrap" }, h("div", { class: "grow" }, h("h1", {}, `${hello}, ${ctx.me.username}`), h("p", { class: "muted" }, "Here is the gate at a glance.")), status)),
    h("div", { class: "kpis", style: { gridTemplateColumns: "repeat(auto-fit,minmax(150px,1fr))" } }, Object.values(k).map((x) => x.el)),
    h("div", { class: "set-grid" },
      h("div", { class: "card" }, h("div", { class: "card-h" }, h("h2", {}, "Ready for live use?")), checklist),
      h("div", { class: "card" }, h("div", { class: "card-h" }, h("h2", {}, "Go to")), h("div", { class: "col gap-s" }, quick.map(([r, ic, t, s]) => { const a = h("a", { class: "io-item entry", href: "#/" + r, style: { cursor: "pointer" } }, icon(ic), h("div", { class: "who" }, h("b", {}, t), h("small", {}, s)), icon("chev-r", "sm")); return a; }))),
      h("div", { class: "card", style: { gridColumn: "1/-1" } }, h("div", { class: "card-h" }, h("h2", {}, "Latest changes"), h("a", { href: "#/audit", class: "small" }, "See all")), recent))));

  const item = (ok, title, text, href) => h("a", { class: "setting-row", href: href || "#/settings", style: { color: "inherit" } }, h("div", {}, h("b", {}, title), h("div", { class: "small muted" }, text)), h("span", { class: "chip " + (ok ? "ok" : "warn") }, icon(ok ? "check" : "alert"), ok ? "Done" : "To do"));
  async function render() {
    const d = ctx.S.dash; if (!d) return;
    animateNumber(k.inside.v, d.inside_count); animateNumber(k.en.v, d.entries_today); animateNumber(k.ex.v, d.exits_today); animateNumber(k.un.v, d.unknown_today); animateNumber(k.uc.v, d.unclear_today); animateNumber(k.al.v, d.open_alerts_count);
    k.un.el.className = "kpi " + (d.unknown_today ? "bad" : "ok"); k.uc.el.className = "kpi " + (d.unclear_today ? "warn" : "ok"); k.al.el.className = "kpi " + (d.open_alerts_count ? "bad" : "ok");
    const cam = { live: ["ok pulse", "Camera live"], fallback: ["warn", "Test video"], connecting: ["warn", "Connecting"], reconnecting: ["warn", "Camera not answering"], error: ["bad", "Camera error"], idle: ["", "No camera set"] }[d.camera_status] || ["", d.camera_status];
    clear(status).append(h("span", { class: "chip " + cam[0] }, h("span", { class: "dot" }), cam[1]), h("span", { class: "chip " + (d.detector_ready ? "ok" : "warn") }, d.detector_ready ? "AI ready" : "AI starting"), h("span", { class: "chip " + (d.system_error ? "bad" : "ok") }, d.system_error ? "Database problem" : "Database OK"), h("span", { class: "chip" }, icon("clock", "sm"), d.timezone));
  }
  ctx.on(ctx.bus, "dash", render);
  await ctx.refreshDash(); await render();
  try {
    const [s, demo, users, audit] = await Promise.all([get("/api/settings"), get("/api/demo"), get("/api/users"), get("/api/audit?limit=6")]);
    const hasDemo = demo.vehicles > 0 || demo.events > 0, real = demo.vehicles === 0;
    clear(checklist).append(
      item(!!s.camera_url || s.fallback_video_set, "Camera connected", s.camera_url ? "A camera link is set." : s.fallback_video_set ? "Only the test video is set (temporary)." : "No camera or test video yet."),
      item(!hasDemo, "Demo and test data removed", hasDemo ? `${demo.vehicles} demo vehicles and ${demo.events} demo/test events are still here.` : "No demo data present."),
      item(users.filter((u) => u.role === "Guard" && u.enabled).length > 0, "Guard accounts created", "Each guard needs their own account.", "#/users"),
      item(s.retain_events_days !== "0" || s.retain_images_days !== "0", "Retention period decided", s.retain_events_days === "0" ? "Records are kept until someone deletes them. Ask the university which period to use." : `Records kept ${s.retain_events_days} days.`),
      item(!!s.smtp_host && !!s.report_recipients, "Daily e-mail report (optional)", "Reports are always saved; e-mail is a bonus."));
    clear(recent).append(...(audit.length ? audit.map((a) => h("div", { class: "row small" }, h("span", { class: "faint mono" }, `${fmtDate(a.ts)} ${fmtTime(a.ts)}`), h("b", {}, a.username || "system"), h("span", { class: "muted grow" }, a.action))) : [h("p", { class: "muted small" }, "Nothing yet.")]));
  } catch (e) { clear(checklist).append(h("p", { class: "err-text" }, e.message)); }
}
