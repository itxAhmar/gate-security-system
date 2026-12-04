// Copyright (c) 2026 Muhammad Ahmar. See LICENSE.
// brand.js - the University of Layyah logo (the original PNG from the NPRS design deck) as a white tile, plus the small Google "G".
import { h } from "./ui.js";
export const LOGO = { original: "/assets/brand/ul-logo-original.png", l512: "/assets/brand/ul-logo-512.png", l256: "/assets/brand/ul-logo-256.png", l128: "/assets/brand/ul-logo-128.png" };
export function logoTile(px = 56, src = LOGO.l128) {
  const t = h("span", { class: "logo-tile", style: { width: px + "px", height: px + "px" } }, h("img", { src, alt: "University of Layyah", width: String(px), height: String(px), decoding: "async" }));
  return t;
}
export function googleG() {
  const ns = "http://www.w3.org/2000/svg", s = document.createElementNS(ns, "svg"); s.setAttribute("viewBox", "0 0 48 48"); s.setAttribute("aria-hidden", "true");
  [["#EA4335", "M24 9.5c3.5 0 6.6 1.2 9.1 3.6l6.8-6.8C35.8 2.4 30.3 0 24 0 14.6 0 6.5 5.4 2.6 13.2l7.9 6.1C12.4 13.6 17.7 9.5 24 9.5z"],
   ["#4285F4", "M46.5 24.5c0-1.6-.1-3.1-.4-4.5H24v9h12.7c-.6 3-2.3 5.5-4.8 7.2l7.6 5.9c4.4-4.1 7-10.1 7-17.6z"],
   ["#FBBC05", "M10.5 28.7c-.5-1.5-.8-3-.8-4.7s.3-3.2.8-4.7l-7.9-6.1C.9 16.4 0 20.1 0 24s.9 7.6 2.6 10.8l7.9-6.1z"],
   ["#34A853", "M24 48c6.5 0 11.9-2.1 15.9-5.8l-7.6-5.9c-2.1 1.4-4.9 2.3-8.3 2.3-6.3 0-11.6-4.1-13.5-9.8l-7.9 6.1C6.5 42.6 14.6 48 24 48z"]]
    .forEach(([f, d]) => { const p = document.createElementNS(ns, "path"); p.setAttribute("fill", f); p.setAttribute("d", d); s.append(p); });
  return s;
}
