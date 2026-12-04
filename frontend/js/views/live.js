// Copyright (c) 2026 Muhammad Ahmar. See LICENSE.
// live.js - the guard's main screen: live picture, the latest vehicle with its verdict, entries and exits side by side,
// vehicles inside, and what needs attention. Entry and exit are clearly separated (SRS NFR-08).
import { get } from "../api.js";
import { h, icon, clear, append, plateChip, statusChip, dirChip, sourceChip, fmtTime, fmtTimeShort, relTime, fmtDuration, animateNumber, emptyState, imgWithFallback, TYPE_LABEL, typeIcon, lightbox, alertStatusChip } from "../ui.js";
import { verdictBox, ownerBlock, pictures, correctDialog, decisionBar, openEventDrawer, picUrl } from "./shared.js";

export default async function mount(ctx) {
  ctx.setHeader("Live gate", "Watch the gate and check every vehicle");
  const root = ctx.root;
  let pinned = null, lastSig = "", failures = 0, snapTimer = 0, streamOn = false;
  const seen = { entry: new Set(), exit: new Set(), inside: new Set(), attn: new Set() };

  // ---------- video ----------
  const img = h("img", { alt: "Live gate camera", decoding: "async" });
  const camChip = h("span", { class: "chip" }, h("span", { class: "dot" }), h("span", { class: "lbl" }, "Connecting"));
  const srcChip = h("span", { class: "chip warn hide" }, icon("film"), "TEST VIDEO");
  const liveDot = h("span", { class: "chip" }, h("span", { class: "live-dot" }), "LIVE");
  const badges = h("div", { class: "badges" }, liveDot, srcChip);
  const camText = h("span", { class: "small muted grow" }, "");
  const aiChip = h("span", { class: "chip" }, "AI starting");
  const frame = h("div", { class: "video-frame" }, img, badges);
  const videoCard = h("div", { class: "card video-card" }, frame, h("div", { class: "video-bar" }, camChip, camText, aiChip));

  function startStream() {
    stopStream(); streamOn = true;
    img.onerror = () => {
      failures++;
      if (failures >= 3) { useSnapshots(); return; }
      setTimeout(() => streamOn && (img.src = "/video_feed?t=" + Date.now()), 1200 * failures);
    };
    img.onload = () => { failures = 0; };
    img.src = "/video_feed?t=" + Date.now();
  }
  function useSnapshots() {                                   // some networks buffer the live stream: fall back to still pictures
    img.onerror = null; img.onload = null;
    const tick = () => { if (streamOn && !document.hidden) img.src = "/api/snapshot?t=" + Date.now(); };
    clearInterval(snapTimer); snapTimer = setInterval(tick, 900); tick();
  }
  function stopStream() { streamOn = false; clearInterval(snapTimer); img.onerror = null; img.onload = null; img.removeAttribute("src"); }
  ctx.on(document, "visibilitychange", () => { if (document.hidden) stopStream(); else startStream(); });
  ctx.later(stopStream);                                     // closing the picture lets the server stop encoding

  // ---------- kpis ----------
  const kv = (cls, ic, label) => { const v = h("div", { class: "v" }, "0"); return { v, el: h("div", { class: "kpi " + cls }, h("div", { class: "k" }, icon(ic, "sm"), label), v) }; };
  const kInside = kv("info", "car", "Inside now"), kIn = kv("ok", "in", "Entries today"), kOut = kv("info", "out", "Exits today"), kAlert = kv("", "bell", "Open alerts");
  const kpis = h("div", { class: "kpis" }, kInside.el, kIn.el, kOut.el, kAlert.el);

  // ---------- entries / exits ----------
  const inList = h("div", { class: "io-list" }), outList = h("div", { class: "io-list" });
  const inCount = h("span", { class: "chip ok" }, "0"), outCount = h("span", { class: "chip info" }, "0");
  const io = h("div", { class: "io-grid" },
    h("div", { class: "card io-col" }, h("h3", {}, icon("in"), "Entries", inCount), inList),
    h("div", { class: "card io-col" }, h("h3", {}, icon("out"), "Exits", outCount), outList));

  // ---------- right column ----------
  const latestCard = h("div", { class: "card" });
  const attnList = h("div", { class: "attn" }), attnCard = h("div", { class: "card" }, h("div", { class: "card-h" }, h("h3", {}, "Needs attention"), h("a", { href: "#/alerts", class: "small" }, "Open alerts")), attnList);
  const insideList = h("div", { class: "inside-list" }), insideCard = h("div", { class: "card" }, h("div", { class: "card-h" }, h("h3", {}, "Vehicles inside"), h("span", { class: "chip", id: "inside-chip" }, "0")), insideList);
  const banners = h("div", { class: "stack", style: { gap: "10px" } });
  root.append(h("div", { class: "stack stagger" }, banners,
    h("div", { class: "live-grid" }, h("div", { class: "stack" }, videoCard, kpis, io), h("div", { class: "stack" }, latestCard, attnCard, insideCard))));

  // ---------- renderers ----------
  function eventItem(e, cls) {
    const who = e.status === "MATCHED" ? e.owner : e.status === "UNKNOWN" ? "Unknown vehicle" : "Unreadable plate";
    const it = h("div", { class: `io-item ${cls}${pinned === e.id ? " sel" : ""}`, role: "button", tabindex: "0", dataset: { id: e.id } },
      h("span", { class: "bar-dir" }), plateChip(e.plate, "sm"),
      h("div", { class: "who" }, h("b", {}, who || "—"), h("small", {}, `${TYPE_LABEL[e.vehicle_type] || e.vehicle_type || ""} · ${fmtTimeShort(e.ts)}`)),
      e.status === "MATCHED" ? h("span", { class: "chip ok" }, icon("check")) : e.status === "UNKNOWN" ? h("span", { class: "chip bad" }, icon("alert")) : h("span", { class: "chip warn" }, icon("eye-off")));
    const open = () => { pinned = e.id; refreshLatest(true); markSelected(); };
    it.addEventListener("click", open); it.addEventListener("keydown", (k) => { if (k.key === "Enter" || k.key === " ") { k.preventDefault(); open(); } });
    return it;
  }
  function markSelected() { root.querySelectorAll(".io-item").forEach((x) => x.classList.toggle("sel", Number(x.dataset.id) === pinned)); }
  function fillList(box, items, set, make, emptyMsg) {
    const frag = document.createDocumentFragment(); const ids = new Set();
    items.forEach((e) => { const el = make(e); if (set.has(e.id)) el.style.animation = "none"; ids.add(e.id); frag.append(el); });
    set.clear(); ids.forEach((i) => set.add(i));
    clear(box).append(items.length ? frag : h("div", { class: "empty small" }, emptyMsg));
  }

  let current = null;
  function refreshLatest(force) {
    const d = ctx.S.dash; if (!d) return;
    let e = pinned ? (d.recent_events.find((x) => x.id === pinned) || null) : d.latest_event;
    if (pinned && !e) { try { get(`/api/events/${pinned}`).then((x) => { renderLatest(x); }); } catch { /* ignore */ } return; }
    renderLatest(e, force);
  }
  function renderLatest(e, force) {
    const sig = e ? `${e.id}|${e.status}|${e.plate}|${e.vehicle_type}|${e.decision}|${e.corrected}|${e.has_image}|${pinned}` : "none";
    if (!force && sig === lastSig) return; lastSig = sig; current = e;
    clear(latestCard);
    const head = h("div", { class: "card-h" }, h("h2", {}, pinned ? "Selected vehicle" : "Latest vehicle"));
    if (pinned) { const b = h("button", { class: "btn btn-sm" }, icon("refresh", "sm"), "Show newest"); b.addEventListener("click", () => { pinned = null; markSelected(); refreshLatest(true); }); head.append(b); }
    latestCard.append(head);
    if (!e) { latestCard.append(verdictBox(null), emptyState("car", "No vehicles yet today")); return; }
    const reload = async () => { await ctx.refreshDash(); refreshLatest(true); };
    append(latestCard, [verdictBox(e.status),
      pictures(e),
      h("div", { class: "plate-row" }, plateChip(e.plate, "lg"), dirChip(e.direction), sourceChip(e.source)),
      h("dl", { class: "kv", style: { marginBottom: "12px" } },
        h("dt", {}, "Time"), h("dd", {}, `${fmtTime(e.ts)} · ${relTime(e.ts)}`),
        h("dt", {}, "Vehicle"), h("dd", {}, TYPE_LABEL[e.vehicle_type] || e.vehicle_type || "—"),
        e.status !== "UNCLEAR" && e.confidence != null ? [h("dt", {}, "Read confidence"), h("dd", {}, Math.round(e.confidence * 100) + "%")] : null,
        e.corrected ? [h("dt", {}, "Corrected"), h("dd", {}, `read as ${e.original_plate && e.original_plate !== "-" ? e.original_plate : "unreadable"}`)] : null),
      ownerBlock(e),
      h("div", { class: "row wrap", style: { margin: "14px 0" } },
        h("button", { class: "btn", onclick: () => correctDialog(ctx, e, reload) }, icon("edit", "sm"), "Correct plate / type"),
        h("button", { class: "btn btn-ghost", onclick: () => openEventDrawer(ctx, e.id, reload) }, icon("info", "sm"), "Details")),
      decisionBar(ctx, e, reload)]);
  }

  function render() {
    const d = ctx.S.dash; if (!d) return;
    animateNumber(kInside.v, d.inside_count); animateNumber(kIn.v, d.entries_today); animateNumber(kOut.v, d.exits_today); animateNumber(kAlert.v, d.open_alerts_count);
    kAlert.el.className = "kpi " + (d.open_alerts_count ? "bad" : "ok");
    // camera + AI status (SRS 4.3 iv: a failed camera must be obvious)
    const st = d.camera_status, test = d.camera_source === "test_video";
    const map = { live: ["ok pulse", "Camera live"], fallback: ["warn", "Test video playing"], connecting: ["warn", "Connecting…"], reconnecting: ["warn", "Camera not answering"], error: ["bad", "Camera error"], idle: ["", "No camera set"] }[st] || ["", st];
    camChip.className = "chip " + map[0]; camChip.lastChild.textContent = map[1]; camText.textContent = d.camera_detail || "";
    srcChip.classList.toggle("hide", !test); liveDot.classList.toggle("hide", st !== "live");
    aiChip.className = "chip " + (d.detector_ready ? (d.detector_error ? "warn" : "ok") : "warn"); aiChip.textContent = d.detector_ready ? (d.detector_error ? "AI partly ready" : "AI ready") : "AI starting…";
    aiChip.title = d.detector_error || "";
    clear(banners);
    if (d.system_error) banners.append(h("div", { class: "banner bad", role: "alert" }, icon("alert"), h("span", {}, h("b", {}, "Database problem. "), d.system_error + " Events may not be saved until this is fixed.")));
    if (st === "error" || st === "reconnecting") banners.append(h("div", { class: "banner bad", role: "alert" }, icon("camera"), h("span", {}, h("b", {}, "Camera problem. "), "No new vehicles are being recorded. Check the camera, then check vehicles by eye.")));
    if (test) banners.append(h("div", { class: "banner warn" }, icon("film"), h("span", {}, h("b", {}, "Test video mode. "), "Events from the test video are marked and can be removed with Settings → Demo data.")));
    if (d.detector_error && d.detector_ready) banners.append(h("div", { class: "banner warn" }, icon("alert"), h("span", {}, h("b", {}, "Recognition limited. "), d.detector_error)));
    const ev = d.recent_events;
    const entries = ev.filter((e) => e.direction === "ENTRY").slice(0, 8), exits = ev.filter((e) => e.direction === "EXIT").slice(0, 8);
    inCount.textContent = d.entries_today; outCount.textContent = d.exits_today;
    fillList(inList, entries, seen.entry, (e) => eventItem(e, "entry"), "No entries yet");
    fillList(outList, exits, seen.exit, (e) => eventItem(e, "exit"), "No exits yet");
    fillList(attnList, d.open_alerts.slice(0, 6), seen.attn, (a) => {
      const it = h("div", { class: "attn-item" + (a.severity === "a" ? " warn" : ""), role: "button", tabindex: "0" },
        a.event_id ? imgWithFallback(`/api/evidence/${a.id}`, "Evidence", "thumb-img") : null,
        h("div", { class: "grow" }, h("b", {}, a.type), h("div", { class: "small" }, a.plate && a.plate !== "-" ? a.plate : "Plate not read", " · ", relTime(a.ts)), alertStatusChip(a.status)));
      it.addEventListener("click", () => a.event_id ? openEventDrawer(ctx, a.event_id, ctx.refreshDash) : (location.hash = "#/alerts"));
      return it;
    }, "Nothing needs attention");
    fillList(insideList, d.inside, seen.inside, (v) => h("div", { class: "io-item entry", style: { cursor: "default" } }, h("span", { class: "bar-dir" }), plateChip(v.plate, "sm"),
      h("div", { class: "who" }, h("b", {}, v.owner || v.full_name || "—"), h("small", {}, `${TYPE_LABEL[v.type] || v.type} · inside ${fmtDuration(Date.now() - v.since)}`))), "No registered vehicles inside");
    document.getElementById("inside-chip").textContent = d.inside_count;
    refreshLatest(false);
  }

  ctx.on(ctx.bus, "dash", render);
  ctx.every(30000, () => { lastSig = ""; render(); });         // keeps "x min ago" fresh
  startStream();
  await ctx.refreshDash(); render();
}
