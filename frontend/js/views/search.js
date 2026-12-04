// Copyright (c) 2026 Muhammad Ahmar. See LICENSE.
// search.js - find a vehicle or owner by plate (full or partial), name, employee ID or department (SRS FR-26, FR-27).
import { get, qs } from "../api.js";
import { h, icon, clear, toast, modal, plateChip, statusChip, dirChip, segmented, debounce, emptyState, initials, TYPE_LABEL, typeIcon, fmtDateTime, relTime, fmtDuration, alertStatusChip, skeletons } from "../ui.js";
import { openEventDrawer } from "./shared.js";

export default async function mount(ctx) {
  ctx.setHeader("Search", "Plate, owner name, employee ID or department");
  let by = "all", seq = 0;
  const q = h("input", { class: "input", placeholder: "Type a plate (LEA-45), a name, an employee ID or a department…", autocomplete: "off", spellcheck: "false", "aria-label": "Search" });
  const seg = segmented([["all", "Everything"], ["plate", "Plate"], ["name", "Name"], ["employee", "Employee ID"], ["department", "Department"]], by, (v) => { by = v; run(); }, "Search by");
  const out = h("div", { class: "results" });
  ctx.root.append(h("div", { class: "stack stagger" }, h("div", { class: "card" }, h("div", { class: "col gap-l" }, h("div", { class: "input-icon" }, icon("search"), q), seg)), out));

  function avatar(f) {
    const a = h("div", { class: "avatar" }, initials(f.full_name));
    if (f.photo) { const i = h("img", { src: `/api/faculty/${f.id}/photo`, alt: "" }); i.addEventListener("error", () => i.remove()); a.append(i); }
    return a;
  }
  function vehicleRow(v, f) {
    const b = h("button", { class: "btn btn-sm", title: "Open vehicle details" }, icon(typeIcon(v.type), "sm"), plateChip(v.plate, "sm"));
    b.addEventListener("click", () => vehicleDialog(v.plate));
    return h("div", { class: "row wrap gap-s" }, b, h("span", { class: "small muted" }, [TYPE_LABEL[v.type], v.make_model, v.color].filter(Boolean).join(" · ")),
      !v.active || !f.active ? h("span", { class: "chip bad" }, "deactivated") : v.inside ? h("span", { class: "chip ok pulse" }, h("span", { class: "dot" }), `inside ${fmtDuration(Date.now() - v.since)}`) : h("span", { class: "chip" }, "outside"));
  }
  async function vehicleDialog(plate) {
    const body = h("div", { class: "col gap-l" }, ...skeletons(2, 80));
    modal({ title: "Vehicle " + plate, size: "wide", body });
    try {
      const d = await get(`/api/vehicles/plate/${encodeURIComponent(plate)}`);
      clear(body);
      const approved = !!(d.vehicle && d.vehicle.active && (!d.faculty || d.faculty.active));      // same rule the gate uses to match a plate
      body.append(h("div", { class: "plate-row" }, plateChip(d.plate, "lg"), d.vehicle ? h("span", { class: "chip " + (approved ? "ok" : "bad") }, approved ? "Registered" : (d.vehicle.active ? "Owner deactivated" : "Deactivated")) : h("span", { class: "chip bad" }, "Not registered"), d.state && d.state.inside ? h("span", { class: "chip ok pulse" }, h("span", { class: "dot" }), "Inside now") : null));
      if (d.faculty) body.append(h("dl", { class: "kv" }, h("dt", {}, "Owner"), h("dd", {}, d.faculty.full_name), h("dt", {}, "Employee ID"), h("dd", {}, d.faculty.employee_id), h("dt", {}, "Department"), h("dd", {}, d.faculty.department), d.faculty.designation ? [h("dt", {}, "Designation"), h("dd", {}, d.faculty.designation)] : null, d.faculty.contact ? [h("dt", {}, "Contact"), h("dd", {}, d.faculty.contact)] : null, d.vehicle ? [h("dt", {}, "Vehicle"), h("dd", {}, [TYPE_LABEL[d.vehicle.type], d.vehicle.make_model, d.vehicle.color, d.vehicle.province].filter(Boolean).join(" · "))] : null));
      body.append(h("h3", {}, "Recent events"));
      body.append(d.events.length ? h("div", { class: "col gap-s" }, d.events.map((e) => { const r = h("div", { class: "io-item " + (e.direction === "EXIT" ? "exit" : "entry"), role: "button", tabindex: "0" }, h("span", { class: "bar-dir" }), dirChip(e.direction), statusChip(e.status), h("span", { class: "small faint right" }, fmtDateTime(e.ts))); r.addEventListener("click", () => openEventDrawer(ctx, e.id)); return r; })) : h("p", { class: "muted small" }, "No events yet."));
      if (d.alerts.length) body.append(h("h3", {}, "Alerts"), h("div", { class: "col gap-s" }, d.alerts.slice(0, 5).map((a) => h("div", { class: "row small" }, h("b", {}, a.type), alertStatusChip(a.status), h("span", { class: "faint right" }, relTime(a.ts))))));
    } catch (e) { clear(body).append(h("p", { class: "err-text" }, e.message)); }
  }

  async function run() {
    const text = q.value.trim(); const my = ++seq;
    if (!text) { clear(out).append(h("div", { class: "card", style: { gridColumn: "1/-1" } }, emptyState("search", "Start typing to search", "Partial plates work: try “LEA-45” or “4521”."))); return; }
    clear(out).append(...skeletons(2, 110));
    try {
      const rows = await get("/api/search" + qs({ q: text, by }));
      if (my !== seq) return; clear(out);
      if (!rows.length) { out.append(h("div", { class: "card", style: { gridColumn: "1/-1" } }, emptyState("search", "No results", "Nothing matches “" + text + "”."))); return; }
      rows.forEach((f, i) => out.append(h("div", { class: "owner-card", style: { animationDelay: i * 40 + "ms" } }, avatar(f),
        h("div", { class: "grow" }, h("div", { class: "row wrap" }, h("b", {}, f.full_name), !f.active ? h("span", { class: "chip bad" }, "deactivated") : null),
          h("div", { class: "small muted" }, [f.employee_id, f.department, f.designation].filter(Boolean).join(" · ")), f.contact ? h("div", { class: "small faint" }, f.contact) : null,
          h("div", { class: "col gap-s", style: { marginTop: "8px" } }, f.vehicles.map((v) => vehicleRow(v, f)))))));
    } catch (e) { if (my === seq) { clear(out); toast(e.message, "bad"); } }
  }
  q.addEventListener("input", debounce(run, 250)); run(); q.focus();
}
