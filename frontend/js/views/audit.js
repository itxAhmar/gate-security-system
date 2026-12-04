// Copyright (c) 2026 Muhammad Ahmar. See LICENSE.
// audit.js - who changed what, and when, with old and new values (SRS FR-35, NFR-09).
import { get, qs } from "../api.js";
import { h, icon, clear, toast, field, selectBox, debounce, fmtDate, fmtTime, emptyState, skeletons } from "../ui.js";

function diffCell(oldV, newV) {
  const parse = (s) => { if (s == null) return null; try { const o = JSON.parse(s); return o && typeof o === "object" ? o : s; } catch { return s; } };
  const o = parse(oldV), n = parse(newV); const show = (v) => (typeof v === "object" ? JSON.stringify(v) : String(v));
  if (o && n && typeof o === "object" && typeof n === "object" && !Array.isArray(o) && !Array.isArray(n)) {
    const keys = [...new Set([...Object.keys(o), ...Object.keys(n)])];
    return h("div", { class: "diff" }, keys.map((k) => h("div", {}, h("i", {}, k + ": "), k in o ? h("span", { class: "old" }, show(o[k])) : null, k in o && k in n ? " → " : null, k in n ? h("span", { class: "new" }, show(n[k])) : null)));
  }
  if (o == null && n == null) return h("span", { class: "faint" }, "—");
  return h("div", { class: "diff" }, o != null ? h("div", {}, h("i", {}, "before: "), h("span", { class: "old" }, show(o))) : null, n != null ? h("div", {}, h("i", {}, "after: "), h("span", { class: "new" }, show(n))) : null);
}

export default async function mount(ctx) {
  ctx.setHeader("Audit history", "Every important change, with the person who made it");
  const PAGE = 100; let offset = 0, seq = 0;
  const text = h("input", { class: "input", placeholder: "Search action or user", autocomplete: "off" });
  const type = selectBox([["", "All records"], ["faculty", "Owners"], ["vehicle", "Vehicles"], ["event", "Events and corrections"], ["alert", "Alerts"], ["user", "Users"], ["settings", "Settings"], ["export", "Exports"], ["backup", "Backups"], ["demo", "Demo data"], ["report", "Reports"], ["retention", "Retention"]], "");
  const body = h("tbody"), more = h("button", { class: "btn hide" }, "Show older");
  ctx.root.append(h("div", { class: "stack stagger" }, h("div", { class: "card flat" }, h("div", { class: "filters" }, field("Search", text), field("Record type", type))),
    h("div", { class: "card pad0" }, h("div", { class: "table-wrap" }, h("table", { class: "tbl" }, h("thead", {}, h("tr", {}, ["When", "Who", "What", "Record", "Change"].map((t) => h("th", {}, t)))), body)), h("div", { class: "pager", style: { padding: "12px 16px" } }, more))));
  async function load(append) {
    const my = ++seq; if (!append) { offset = 0; clear(body).append(h("tr", {}, h("td", { colspan: 5 }, ...skeletons(3, 36)))); }
    try {
      const rows = await get("/api/audit" + qs({ limit: PAGE, offset, q: text.value.trim(), record_type: type.value })); if (my !== seq) return;
      if (!append) clear(body);
      if (!rows.length && !append) body.append(h("tr", {}, h("td", { colspan: 5 }, emptyState("shield", "Nothing recorded yet"))));
      rows.forEach((a) => body.append(h("tr", {}, h("td", {}, h("div", { class: "mono" }, fmtTime(a.ts)), h("small", { class: "faint" }, fmtDate(a.ts))), h("td", {}, a.username || "system"), h("td", {}, a.action), h("td", { class: "small muted" }, a.record_type ? `${a.record_type}${a.record_id ? " #" + a.record_id : ""}` : "—"), h("td", {}, diffCell(a.old_value, a.new_value)))));
      more.classList.toggle("hide", rows.length < PAGE);
    } catch (e) { toast(e.message, "bad"); }
  }
  text.addEventListener("input", debounce(() => load(false), 300)); type.addEventListener("change", () => load(false));
  more.addEventListener("click", () => { offset += PAGE; load(true); });
  await load(false);
}
