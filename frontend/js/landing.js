// Copyright (c) 2026 Muhammad Ahmar. See LICENSE.
// landing.js - University of Layyah landing page for NPRS. Text comes from the NPRS design deck and the university's own site (ul.edu.pk).
import { h, icon } from "./ui.js";
import { logoTile } from "./brand.js";

const DEMO_SVG = `<svg viewBox="0 0 520 292" xmlns="http://www.w3.org/2000/svg" role="img" aria-label="Illustration of a gate camera view with a detected number plate">
<defs><linearGradient id="sk" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#2f3a34"/><stop offset="1" stop-color="#46514a"/></linearGradient></defs>
<rect width="520" height="292" fill="url(#sk)"/><rect y="196" width="520" height="96" fill="#3a3f3c"/>
<path d="M0 196H520" stroke="#0c9454" stroke-width="2" stroke-dasharray="10 8"/><text x="12" y="188" font-size="11" fill="#7fd6a8" font-family="Arial">GATE LINE</text>
<g><rect x="150" y="118" width="230" height="96" rx="18" fill="#c9ced1"/><path d="M178 118l26-40h118l30 40z" fill="#aab1b5"/><rect x="214" y="86" width="52" height="30" fill="#5b6a73"/><rect x="274" y="86" width="52" height="30" fill="#5b6a73"/>
<circle cx="206" cy="216" r="24" fill="#1d1d1d"/><circle cx="324" cy="216" r="24" fill="#1d1d1d"/><circle cx="206" cy="216" r="10" fill="#8d9296"/><circle cx="324" cy="216" r="10" fill="#8d9296"/>
<rect x="222" y="170" width="86" height="28" rx="4" fill="#fff" stroke="#242424" stroke-width="2"/><text x="265" y="191" text-anchor="middle" font-size="19" font-weight="700" fill="#242424" font-family="Arial Narrow,Arial">ABC-123</text></g>
<g fill="none" stroke="#0c9454" stroke-width="3"><rect x="142" y="72" width="246" height="156" rx="6"/></g><rect x="142" y="52" width="104" height="20" fill="#0c9454"/><text x="150" y="67" font-size="12" font-weight="700" fill="#fff" font-family="Arial">Car · 94%</text>
<g fill="none" stroke="#fc9414" stroke-width="3"><rect x="216" y="164" width="98" height="40" rx="4"/></g><rect x="216" y="144" width="62" height="20" fill="#fc9414"/><text x="222" y="159" font-size="12" font-weight="700" fill="#242424" font-family="Arial">Plate</text></svg>`;

function svgFrom(str) { return new DOMParser().parseFromString(str, "image/svg+xml").documentElement; }
const card = (ic, t, p) => h("div", { class: "l-card" }, icon(ic), h("h3", {}, t), h("p", {}, p));
const step = (t, p) => h("div", { class: "l-step" }, h("b", {}, t), h("span", {}, p));

export function renderLanding(root, { onSignIn }) {
  const go = (id) => (e) => { e.preventDefault(); const el = root.querySelector("#" + id); el && el.scrollIntoView({ behavior: matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth", block: "start" }); };
  const signIn = (e) => { e.preventDefault(); onSignIn(); };
  const page = h("div", { class: "pre", id: "landing", tabindex: "-1" },
    h("header", { class: "l-nav" },
      h("a", { class: "l-brand", href: "#/", "aria-label": "NPRS home" }, logoTile(46), h("div", {}, h("b", {}, "NPRS"), h("small", {}, "University of Layyah · Vehicle Access Logging"))),
      h("nav", { class: "l-links", "aria-label": "Page sections" },
        h("a", { href: "#about", onclick: go("about") }, "About"), h("a", { href: "#how", onclick: go("how") }, "How it works"), h("a", { href: "#safe", onclick: go("safe") }, "Safe by design"),
        h("a", { class: "btn-ul green", href: "#/login", onclick: signIn }, "Sign in"))),
    h("section", { class: "l-hero" },
      h("div", {},
        h("span", { class: "l-eyebrow" }, "University of Layyah · Security Gate"),
        h("h1", {}, "Know every vehicle at the ", h("em", {}, "gate"), ", automatically."),
        h("p", { class: "lead" }, "The Number Plate Recognition System reads vehicle plates from a live gate camera, checks them against the approved vehicle list, and records every entry and exit, so guards can verify vehicles quickly and accurately."),
        h("div", { class: "l-cta" }, h("a", { class: "btn-ul green", href: "#/login", onclick: signIn }, "Sign in to NPRS", icon("chev-r", "sm")), h("a", { class: "btn-ul ghost", href: "#how", onclick: go("how") }, "How it works")),
        h("div", { class: "l-facts" }, h("div", {}, h("b", {}, "Entry + Exit"), h("span", {}, "recorded with pictures")), h("div", {}, h("b", {}, "3 outcomes"), h("span", {}, "Matched · Unknown · Unreadable")), h("div", {}, h("b", {}, "Guard decides"), h("span", {}, "NPRS never opens the gate")))),
      h("div", { class: "l-demo", "aria-hidden": "false" },
        h("div", { class: "l-demo-top" }, h("i"), "Gate A · live view (illustration)"), svgFrom(DEMO_SVG),
        h("div", { class: "l-demo-row" }, h("span", { class: "plate" }, "ABC-123"), h("span", {}, "Registered vehicle"), h("span", { class: "chip" }, "✓ MATCHED")),
        h("small", {}, "Sample picture with a fictional plate, for illustration only."))),
    h("section", { class: "l-sec", id: "about" },
      h("span", { class: "l-eyebrow" }, "About the system"), h("h2", {}, "Built for the University gate"),
      h("p", { class: "sub" }, "A fast, secure and easy-to-use gate-monitoring tool. It captures vehicle images, reads Pakistani number plates where the picture quality allows, and raises an alert for unknown or unreadable plates, so people only handle the uncertain cases."),
      h("div", { class: "l-grid" },
        card("camera", "Live gate camera", "Watches the gate and finds each vehicle and its plate as it crosses the virtual gate line."),
        card("search", "Reads and matches", "Reads the plate, then checks it against approved faculty and staff vehicles."),
        card("bell", "Alerts for the guard", "Unknown or unreadable plates go to a review queue with the pictures and a note trail."),
        card("file", "Records and reports", "Entry and exit history, search, daily and monthly reports, and CSV or print export."))),
    h("section", { class: "l-sec alt", id: "how" },
      h("span", { class: "l-eyebrow" }, "How it works"), h("h2", {}, "How a vehicle moves through the system"),
      h("p", { class: "sub" }, "Nobody records a normal event by hand. The pipeline records it; people handle only uncertainty."),
      h("div", { class: "l-steps" }, step("DETECT", "The camera streams video and the system finds the vehicle."), step("CAPTURE", "The best of several frames is kept, with vehicle and plate pictures."), step("READ", "Plate text and confidence, voted across frames."),
        step("MATCH", "Compared with the approved vehicle list."), step("LOG", "Entry or exit is recorded automatically."), step("SHOW", "The guard sees the result at once, with alerts for exceptions."))),
    h("section", { class: "l-sec", id: "safe" },
      h("span", { class: "l-eyebrow" }, "Safe by design"), h("h2", {}, "People stay in charge"),
      h("div", { class: "l-grid" },
        card("shield", "Guard makes the decision", "NPRS shows the result; it never opens a gate and never approves a vehicle by itself."),
        card("users", "Roles and invitations", "Accounts are created by an administrator by invitation. Security guards and administrators see only what their role allows."),
        card("lock", "Everything is recorded", "Every correction, decision and sign-in is kept in an audit history.")),
      h("div", { class: "l-notice" }, icon("info"), h("div", {}, h("b", {}, "Notice. "), "This gate is monitored by cameras. Vehicle images and plate numbers are recorded for access control and premises security."))),
    h("section", { class: "l-sec alt", style: { textAlign: "center" } }, h("h2", {}, "Ready to start your shift?"), h("p", { class: "sub", style: { margin: "0 auto 22px" } }, "Use the account your administrator gave you by invitation."), h("a", { class: "btn-ul green", href: "#/login", onclick: signIn }, "Sign in to NPRS")),
    h("footer", { class: "l-foot" },
      h("div", {}, h("b", {}, "University of Layyah"), "Main Campus, Karor Road, Layyah", h("br"), "City Campus, Katchery Road, Layyah", h("br"), h("a", { href: "https://ul.edu.pk", target: "_blank", rel: "noopener noreferrer" }, "ul.edu.pk")),
      h("div", {}, h("b", {}, "Number Plate Recognition System"), "Vehicle Access Logging for the University security gate."),
      h("div", {}, h("b", {}, "Interface design"), "NPRS UI/UX by the Design Consortium, Department of Computer Science, University of Layyah."),
      h("div", {}, h("b", {}, "Built by Muhammad Ahmar"), "BS Artificial Intelligence, University of Layyah — © 2026 Muhammad Ahmar. Licensed under MIT.")));
  root.append(page);
  return page;
}
