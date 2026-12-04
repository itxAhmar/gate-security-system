// Copyright (c) 2026 Muhammad Ahmar. See LICENSE.
// events.js - the full history with filters (entry and exit are separate event types, FR-18) and a detail drawer.
import { get, qs } from "../api.js";
import { h, icon, clear, toast, field, selectBox, plateChip, statusChip, dirChip, sourceChip, fmtDate, fmtTime, imgWithFallback, TYPE_LABEL, debounce, emptyState, skeletons, isoDay, dayStartMs, dayEndMs, downloadUrl, setBusy } from "../ui.js";
import { openEventDrawer } from "./shared.js";

export default async function mount(ctx) {
  ctx.setHeader("Events", "Every entry and exit, with pictures");
  const PAGE = 25; let offset = 0, total = 0, seq = 0;
  const today = isoDay();
  const from = h("input", { class: "input", type: "date", max: today }), to = h("input", { class: "input", type: "date", max: today });
  const plate = h("input", { class: "input", placeholder: "Plate (partial ok)", autocomplete: "off" });
  const owner = h("input", { class: "input", placeholder: "Owner name", autocomplete: "off" });
  const dir = selectBox([["", "Entry and exit"], ["ENTRY", "Entries only"], ["EXIT", "Exits only"]], "");
  const status = selectBox([["", "Any result"], ["MATCHED", "Matched"], ["UNKNOWN", "Unknown"], ["UNCLEAR", "Unreadable"]], "");
  const type = selectBox([["", "Any vehicle"], ...Object.entries(TYPE_LABEL)], "");
  const source = selectBox([["", "Any source"], ["camera", "Camera only"], ["test_video", "Test video only"]], "");
  const body = h("tbody"), info = h("span", { class: "muted small" }), prev = h("button", { class: "btn btn-sm", disabled: true }, icon("chev-l", "sm"), "Newer"), next = h("button", { class: "btn btn-sm", disabled: true }, "Older", icon("chev-r", "sm"));
  const reset = h("button", { class: "btn btn-sm btn-ghost" }, "Clear filters");
  const csv = ctx.isAdmin ? h("button", { class: "btn btn-sm" }, icon("download", "sm"), "Export CSV") : null;
  ctx.root.append(h("div", { class: "stack stagger" },
    h("div", { class: "card flat" }, h("div", { class: "filters" }, field("From", from), field("To", to), field("Plate", plate), field("Owner", owner), field("Event", dir), field("Result", status), field("Vehicle", type), field("Source", source)),
      h("div", { class: "row wrap", style: { marginTop: "12px" } }, reset, csv)),
    h("div", { class: "card pad0" }, h("div", { class: "table-wrap" }, h("table", { class: "tbl" }, h("thead", {}, h("tr", {}, ["Picture", "Time", "Event", "Plate", "Owner", "Vehicle", "Result", ""].map((t) => h("th", {}, t)))), body)),
      h("div", { class: "pager", style: { padding: "12px 16px" } }, info, prev, next))));

  const params = () => ({ start: from.value ? dayStartMs(from.value) : "", end: to.value ? dayEndMs(to.value) : "", plate: plate.value.trim(), owner: owner.value.trim(), direction: dir.value, status: status.value, type: type.value, source: source.value });
  async function load() {
    const my = ++seq; clear(body).append(h("tr", {}, h("td", { colspan: 8 }, ...skeletons(3, 40))));
    try {
      const r = await get("/api/events" + qs({ ...params(), limit: PAGE, offset }));
      if (my !== seq) return; total = r.total; clear(body);
      if (!r.items.length) body.append(h("tr", {}, h("td", { colspan: 8 }, emptyState("list", "No events match", "Try clearing a filter."))));
      r.items.forEach((e) => {
        const tr = h("tr", { class: "row-click", tabindex: "0" },
          h("td", {}, e.has_image ? imgWithFallback(`/api/events/${e.id}/image`, "Vehicle", "thumb-img") : h("div", { class: "thumb-img", style: { display: "grid", placeItems: "center", color: "var(--ink-3)", fontSize: "11px" } }, "none")),
          h("td", {}, h("div", {}, fmtTime(e.ts)), h("small", { class: "faint" }, fmtDate(e.ts))),
          h("td", {}, dirChip(e.direction)), h("td", {}, plateChip(e.plate, "sm")),
          h("td", {}, e.owner || h("span", { class: "faint" }, "—"), e.department ? h("div", { class: "tiny faint" }, e.department) : null),
          h("td", {}, TYPE_LABEL[e.vehicle_type] || e.vehicle_type || "—"),
          h("td", {}, h("div", { class: "row gap-s wrap" }, statusChip(e.status), sourceChip(e.source), e.corrected ? h("span", { class: "chip info" }, "corrected") : null, e.decision ? h("span", { class: "chip" }, e.decision.toLowerCase()) : null)),
          h("td", {}, icon("chev-r", "sm")));
        const open = () => openEventDrawer(ctx, e.id, load);
        tr.addEventListener("click", open); tr.addEventListener("keydown", (k) => { if (k.key === "Enter") open(); });
        body.append(tr);
      });
      const a = total ? offset + 1 : 0, b = Math.min(total, offset + PAGE);
      info.textContent = total ? `${a}–${b} of ${total}` : "0 events"; prev.disabled = offset === 0; next.disabled = offset + PAGE >= total;
    } catch (e) { if (my === seq) { clear(body); toast(e.message, "bad"); } }
  }
  const go = () => { offset = 0; load(); };
  const deb = debounce(go, 300);
  [from, to, dir, status, type, source].forEach((i) => i.addEventListener("change", go));
  [plate, owner].forEach((i) => i.addEventListener("input", deb));
  prev.addEventListener("click", () => { offset = Math.max(0, offset - PAGE); load(); }); next.addEventListener("click", () => { offset += PAGE; load(); });
  reset.addEventListener("click", () => { [from, to, plate, owner].forEach((i) => (i.value = "")); [dir, status, type, source].forEach((s) => (s.value = "")); go(); });
  if (csv) csv.addEventListener("click", () => { const p = params(); downloadUrl("/api/events/export/csv" + qs({ start: p.start, end: p.end, plate: p.plate, owner: p.owner, direction: p.direction, status: p.status, type: p.type, source: p.source })); toast("Download started", "info"); });
  ctx.on(ctx.bus, "ws", (e) => { if (e.detail.type === "event" && offset === 0) load(); });
  await load();
}
