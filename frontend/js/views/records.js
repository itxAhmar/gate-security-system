// Copyright (c) 2026 Muhammad Ahmar. See LICENSE.
// records.js - owners (faculty) and their vehicles: add, edit, deactivate, delete, photo (SRS FR-20..24, FR-33, FR-38).
import { get, post, put, del, upload, qs } from "../api.js";
import { h, icon, clear, toast, modal, confirmBox, field, selectBox, setBusy, plateChip, segmented, debounce, emptyState, initials, TYPE_LABEL, typeIcon, skeletons, withBusy } from "../ui.js";
import { PLATE_HINT } from "./shared.js";

const PROVINCES = ["", "Punjab", "Sindh", "Khyber Pakhtunkhwa", "Balochistan", "Islamabad (ICT)", "Azad Kashmir", "Gilgit-Baltistan", "Other"];

function vehicleFields(v = {}) {
  const plate = h("input", { class: "input", value: v.plate || "", placeholder: "LEA-4521", maxlength: "24", autocomplete: "off", spellcheck: "false", style: { textTransform: "uppercase" } });
  const type = selectBox(Object.entries(TYPE_LABEL), v.type || "Car");
  const make = h("input", { class: "input", value: v.make_model || "", placeholder: "Toyota Corolla", maxlength: "60" });
  const color = h("input", { class: "input", value: v.color || "", placeholder: "White", maxlength: "30" });
  const prov = selectBox(PROVINCES.map((p) => [p, p || "Province (optional)"]), v.province || "");
  return { plate, type, make, color, prov, get: () => ({ plate: plate.value.trim(), type: type.value, make_model: make.value.trim(), color: color.value.trim(), province: prov.value }) };
}

export default async function mount(ctx) {
  ctx.setHeader("Owners & vehicles", "Approved faculty, staff and their vehicles");
  let q = "", activeFilter = "all", seq = 0;
  const search = h("input", { class: "input", placeholder: "Search name, employee ID, department or plate", autocomplete: "off" });
  const seg = segmented([["all", "All"], ["1", "Active"], ["0", "Deactivated"]], activeFilter, (v) => { activeFilter = v; load(); }, "Status");
  const add = h("button", { class: "btn btn-primary" }, icon("plus", "sm"), "Add owner");
  const body = h("tbody"), count = h("span", { class: "muted small" });
  const demoBox = h("div", { class: "banner info hide" });
  ctx.root.append(h("div", { class: "stack stagger" }, demoBox,
    h("div", { class: "card flat" }, h("div", { class: "row wrap" }, h("div", { class: "input-icon grow", style: { minWidth: "240px" } }, icon("search"), search), seg, add)),
    h("div", { class: "card pad0" }, h("div", { class: "table-wrap" }, h("table", { class: "tbl" }, h("thead", {}, h("tr", {}, ["Owner", "Department", "Vehicles", "Status", ""].map((t) => h("th", {}, t)))), body)), h("div", { class: "pager", style: { padding: "10px 16px" } }, count))));

  function avatar(f) { const a = h("div", { class: "avatar" }, initials(f.full_name)); if (f.photo) { const i = h("img", { src: `/api/faculty/${f.id}/photo?t=${f.updated_at}`, alt: "" }); i.addEventListener("error", () => i.remove()); a.append(i); } return a; }

  async function load() {
    const my = ++seq; clear(body).append(h("tr", {}, h("td", { colspan: 5 }, ...skeletons(3, 44))));
    try {
      const rows = await get("/api/faculty" + qs({ q, active: activeFilter === "all" ? "" : activeFilter === "1" ? "true" : "false", limit: 500 }));
      if (my !== seq) return; clear(body); count.textContent = rows.length + " owner" + (rows.length === 1 ? "" : "s");
      if (!rows.length) body.append(h("tr", {}, h("td", { colspan: 5 }, emptyState("users", "No owners yet", "Add the first owner with “Add owner”, or load demo data from Settings."))));
      rows.forEach((f) => {
        const tgl = h("button", { class: "btn btn-sm", title: f.active ? "Deactivate (keeps the record)" : "Activate again" }, f.active ? "Deactivate" : "Activate");
        tgl.addEventListener("click", async () => { try { await post(`/api/faculty/${f.id}/active`, { active: !f.active }); toast(f.active ? "Owner deactivated. Their vehicles will show as unknown." : "Owner activated", "ok"); load(); } catch (e) { toast(e.message, "bad"); } });
        const ed = h("button", { class: "btn btn-sm" }, icon("edit", "sm"), "Edit"); ed.addEventListener("click", () => ownerDialog(f));
        const rm = h("button", { class: "btn btn-sm btn-danger icon-btn", "aria-label": "Delete owner" }, icon("trash", "sm"));
        rm.addEventListener("click", async () => { if (await confirmBox({ title: "Delete this owner?", message: `${f.full_name} and ${f.vehicles.length} vehicle(s) will be removed. Past events keep the saved plate text. This cannot be undone.`, confirmText: "Delete", danger: true })) { try { await del(`/api/faculty/${f.id}`); toast("Owner deleted", "ok"); load(); } catch (e) { toast(e.message, "bad"); } } });
        body.append(h("tr", { style: { opacity: f.active ? 1 : 0.6 } },
          h("td", {}, h("div", { class: "row" }, avatar(f), h("div", {}, h("b", {}, f.full_name), h("div", { class: "small faint" }, f.employee_id)))),
          h("td", {}, f.department, f.designation ? h("div", { class: "small faint" }, f.designation) : null),
          h("td", {}, h("div", { class: "row wrap gap-s" }, f.vehicles.map((v) => h("span", { class: "row gap-s", title: [TYPE_LABEL[v.type], v.make_model, v.color].filter(Boolean).join(" · ") }, plateChip(v.plate, "sm"), !v.active ? h("span", { class: "chip bad" }, "off") : null)))),
          h("td", {}, h("span", { class: "chip " + (f.active ? "ok" : "bad") }, f.active ? "Active" : "Deactivated")),
          h("td", {}, h("div", { class: "row gap-s wrap", style: { justifyContent: "flex-end" } }, ed, tgl, rm))));
      });
    } catch (e) { if (my === seq) { clear(body); toast(e.message, "bad"); } }
  }

  // ----- add / edit dialog -----
  function ownerDialog(f) {
    const edit = !!f;
    const name = h("input", { class: "input", value: f?.full_name || "", maxlength: "80", placeholder: "Full name" });
    const emp = h("input", { class: "input", value: f?.employee_id || "", maxlength: "32", placeholder: "e.g. E-1024", style: { textTransform: "uppercase" } });
    const dept = h("input", { class: "input", value: f?.department || "", maxlength: "80", placeholder: "e.g. Computer Science" });
    const desig = h("input", { class: "input", value: f?.designation || "", maxlength: "60", placeholder: "Optional" });
    const contact = h("input", { class: "input", value: f?.contact || "", maxlength: "30", placeholder: "Optional (only if policy allows)" });
    const err = h("div", { class: "err-text", role: "alert" });
    const vehBox = h("div", { class: "col" });
    const rows = [];
    const addRow = () => { const vf = vehicleFields(); rows.push(vf); const del_ = h("button", { class: "btn btn-ghost icon-btn btn-sm", "aria-label": "Remove this vehicle row", type: "button" }, icon("x", "sm"));
      const row = h("div", { class: "veh-edit" }, field("Plate", vf.plate), field("Type", vf.type), field("Make / model", vf.make), field("Colour", vf.color), field("Province", vf.prov), del_);
      del_.addEventListener("click", () => { if (rows.length > 1) { rows.splice(rows.indexOf(vf), 1); row.remove(); } }); vehBox.append(row); };
    const photoBox = h("div", { class: "row wrap" });

    function existingVehicles(m) {
      clear(vehBox);
      (f.vehicles || []).forEach((v) => {
        const vf = vehicleFields(v);
        const save = h("button", { class: "btn btn-sm btn-primary", type: "button" }, "Save");
        const off = h("button", { class: "btn btn-sm", type: "button" }, v.active ? "Deactivate" : "Activate");
        const rm = h("button", { class: "btn btn-sm btn-danger icon-btn", type: "button", "aria-label": "Delete vehicle" }, icon("trash", "sm"));
        save.addEventListener("click", async () => { await withBusy(save, async () => { try { await put(`/api/vehicles/${v.id}`, vf.get()); toast("Vehicle saved", "ok"); await refresh(); } catch (e) { toast(e.message, "bad"); } }); });
        off.addEventListener("click", async () => { try { await post(`/api/vehicles/${v.id}/active`, { active: !v.active }); toast(v.active ? "Vehicle deactivated" : "Vehicle activated", "ok"); await refresh(); } catch (e) { toast(e.message, "bad"); } });
        rm.addEventListener("click", async () => { if (await confirmBox({ title: "Delete vehicle " + v.plate + "?", message: "Past events keep the plate text.", confirmText: "Delete", danger: true })) { try { await del(`/api/vehicles/${v.id}`); toast("Vehicle deleted", "ok"); await refresh(); } catch (e) { toast(e.message, "bad"); } } });
        vehBox.append(h("div", { class: "veh-edit" + (v.active ? "" : " inactive") }, field("Plate", vf.plate), field("Type", vf.type), field("Make / model", vf.make), field("Colour", vf.color), field("Province", vf.prov), h("div", { class: "row gap-s wrap" }, save, off, rm)));
      });
      const nf = vehicleFields(); const addBtn = h("button", { class: "btn btn-sm", type: "button" }, icon("plus", "sm"), "Add this vehicle");
      addBtn.addEventListener("click", async () => { await withBusy(addBtn, async () => { try { await post(`/api/faculty/${f.id}/vehicles`, nf.get()); toast("Vehicle added", "ok"); await refresh(); } catch (e) { toast(e.message, "bad"); } }); });
      vehBox.append(h("div", { class: "veh-edit", style: { borderStyle: "dashed" } }, field("New plate", nf.plate), field("Type", nf.type), field("Make / model", nf.make), field("Colour", nf.color), field("Province", nf.prov), addBtn));
    }
    async function refresh() { f = await get(`/api/faculty/${f.id}`); existingVehicles(); drawPhoto(); load(); }
    function drawPhoto() {
      clear(photoBox);
      const file = h("input", { type: "file", accept: "image/*", class: "sr-only", id: "photo-in" });
      const pick = h("label", { class: "btn btn-sm", for: "photo-in" }, icon("upload", "sm"), f.photo ? "Change photo" : "Add photo");
      file.addEventListener("change", async () => { if (!file.files[0]) return; try { await upload(`/api/faculty/${f.id}/photo`, file.files[0]); toast("Photo saved", "ok"); await refresh(); } catch (e) { toast(e.message, "bad"); } });
      photoBox.append(avatar(f), file, pick);
      if (f.photo) { const r = h("button", { class: "btn btn-sm btn-ghost", type: "button" }, "Remove photo"); r.addEventListener("click", async () => { try { await del(`/api/faculty/${f.id}/photo`); await refresh(); } catch (e) { toast(e.message, "bad"); } }); photoBox.append(r); }
      photoBox.append(h("span", { class: "hint" }, "Optional. Only add photos if university policy allows it."));
    }
    if (edit) { existingVehicles(); drawPhoto(); } else addRow();

    const m = modal({ title: edit ? "Edit owner" : "Add owner", subtitle: edit ? f.employee_id : "Full name, employee ID, department and at least one plate are required.", size: "xl",
      body: h("div", { class: "col gap-l" },
        edit ? photoBox : null,
        h("div", { class: "form-grid" }, field("Full name *", name), field("Employee ID *", emp), field("Department *", dept), field("Designation", desig), field("Contact number", contact, ctx.isAdmin ? "Only administrators see this." : "", "full")),
        h("div", {}, h("h3", { style: { marginBottom: "4px" } }, "Vehicles"), h("p", { class: "hint", style: { marginBottom: "10px" } }, PLATE_HINT + ". One owner can have several vehicles."), vehBox,
          edit ? null : h("button", { class: "btn btn-sm", type: "button", style: { marginTop: "10px" }, onclick: addRow }, icon("plus", "sm"), "Add another vehicle")), err),
      actions: (mm) => {
        const save = h("button", { class: "btn btn-primary" }, icon("check", "sm"), edit ? "Save owner details" : "Create owner");
        save.addEventListener("click", async () => {
          err.textContent = ""; setBusy(save, true);
          const data = { full_name: name.value.trim(), employee_id: emp.value.trim(), department: dept.value.trim(), designation: desig.value.trim(), contact: contact.value.trim() };
          try {
            if (edit) { await put(`/api/faculty/${f.id}`, data); toast("Owner saved", "ok"); }
            else { await post("/api/faculty", { ...data, vehicles: rows.map((r) => r.get()).filter((v) => v.plate) }); toast("Owner created", "ok"); }
            mm.close(); load();
          } catch (e) { err.textContent = e.message; setBusy(save, false); }
        });
        return [h("button", { class: "btn", onclick: () => mm.close() }, edit ? "Close" : "Cancel"), save];
      } });
  }

  add.addEventListener("click", () => ownerDialog(null));
  search.addEventListener("input", debounce(() => { q = search.value.trim(); load(); }, 250));
  // demo-data reminder (SRS FR-39: dummy records must be removed before live use)
  try { const d = await get("/api/demo"); if (d.vehicles || d.events) { clear(demoBox).append(icon("info"), h("span", {}, h("b", {}, "Demo data is present. "), `${d.faculty} fictional owners, ${d.vehicles} vehicles and ${d.events} demo/test events. Remove them in Settings before live use.`)); demoBox.classList.remove("hide"); } } catch { /* not important */ }
  await load();
}
