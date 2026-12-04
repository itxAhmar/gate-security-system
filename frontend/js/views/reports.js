// Copyright (c) 2026 Muhammad Ahmar. See LICENSE.
// reports.js - daily and monthly activity reports (SRS FR-28..30). Print / Save as PDF uses the browser; CSV opens in Excel.
import { get, post, qs } from "../api.js";
import { h, icon, clear, toast, field, selectBox, segmented, plateChip, statusChip, dirChip, fmtDateTime, fmtDate, emptyState, isoDay, downloadUrl, animateNumber, skeletons, setBusy, TYPE_LABEL, getTimezone } from "../ui.js";

export default async function mount(ctx) {
  ctx.setHeader("Reports", "Daily and monthly gate activity");
  let period = "day", seq = 0, current = null;
  const today = isoDay();
  const day = h("input", { class: "input", type: "date", value: today, max: today, "aria-label": "Day" });
  const month = h("input", { class: "input", type: "month", value: today.slice(0, 7), max: today.slice(0, 7), "aria-label": "Month" });
  const dayBox = field("Day", day), monthBox = field("Month", month); monthBox.classList.add("hide");
  const incTest = h("input", { type: "checkbox", checked: true });
  const seg = segmented([["day", "Daily"], ["month", "Monthly"]], period, (v) => { period = v; dayBox.classList.toggle("hide", v !== "day"); monthBox.classList.toggle("hide", v !== "month"); load(); }, "Period");
  const btnPrint = h("button", { class: "btn" }, icon("print", "sm"), "Print / Save as PDF"), btnCsv = h("button", { class: "btn" }, icon("download", "sm"), "Download CSV (Excel)");
  const stats = h("div", { class: "stat-row" }), bars = h("div", { class: "col" }), body = h("tbody"), summary = h("div", { class: "muted small" });
  const tableCard = h("div", { class: "card pad0" }, h("div", { class: "table-wrap", style: { maxHeight: "520px" } }, h("table", { class: "tbl" }, h("thead", {}, h("tr", {}, ["Date", "Time", "Event", "Plate", "Owner", "Employee ID", "Department", "Vehicle", "Result", "Stay"].map((t) => h("th", {}, t)))), body)));
  const stored = h("div", { class: "col" });
  ctx.root.append(h("div", { class: "stack stagger" },
    h("div", { class: "card flat" }, h("div", { class: "row wrap gap-l", style: { alignItems: "flex-end" } }, seg, dayBox, monthBox, h("label", { class: "check", style: { paddingBottom: "10px" } }, incTest, "Include test-video events"), h("div", { class: "row wrap right" }, btnPrint, btnCsv))),
    h("div", { class: "card" }, h("div", { class: "card-h" }, h("h2", {}, "Summary"), summary), stats, h("div", { style: { height: "14px" } }), bars),
    tableCard, ctx.isAdmin ? h("div", { class: "card" }, h("div", { class: "card-h" }, h("h2", {}, "Saved daily reports"), h("button", { class: "btn btn-sm", id: "gen" }, icon("refresh", "sm"), "Create report for the chosen day")), stored) : null));

  const value = () => (period === "day" ? day.value : month.value);
  const stat = (label, v, cls) => { const n = h("div", { class: "v" }, "0"); animateNumber(n, v); return h("div", { class: "kpi " + cls }, h("div", { class: "k" }, label), n); };
  async function load() {
    const my = ++seq; if (!value()) return;
    clear(body).append(h("tr", {}, h("td", { colspan: 10 }, ...skeletons(3, 36))));
    try {
      const rep = await get("/api/reports/activity" + qs({ period, value: value(), include_test: incTest.checked ? "true" : "false" }));
      if (my !== seq) return; current = rep; const t = rep.totals;
      summary.textContent = `${period === "day" ? fmtDate(rep.start) : new Date(rep.start).toLocaleString("en-GB", { month: "long", year: "numeric", timeZone: getTimezone() })} · time zone ${rep.timezone}`;
      clear(stats).append(stat("All events", t.total, "info"), stat("Entries", t.entries, "ok"), stat("Exits", t.exits, "info"), stat("Matched", t.matched, "ok"), stat("Unknown", t.unknown, t.unknown ? "bad" : ""), stat("Unreadable", t.unclear, t.unclear ? "warn" : ""), stat("Different vehicles", t.unique_vehicles, ""));
      const max = Math.max(1, ...Object.values(t.by_type));
      clear(bars).append(...(Object.keys(t.by_type).length ? Object.entries(t.by_type).map(([k, n]) => h("div", { class: "bar-row" }, h("span", {}, TYPE_LABEL[k] || k), h("div", { class: "bar" }, h("i", { style: { width: Math.round((n / max) * 100) + "%" } })), h("b", { class: "mono" }, n))) : [h("p", { class: "muted small" }, "No vehicles in this period.")]));
      clear(body);
      if (!rep.rows.length) body.append(h("tr", {}, h("td", { colspan: 10 }, emptyState("file", "No events in this period"))));
      rep.rows.forEach((r) => body.append(h("tr", {}, h("td", {}, r.date), h("td", { class: "mono" }, r.time), h("td", {}, dirChip(r.direction)), h("td", {}, plateChip(r.plate, "sm")), h("td", {}, r.owner || h("span", { class: "faint" }, "Not registered")), h("td", {}, r.employee_id), h("td", {}, r.department), h("td", {}, TYPE_LABEL[r.vehicle_type] || r.vehicle_type), h("td", {}, statusChip(r.status), r.source === "test_video" ? h("span", { class: "chip warn", style: { marginLeft: "6px" } }, "test") : null), h("td", {}, r.stay))));
    } catch (e) { if (my === seq) { clear(body); toast(e.message, "bad"); } }
  }
  [day, month, incTest].forEach((i) => i.addEventListener("change", load));

  btnCsv.addEventListener("click", () => { downloadUrl("/api/reports/activity.csv" + qs({ period, value: value(), include_test: incTest.checked ? "true" : "false" })); toast("Download started", "info"); });
  btnPrint.addEventListener("click", () => {
    if (!current) return;
    let pa = document.getElementById("print-area"); if (!pa) { pa = h("div", { id: "print-area" }); document.body.append(pa); }
    const t = current.totals;
    clear(pa).append(h("h1", {}, `University Gate — ${period === "day" ? "Daily" : "Monthly"} vehicle report ${current.value}`), h("div", { class: "meta" }, `Generated ${fmtDateTime(Date.now())} · time zone ${current.timezone}${current.includes_test_events ? " · includes test-video events (marked)" : ""}`),
      h("div", { class: "totals" }, [["Events", t.total], ["Entries", t.entries], ["Exits", t.exits], ["Matched", t.matched], ["Unknown", t.unknown], ["Unreadable", t.unclear], ["Different vehicles", t.unique_vehicles]].map(([k, v]) => h("div", {}, k + ": ", h("b", {}, v)))),
      h("table", {}, h("thead", {}, h("tr", {}, ["Date", "Time", "Event", "Plate", "Owner", "Employee ID", "Department", "Vehicle", "Result", "Stay"].map((x) => h("th", {}, x)))),
        h("tbody", {}, current.rows.map((r) => h("tr", {}, [r.date, r.time, r.direction === "ENTRY" ? "Entry" : r.direction === "EXIT" ? "Exit" : "?", r.plate || "(unreadable)", r.owner || "Not registered", r.employee_id, r.department, TYPE_LABEL[r.vehicle_type] || r.vehicle_type, ({ MATCHED: "Matched", UNKNOWN: "Unknown", UNCLEAR: "Unreadable" })[r.status] + (r.source === "test_video" ? " (test)" : ""), r.stay].map((c) => h("td", {}, c)))))));
    setTimeout(() => window.print(), 60);
  });

  async function loadStored() {
    if (!ctx.isAdmin) return;
    try {
      const list = await get("/api/reports");
      clear(stored).append(...(list.length ? list.slice(0, 12).map((r) => h("div", { class: "setting-row" }, h("div", {}, h("b", {}, r.date), h("div", { class: "small muted" }, `${r.row_count} events · ${r.sent ? "emailed" : r.fail_reason || "kept for download"}`)), h("a", { class: "btn btn-sm", href: `/api/reports/${r.id}/download`, download: "" }, icon("download", "sm"), "CSV"))) : [h("p", { class: "muted small" }, "Reports are created every day at the report time set in Settings.")]));
    } catch (e) { clear(stored).append(h("p", { class: "err-text" }, e.message)); }
  }
  const gen = ctx.root.querySelector("#gen");
  if (gen) gen.addEventListener("click", async () => { setBusy(gen, true); try { await post("/api/reports/generate", { date: day.value || today }); toast("Report created", "ok"); loadStored(); } catch (e) { toast(e.message, "bad"); } finally { setBusy(gen, false); } });
  await Promise.all([load(), loadStored()]);
}
