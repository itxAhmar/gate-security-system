// Copyright (c) 2026 Muhammad Ahmar. See LICENSE.
// intro.js - stage 1 (logo) + stage 2 (detection-scan animation). CSS-only motion, about 3.3 s, skippable, honours reduced motion.
import { h } from "./ui.js";
import { LOGO } from "./brand.js";

export async function playIntro(root) {
  const img = h("img", { src: LOGO.l512, alt: "University of Layyah", decoding: "async" });
  try { await Promise.race([img.decode(), new Promise((r) => setTimeout(r, 1500))]); } catch { /* shows when ready */ }
  const skip = h("button", { class: "intro-skip", type: "button" }, "Skip");
  const el = h("div", { class: "intro", role: "img", "aria-label": "University of Layyah, Number Plate Recognition System" },
    h("div", { class: "intro-bg" }),
    h("div", { class: "intro-stage" },
      h("div", { class: "intro-frame" }, img, h("i"), h("i"), h("i"), h("i"), h("span", { class: "intro-scan" })),
      h("div", { class: "intro-title" }, "Number Plate Recognition System"),
      h("div", { class: "intro-motto" }, "University Security Gate"),
      h("div", { class: "intro-bar" }, h("b"))),
    skip);
  root.append(el);
  const reduced = matchMedia("(prefers-reduced-motion: reduce)").matches;
  return new Promise((resolve) => {
    let done = false;
    const finish = () => {
      if (done) return; done = true;
      removeEventListener("keydown", onKey); clearTimeout(t);
      el.classList.add("leaving"); setTimeout(() => { el.remove(); resolve(); }, 420);
    };
    const onKey = (e) => { if (["Escape", "Enter", " "].includes(e.key)) finish(); };
    addEventListener("keydown", onKey);
    el.addEventListener("click", finish);
    const t = setTimeout(finish, reduced ? 900 : 3500);
  });
}
