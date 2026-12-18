// Copyright (c) 2026 Muhammad Ahmar. See LICENSE.
// settings.js - camera, test video (temporary), gate line, permissions, retention, e-mail, backup and demo data (administrator only).
import { get, post, put, del, upload } from "../api.js";
import { h, icon, clear, toast, field, selectBox, toggle, setBusy, confirmBox, setTimezone, downloadUrl, withBusy, relTime } from "../ui.js";

const ZONES = ["Asia/Karachi", "UTC", "Asia/Dubai", "Asia/Riyadh", "Asia/Kolkata", "Europe/London", "America/New_York"];

export default async function mount(ctx) {
  ctx.setHeader("Settings", "Camera, rules, retention, e-mail and backup");
  let s = await get("/api/settings"), demo = await get("/api/demo");
  const root = h("div", { class: "set-grid stagger" }); ctx.root.append(root);

  async function save(values, btn, okMsg = "Saved") {
    await withBusy(btn, async () => {
      try {
        await put("/api/settings", values); toast(okMsg, "ok");
        s = await get("/api/settings");
        const me = await get("/api/auth/me"); Object.assign(ctx.S.me, me); setTimezone(me.timezone);
      } catch (e) { toast(e.message, "bad"); }
    });
  }
  const card = (title, subtitle, ...kids) => h("div", { class: "card" }, h("div", { class: "card-h" }, h("div", { class: "grow" }, h("h2", {}, title), subtitle ? h("p", { class: "muted small" }, subtitle) : null)), h("div", { class: "col gap-l" }, kids));
  const saveBtn = (label = "Save") => h("button", { class: "btn btn-primary" }, icon("check", "sm"), label);

  // ---------- camera + test video ----------
  const url = h("input", { class: "input", value: s.camera_url || "", placeholder: "rtsp://user:password@192.168.1.20:554/stream1", spellcheck: "false", autocomplete: "off" });
  const camSave = saveBtn("Save camera");
  camSave.addEventListener("click", () => save({ camera_url: url.value.trim() }, camSave, url.value.trim() ? "Camera saved. Connecting…" : "Camera removed"));
  const vname = h("span", { class: "chip" }, "");
  const vfile = h("input", { type: "file", accept: "video/*,.mp4,.avi,.mov,.mkv,.webm,.m4v", class: "sr-only", id: "vid-in" });
  const vpick = h("label", { class: "btn", for: "vid-in" }, icon("upload", "sm"), "Upload a video");
  const vpath = h("input", { class: "input", placeholder: "/path/to/video.mp4 on the server", spellcheck: "false" });
  const vuse = h("button", { class: "btn" }, "Use this file"), vrm = h("button", { class: "btn btn-ghost" }, "Remove test video");
  const drawVideo = () => { vname.className = "chip " + (s.fallback_video_set ? "warn" : ""); vname.textContent = s.fallback_video_set ? "Test video: " + s.fallback_video_name : "No test video set"; vrm.disabled = !s.fallback_video_set; };
  vfile.addEventListener("change", async () => {
    const f = vfile.files[0]; if (!f) return; setBusy(vpick, true);
    try { await upload("/api/settings/fallback-video", f); toast("Test video ready", "ok"); s = await get("/api/settings"); drawVideo(); } catch (e) { toast(e.message, "bad"); } finally { setBusy(vpick, false); vfile.value = ""; }
  });
  vuse.addEventListener("click", async () => { await withBusy(vuse, async () => { try { await post("/api/settings/fallback-video-path", { path: vpath.value.trim() }); toast("Test video set", "ok"); s = await get("/api/settings"); drawVideo(); vpath.value = ""; } catch (e) { toast(e.message, "bad"); } }); });
  vrm.addEventListener("click", async () => { try { await del("/api/settings/fallback-video"); s = await get("/api/settings"); drawVideo(); toast("Test video removed", "ok"); } catch (e) { toast(e.message, "bad"); } });
  drawVideo();
  root.append(card("Camera", "The live gate camera. The AI reads this stream.",
    field("Camera link (RTSP or HTTP)", url, "Leave empty to use the test video below. The exact link is in the camera's manual or app."), camSave,
    h("div", { class: "banner warn" }, icon("film"), h("span", {}, h("b", {}, "Test video — temporary. "), "Kept for this version so you can try the system without a camera. It will be removed in the next version. Events from it are marked “test video”.")),
    h("div", { class: "row wrap" }, vname, vrm), h("div", { class: "row wrap" }, vpick, vfile, h("span", { class: "hint" }, `Up to ${s.max_upload_mb} MB (.mp4, .avi, .mov, .mkv, .webm)`)),
    field("…or a video file already on the server", h("div", { class: "row" }, vpath, vuse), "Handy on Kaggle or Colab, where large uploads are limited.")));

  // ---------- gate line ----------
  const line = h("input", { type: "range", min: "0.1", max: "0.95", step: "0.01", value: s.line_position, "aria-label": "Gate line position" });
  const lineVal = h("b", { class: "mono" }, Number(s.line_position).toFixed(2));
  const prev = h("div", { class: "line-preview" }, h("i", { style: { top: Number(s.line_position) * 100 + "%" } }), h("span", { style: { top: "6px" } }, "Gate line"));
  line.addEventListener("input", () => { lineVal.textContent = Number(line.value).toFixed(2); prev.firstChild.style.top = Number(line.value) * 100 + "%"; });
  const dir = selectBox([["down", "Moving down the picture = entry"], ["up", "Moving up the picture = entry"]], s.entry_direction);
  const dedupe = h("input", { class: "input", type: "number", min: "5", max: "600", value: s.dedupe_seconds });
  const lineSave = saveBtn("Save recognition rules");
  lineSave.addEventListener("click", () => save({ line_position: Number(line.value), entry_direction: dir.value, dedupe_seconds: Number(dedupe.value) }, lineSave, "Rules saved"));
  root.append(card("Gate line & recognition", "A vehicle is recorded when it crosses this virtual line.",
    field("Line position", h("div", { class: "col gap-s" }, line, h("div", { class: "row" }, h("span", { class: "hint grow" }, "Fraction of the picture height, from the top"), lineVal)), ""), prev,
    field("Which direction is an entry?", dir), field("Ignore the same plate again for (seconds)", dedupe, "Stops one vehicle being recorded twice."), lineSave));

  // ---------- permissions, session, time ----------
  const gc = toggle("Guards may correct plate text and vehicle type", s.guards_can_correct === "1", null, "If off, only administrators can correct events. Every correction is saved in the audit history.");
  const sa = toggle("Play an alert sound for new alerts", s.sound_alerts === "1", null, "Plays in browsers that are open on the guard screen.");
  const idle = h("input", { class: "input", type: "number", min: "1", max: "240", value: s.idle_minutes });
  const tz = h("input", { class: "input", list: "zones", value: s.timezone, spellcheck: "false" }); const zl = h("datalist", { id: "zones" }, ZONES.map((z) => h("option", { value: z })));
  const permSave = saveBtn("Save");
  permSave.addEventListener("click", () => save({ guards_can_correct: gc.input.checked, sound_alerts: sa.input.checked, idle_minutes: Number(idle.value), timezone: tz.value.trim() }, permSave));
  root.append(card("Permissions, sign-out & time", "", gc.el, sa.el, field("Sign out an unattended screen after (minutes)", idle), field("Time zone", h("div", {}, tz, zl), "Decides where a “day” starts in reports. Default: Asia/Karachi."), permSave));

  // ---------- retention ----------
  const rEv = h("input", { class: "input", type: "number", min: "0", max: "3650", value: s.retain_events_days }), rImg = h("input", { class: "input", type: "number", min: "0", max: "3650", value: s.retain_images_days });
  const rSave = saveBtn("Save retention");
  rSave.addEventListener("click", async () => {
    const ev = Number(rEv.value), im = Number(rImg.value);
    if ((ev > 0 || im > 0) && !(await confirmBox({ title: "Delete old data automatically?", message: `Records older than ${ev || "∞"} days and pictures older than ${im || "∞"} days will be deleted for good, starting within a minute. Make a backup first if you are unsure.`, confirmText: "Save and delete", danger: true }))) return;
    save({ retain_events_days: ev, retain_images_days: im }, rSave, "Retention saved");
  });
  root.append(card("Retention", "How long records and pictures are kept. The university decides the period.",
    field("Keep event records for (days)", rEv, "0 = keep until an administrator deletes them."), field("Keep pictures for (days)", rImg, "0 = keep. Pictures can be deleted earlier than records to save disk space."), rSave));

  // ---------- e-mail ----------
  const f = { host: h("input", { class: "input", value: s.smtp_host, placeholder: "smtp.gmail.com", autocomplete: "off" }), port: h("input", { class: "input", type: "number", value: s.smtp_port }), user: h("input", { class: "input", value: s.smtp_user, autocomplete: "off" }),
    pass: h("input", { class: "input", type: "password", placeholder: s.smtp_pass_set ? "•••••••• saved (leave empty to keep)" : "App password", autocomplete: "new-password" }), from: h("input", { class: "input", value: s.smtp_from, placeholder: "gate@university.edu.pk" }),
    rcpt: h("input", { class: "input", value: s.report_recipients, placeholder: "security@university.edu.pk, admin@…" }), time: h("input", { class: "input", type: "time", value: s.report_time }) };
  const mSave = saveBtn("Save e-mail settings");
  mSave.addEventListener("click", () => save({ smtp_host: f.host.value.trim(), smtp_port: Number(f.port.value || 587), smtp_user: f.user.value.trim(), smtp_pass: f.pass.value, smtp_from: f.from.value.trim(), report_recipients: f.rcpt.value.trim(), report_time: f.time.value }, mSave, "E-mail settings saved").then(() => { f.pass.value = ""; }));
  root.append(card("Daily e-mail report", "Optional. Without it, reports are still created every day and can be downloaded in Reports.",
    h("div", { class: "form-grid" }, field("Mail server", f.host), field("Port", f.port), field("User name", f.user), field("Password", f.pass, "For Gmail use an App Password."), field("Sender address", f.from), field("Report time", f.time)), field("Send to (comma separated)", f.rcpt), mSave));

  // ---------- backup / restore ----------
  const rfile = h("input", { type: "file", accept: ".json,application/json", class: "sr-only", id: "restore-in" });
  const rpick = h("label", { class: "btn", for: "restore-in" }, icon("upload", "sm"), "Restore from a backup file");
  rfile.addEventListener("change", async () => {
    const file = rfile.files[0]; if (!file) return;
    if (!(await confirmBox({ title: "Restore this backup?", message: "All current owners, vehicles, events, users and settings are replaced by the backup. Everyone is signed out afterwards. Nothing changes if the file is not valid.", confirmText: "Restore", danger: true }))) { rfile.value = ""; return; }
    setBusy(rpick, true);
    try { await upload("/api/restore", file); toast("Backup restored. Please sign in again.", "ok"); setTimeout(() => location.reload(), 1200); } catch (e) { toast(e.message, "bad"); setBusy(rpick, false); } finally { rfile.value = ""; }
  });
  const dl = h("button", { class: "btn btn-primary" }, icon("download", "sm"), "Download backup");
  dl.addEventListener("click", () => { downloadUrl("/api/backup"); toast("Backup download started", "info"); });
  root.append(card("Backup & restore", "Take a backup every week and keep it safe (USB or a cloud drive).", h("div", { class: "row wrap" }, dl, rpick, rfile),
    h("p", { class: "hint" }, "The backup file holds owners, vehicles, events, alerts, users and settings. It does not include the mail password. Pictures live in the data folder: copy that folder as well for a complete copy.")));

  // ---------- demo data ----------
  const dstat = h("div", { class: "chip" }, ""), dLoad = h("button", { class: "btn" }, icon("plus", "sm"), "Load demo data"), dRemove = h("button", { class: "btn btn-danger" }, icon("trash", "sm"), "Remove demo & test data");
  const drawDemo = () => { dstat.textContent = `${demo.faculty} demo owners · ${demo.vehicles} demo vehicles · ${demo.events} demo/test events`; dstat.className = "chip " + (demo.vehicles || demo.events ? "warn" : "ok"); dRemove.disabled = !(demo.faculty || demo.vehicles || demo.events); };
  dLoad.addEventListener("click", async () => { await withBusy(dLoad, async () => { try { const r = await post("/api/demo/load"); toast(r.vehicles ? `Added ${r.faculty} fictional owners with ${r.vehicles} vehicles` : "Demo data is already loaded", r.vehicles ? "ok" : "info"); demo = await get("/api/demo"); drawDemo(); } catch (e) { toast(e.message, "bad"); } }); });
  dRemove.addEventListener("click", async () => {
    if (!(await confirmBox({ title: "Remove all demo and test data?", message: "Deletes the fictional owners and vehicles and every event that came from the test video. Real records are not touched. Do this before the system goes live.", confirmText: "Remove", danger: true }))) return;
    await withBusy(dRemove, async () => { try { const r = await post("/api/demo/remove"); toast(`Removed ${r.faculty} owners, ${r.vehicles} vehicles and ${r.events} test events`, "ok"); demo = await get("/api/demo"); drawDemo(); ctx.refreshDash(); } catch (e) { toast(e.message, "bad"); } });
  });
  drawDemo();
  // ---- AI engine: choose each of the 9 models (vehicle / plate / OCR x Light, Medium, Heavy) ----
  const aiBody = h("div", { class: "col gap-l" }, h("span", { class: "muted small" }, "Checking…"));
  root.append(card("AI engine", "Choose each model separately. Heavier models are slower but more accurate.", aiBody));
  (async () => {
    try {
      const ai = await get("/api/ai/models");
      clear(aiBody);
      const pick = {};
      const names = { vehicle: "Vehicle Detection Model", plate: "Number Plate Detection Model", ocr: "OCR / Number Recognition Model" };
      for (const [c, label] of Object.entries(names)) {
        pick[c] = selectBox(Object.entries(ai.options[c]).map(([t, n]) => [t, `${t[0].toUpperCase() + t.slice(1)}: ${n}`]), ai.saved[c]);
        aiBody.append(field(label, pick[c]));
      }
      const aiStatus = h("p", { class: "hint" });
      const aiProvider = h("p", { class: "hint" });
      const showDevice = (d) => { aiStatus.textContent = "Running on: " + (Object.entries(d || {}).map(([c, p]) => `${c} ${String(p).replace("ExecutionProvider", "")}`).join(", ") || "no model loaded"); };
      showDevice(ai.device);
      const showProvider = async () => {
        try {
          const st = await get("/api/ai/status");
          const fallbacks = Object.entries(st.models || {}).filter(([, m]) => m.fallback).map(([c, m]) => `${c}: ${m.fallback}`);
          aiProvider.textContent = `Active ONNX provider is read from each live session. Requested: ${st.requested} · available here: ${(st.available_providers || []).join(", ") || "none"}` +
            (st.gpu_active ? " · GPU active" : " · running on CPU (no GPU claimed)") +
            (fallbacks.length ? " · Fallback: " + fallbacks.join(" | ") : "");
        } catch (e) { aiProvider.textContent = ""; }
      };
      showProvider();
      const aiButton = (action, label, cls) => {
        const b = h("button", { class: "btn " + cls }, label);
        b.addEventListener("click", () => withBusy(b, async () => {
          try {
            const r = await post("/api/ai/" + action, { vehicle: pick.vehicle.value, plate: pick.plate.value, ocr: pick.ocr.value });
            const bad = Object.entries(r.result || {}).filter(([, e]) => e).map(([c, e]) => `${c}: ${e}`);
            toast(bad.length ? bad.join(" | ") : { save: "Saved (used after restart)", apply: "Models applied", test: "All three models load correctly" }[action], bad.length ? "bad" : "ok");
            showDevice((await get("/api/ai/models")).device); showProvider();
          } catch (e) { toast(e.message, "bad"); }
        }));
        return b;
      };
      aiBody.append(h("div", { class: "row wrap" }, aiButton("save", "Save", ""), aiButton("apply", "Apply", "btn-primary"), aiButton("test", "Test", "")), aiStatus, aiProvider);
    } catch (e) { clear(aiBody).append(h("span", { class: "muted small" }, "Not available: " + e.message)); }
  })();
  root.append(card("Demo data", "About 12 fictional owners and 14 vehicles to try the system. Remove them before live use.", dstat, h("div", { class: "row wrap" }, dLoad, dRemove),
    h("p", { class: "hint" }, "The demo includes the plate SAU-5341 so the sample test video shows a matched vehicle.")));
}
