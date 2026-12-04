// Copyright (c) 2026 Muhammad Ahmar. See LICENSE.
// shared.js - pieces used by several screens: the vehicle verdict, the correction dialog, the guard decision buttons
// and the event detail drawer.
import { get, post } from "../api.js";
import { h, icon, toast, modal, drawer, field, selectBox, setBusy, plateChip, statusChip, dirChip, sourceChip, fmtDateTime, fmtTime, fmtDuration, relTime, TYPE_LABEL, typeIcon, imgWithFallback, lightbox, alertStatusChip, decisionLabel, clear, withBusy } from "../ui.js";

export const PLATE_HINT = "Use a plate like LEA-4521, ABC-123 or LEA-21-1234 (letters, then digits)";
export const picUrl = (id, kind = "vehicle") => `/api/events/${id}/image?kind=${kind}`;

const VERDICT = {
  MATCHED: { cls: "ok", ic: "check", title: "Matched · registered vehicle", sub: "The guard makes the entry decision." },
  UNKNOWN: { cls: "bad", ic: "alert", title: "Unknown · not registered", sub: "No approved record for this plate. Check the picture and follow the university procedure." },
  UNCLEAR: { cls: "warn", ic: "eye-off", title: "Unreadable · manual check", sub: "The plate could not be read clearly. Look at the picture and enter the plate by hand if you can." },
};
export function verdictBox(status) {
  const v = VERDICT[status] || { cls: "none", ic: "info", title: "Waiting for a vehicle", sub: "The next vehicle that crosses the gate line will appear here." };
  return h("div", { class: "verdict " + v.cls, role: "status" }, icon(v.ic, "ic-big"), h("div", {}, h("b", {}, v.title), h("span", {}, v.sub)));
}

export function ownerBlock(e) {
  if (e.status !== "MATCHED") return null;
  const rows = [["Owner", e.owner], ["Employee ID", e.employee_id], ["Department", e.department], ["Designation", e.designation], ["Vehicle", [e.make_model, e.color].filter(Boolean).join(" · ")]].filter((r) => r[1]);
  return h("dl", { class: "kv" }, rows.flatMap(([k, v]) => [h("dt", {}, k), h("dd", {}, v)]));
}

export function pictures(e) {
  const veh = e.has_image ? imgWithFallback(picUrl(e.id), "Vehicle picture", "", () => lightbox(picUrl(e.id), "Vehicle picture")) : "No picture saved";
  const plt = e.has_plate_image ? imgWithFallback(picUrl(e.id, "plate"), "Plate picture", "", () => lightbox(picUrl(e.id, "plate"), "Plate picture")) : null;
  if (!plt) return h("div", { class: "vehicle-pics" }, h("div", { class: "pic one" }, veh));
  return h("div", { class: "vehicle-pics" }, h("div", { class: "pic" }, veh), h("div", { class: "pic plate-pic" }, plt));
}

/** FR-07 / FR-09: correct the plate text and/or the vehicle type. */
export function correctDialog(ctx, e, onDone) {
  if (!ctx.me.can_correct && ctx.me.role !== "Admin") { toast("Only an administrator may correct records (see Settings).", "warn"); return; }
  const plate = h("input", { class: "input", value: e.plate && e.plate !== "-" ? e.plate : "", placeholder: "e.g. LEA-4521", maxlength: "24", autocomplete: "off", spellcheck: "false", style: { textTransform: "uppercase" } });
  const type = selectBox(Object.entries(TYPE_LABEL), e.vehicle_type || "Car");
  const note = h("input", { class: "input", placeholder: "Optional note (why)", maxlength: "200" });
  const err = h("div", { class: "err-text", role: "alert" });
  const imgs = e.has_image || e.has_plate_image ? pictures(e) : null;
  const m = modal({
    title: "Correct this event", subtitle: "Look at the picture, then fix the plate or the vehicle type. The change is saved with your name.", size: "wide",
    body: h("div", { class: "col gap-l" }, imgs,
      h("div", { class: "form-grid" }, field("Plate text", plate, PLATE_HINT), field("Vehicle type", type), field("Note", note, "", "full")), err),
    actions: (mm) => {
      const save = h("button", { class: "btn btn-primary" }, icon("check", "sm"), "Save correction");
      save.addEventListener("click", async () => {
        err.textContent = "";
        const body = { vehicle_type: type.value, note: note.value }; const p = plate.value.trim();
        if (p) body.plate = p;
        setBusy(save, true);
        try {
          const r = await post(`/api/events/${e.id}/correct`, body);
          toast(r.status === "MATCHED" ? `Saved. This vehicle belongs to ${r.owner}.` : r.status === "UNKNOWN" ? "Saved. No registered vehicle has this plate." : "Saved.", r.status === "MATCHED" ? "ok" : "info");
          mm.close(); onDone && onDone(r.event);
        } catch (ex) { err.textContent = ex.message; setBusy(save, false); }
      });
      return [h("button", { class: "btn", onclick: () => mm.close() }, "Cancel"), save];
    },
  });
  return m;
}

/** FR-40: the guard's own decision. It is a record only; NPRS never opens or closes anything. */
export function decisionBar(ctx, e, onDone) {
  const note = h("input", { class: "input", placeholder: "Note for this decision (optional)", maxlength: "300", value: "" });
  const done = e.decision ? h("div", { class: "decision-note" }, icon("shield", "sm"), h("span", {}, h("b", {}, decisionLabel[e.decision] || e.decision), ` by ${e.decision_by || "guard"}${e.decision_at ? " · " + fmtDateTime(e.decision_at) : ""}${e.decision_note ? " · " + e.decision_note : ""}`)) : null;
  const send = (decision, btn) => async () => {
    await withBusy(btn, async () => {
      try { await post(`/api/events/${e.id}/decision`, { decision, note: note.value }); toast("Decision recorded: " + decisionLabel[decision], "ok"); onDone && onDone(); }
      catch (ex) { toast(ex.message, "bad"); }
    });
  };
  const b1 = h("button", { class: "btn btn-primary", "data-sfx": "primary" }, icon("check", "sm"), "Allow");
  const b2 = h("button", { class: "btn" }, icon("flag", "sm"), "Refer");
  const b3 = h("button", { class: "btn btn-danger" }, icon("x", "sm"), "Refuse");
  b1.addEventListener("click", send("ALLOWED", b1)); b2.addEventListener("click", send("REFERRED", b2)); b3.addEventListener("click", send("REFUSED", b3));
  return h("div", { class: "col gap-s" }, done, h("div", { class: "lbl" }, e.decision ? "Change the decision" : "Guard decision"), note, h("div", { class: "decide" }, b1, b2, b3),
    h("p", { class: "hint" }, "This only records what you decided. The system never opens the gate or approves a vehicle by itself."));
}

export function eventKv(e) {
  const rows = [
    ["Time", fmtDateTime(e.ts)], ["Vehicle type", TYPE_LABEL[e.vehicle_type] || e.vehicle_type || "—"],
    ["Confidence", e.confidence != null && e.status !== "UNCLEAR" ? Math.round(e.confidence * 100) + "%" : ""],
    ["Owner", e.owner], ["Employee ID", e.employee_id], ["Department", e.department], ["Designation", e.designation],
    ["Vehicle", [e.make_model, e.color].filter(Boolean).join(" · ")], ["Stay inside", e.stay_ms ? fmtDuration(e.stay_ms) : ""],
    ["Recognition time", e.process_ms != null ? e.process_ms + " ms" : ""],
    ["Corrected", e.corrected ? `yes (read as ${e.original_plate && e.original_plate !== "-" ? e.original_plate : "unreadable"}${e.original_type && e.original_type !== e.vehicle_type ? ", " + (TYPE_LABEL[e.original_type] || e.original_type) : ""})` : ""],
  ].filter((r) => r[1]);
  return h("dl", { class: "kv" }, rows.flatMap(([k, v]) => [h("dt", {}, k), h("dd", {}, v)]));
}

/** Full detail of one event, opened from any list. */
export async function openEventDrawer(ctx, id, onChange) {
  const body = h("div", { class: "col gap-l" }, h("div", { class: "skeleton", style: { height: "200px" } }));
  const d = drawer({ title: "Event details", body, size: "" });
  const load = async () => {
    let e;
    try { e = await get(`/api/events/${id}`); } catch (ex) { clear(body).append(h("p", { class: "err-text" }, ex.message)); return; }
    clear(body);
    const reload = () => { onChange && onChange(); load(); };
    body.append(
      h("div", { class: "plate-row" }, plateChip(e.plate, "lg"), dirChip(e.direction), statusChip(e.status), sourceChip(e.source)),
      verdictBox(e.status), pictures(e), eventKv(e),
      h("div", { class: "row wrap" }, h("button", { class: "btn", onclick: () => correctDialog(ctx, e, reload) }, icon("edit", "sm"), "Correct plate / type")),
      decisionBar(ctx, e, reload));
    if (e.alert) {
      body.append(h("div", { class: "card flat", style: { padding: "14px" } }, h("div", { class: "row", style: { marginBottom: "8px" } }, h("b", {}, e.alert.type), alertStatusChip(e.alert.status)),
        e.alert.note ? h("p", { class: "small muted", style: { marginBottom: "8px" } }, e.alert.note) : null,
        h("div", { class: "col gap-s" }, e.alert_log.map((l) => h("div", { class: "small" }, h("span", { class: "faint" }, fmtTime(l.ts) + " · "), `${l.username}: ${l.action}`)))));
    }
    if (e.history && e.history.length > 1) {
      body.append(h("div", {}, h("h3", { style: { marginBottom: "8px" } }, "Recent events for this plate"),
        h("div", { class: "col gap-s" }, e.history.filter((x) => x.id !== e.id).slice(0, 6).map((x) => h("div", { class: "row small" }, dirChip(x.direction), statusChip(x.status), h("span", { class: "faint right" }, relTime(x.ts)))))));
    }
  };
  await load();
  return d;
}
