// Copyright (c) 2026 Muhammad Ahmar. See LICENSE.
// alerts.js - the review queue for unknown and unreadable vehicles (SRS FR-13, FR-14, UC-04).
import { get, patch } from "../api.js";
import { h, icon, clear, toast, modal, field, selectBox, setBusy, plateChip, imgWithFallback, relTime, fmtDateTime, alertStatusChip, segmented, emptyState, lightbox, TYPE_LABEL, skeletons, confirmBox } from "../ui.js";
import { openEventDrawer, correctDialog } from "./shared.js";

export default async function mount(ctx) {
  ctx.setHeader("Alerts", "Unknown and unreadable vehicles that need a person to look");
  let filter = "open", limit = 40, newest = 0;
  const list = h("div", { class: "results" });
  const more = h("button", { class: "btn hide" }, "Show more");
  const seg = segmented([["open", "Open"], ["ACTIVE", "Active"], ["INVESTIGATING", "Investigating"], ["ACKNOWLEDGED", "Acknowledged"], ["CLEARED", "Cleared"], ["all", "All"]], filter, (v) => { filter = v; limit = 40; load(); }, "Alert filter");
  ctx.root.append(h("div", { class: "stack stagger" }, h("div", { class: "card flat" }, h("div", { class: "row wrap" }, seg, h("span", { class: "muted small right" }, "An alert is a request to look, not proof of wrongdoing."))), list, h("div", { class: "row", style: { justifyContent: "center" } }, more)));
  more.addEventListener("click", () => { limit += 40; load(); });

  function investigate(a) {
    const status = selectBox([["ACTIVE", "Active"], ["INVESTIGATING", "Investigating"], ["ACKNOWLEDGED", "Acknowledged"], ["CLEARED", "Cleared"]], a.status);
    const note = h("textarea", { class: "input", maxlength: "500", placeholder: "What did you find? Who did you refer it to?" }, a.note || "");
    const susp = h("input", { type: "checkbox" });
    const m = modal({ title: a.type, subtitle: `${a.plate && a.plate !== "-" ? a.plate : "Plate not read"} · ${fmtDateTime(a.ts)}`,
      body: h("div", { class: "col gap-l" }, field("Status", status), field("Note", note), h("label", { class: "check" }, susp, "Mark as a suspicious event")),
      actions: (mm) => { const b = h("button", { class: "btn btn-primary" }, "Save"); b.addEventListener("click", async () => { setBusy(b, true); try { await patch(`/api/alerts/${a.id}`, { status: status.value, note: note.value, mark_suspicious: susp.checked }); toast("Alert updated", "ok"); mm.close(); load(); ctx.refreshDash(); } catch (e) { toast(e.message, "bad"); setBusy(b, false); } }); return [h("button", { class: "btn", onclick: () => mm.close() }, "Cancel"), b]; } });
  }

  function card(a, isNew) {
    const quick = h("button", { class: "btn btn-sm" }, icon("check", "sm"), a.status === "CLEARED" ? "Reopen" : "Clear");
    quick.addEventListener("click", async () => { setBusy(quick, true); try { await patch(`/api/alerts/${a.id}`, { status: a.status === "CLEARED" ? "ACTIVE" : "CLEARED" }); load(); ctx.refreshDash(); } catch (e) { toast(e.message, "bad"); setBusy(quick, false); } });
    return h("div", { class: "alert-card" + (isNew ? " new" : "") },
      a.event_id || a.evidence_path ? imgWithFallback(`/api/evidence/${a.id}`, "Picture of the vehicle", "thumb-img", () => lightbox(`/api/evidence/${a.id}`)) : null,
      h("div", { class: "grow col gap-s" },
        h("div", { class: "row wrap" }, h("b", {}, a.type), alertStatusChip(a.status), a.source === "test_video" ? h("span", { class: "chip warn" }, icon("film"), "Test video") : null),
        h("div", { class: "row wrap" }, plateChip(a.plate, "sm"), a.vehicle_type ? h("span", { class: "chip" }, TYPE_LABEL[a.vehicle_type] || a.vehicle_type) : null, h("span", { class: "small faint" }, relTime(a.ts))),
        a.note ? h("p", { class: "small muted" }, a.note) : null,
        h("div", { class: "row wrap" },
          a.event_id ? h("button", { class: "btn btn-sm", onclick: () => openEventDrawer(ctx, a.event_id, () => { load(); ctx.refreshDash(); }) }, icon("info", "sm"), "Details") : null,
          h("button", { class: "btn btn-sm", onclick: () => investigate(a) }, icon("edit", "sm"), "Review"), quick)));
  }

  async function load() {
    try {
      const items = await get(`/api/alerts?limit=${limit}` + (filter === "open" ? "&open=true" : filter !== "all" ? "&status=" + filter : ""));
      const top = items.length ? items[0].id : 0, fresh = newest && top > newest; const prevNewest = newest; newest = Math.max(newest, top);
      clear(list).append(...(items.length ? items.map((a) => card(a, fresh && a.id > prevNewest)) : [h("div", { class: "card", style: { gridColumn: "1/-1" } }, emptyState("shield", filter === "open" ? "No open alerts" : "No alerts here", "Everything is reviewed."))]));
      more.classList.toggle("hide", items.length < limit);
    } catch (e) { toast(e.message, "bad"); }
  }
  clear(list).append(...skeletons(3, 120));
  ctx.on(ctx.bus, "ws", (e) => { if (["alert", "alert_update", "event"].includes(e.detail.type)) load(); });
  await load();
}
