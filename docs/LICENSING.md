# Licensing: this project's code vs the AI models it downloads

This page is a plain-language summary for whoever packages, hosts or sells
this system. It is **not legal advice** — read the actual licences, and get
proper advice before any commercial or public deployment.

## The short version
- **This project's own code** (backend, frontend, launchers, docs) is
  **MIT** — see `LICENSE` and `NOTICE`. Copyright (c) 2026 Muhammad Ahmar.
  Contributor Fouz Khan ([@fouzbuilds](https://github.com/fouzbuilds)) is
  credited in `CONTRIBUTORS.md` / `NOTICE` for the heavy accuracy update.
- **Some downloadable model weights are AGPL-3.0** (Ultralytics YOLO11 and
  YOLO11 plate models). The MIT licence on this code does **not** relicense
  those weights, and downloading them on first run instead of bundling them
  does **not** remove the AGPL obligations when you deploy or distribute the
  combined system.
- No model binary is committed to this repository. Models download on first
  run / first selection into `models/` (see `docs/MODELS.md`). If you build an
  offline bundle/zip that includes the weights, you are redistributing them
  and the obligations below apply in full.

## Component by component
| Component | Used for | Licence | Source |
|---|---|---|---|
| YOLO11n / YOLO11s / YOLO11m vehicle detectors | vehicle boxes | **AGPL-3.0 (Ultralytics)** | ultralytics/assets releases |
| YOLO11s / YOLO11m / YOLO11x plate detectors (Medium/Heavy/Ultra plate tiers) | plate boxes | **AGPL-3.0** (YOLO11-based, MorseTechLab) | huggingface.co/morsetechlab/yolov11-license-plate-detection |
| YOLOv9-tiny plate detector (Light plate tier, default) | plate boxes | open-image-models project (MIT-licensed repository); check the model card before redistributing | github.com/ankandrew/open-image-models |
| PP-OCRv5 mobile recogniser (Light OCR) | plate reading | Apache-2.0 (PaddleOCR, converted by RapidOCR) | github.com/RapidAI/RapidOCR |
| FastPlateOCR CCT-XS / CCT-S v2 (Medium/Heavy OCR) | plate reading | check the upstream release licence before redistributing | github.com/ankandrew/cnn-ocr-lp |
| Outfit + Barlow Condensed fonts | interface | SIL OFL 1.1 (licences in `frontend/fonts/`) | bundled |
| University of Layyah name/logo/campus imagery | branding | belongs to the University of Layyah; not the author's property (see `NOTICE`) | bundled |

The application code itself does not include the Ultralytics or PyTorch
packages — it runs exported ONNX weights through ONNX Runtime. That does not
change the licence of the weights themselves. Weights you train yourself with
Ultralytics tooling (see `docs/TRAINING.md`) likewise inherit AGPL-3.0 unless
you hold a commercial licence.

## What AGPL-3.0 means here (summary)
If you distribute the system with AGPL weights included, or let people use it
over a network (hosted deployment), AGPL-3.0 generally requires you to:
- keep the copyright and licence notices with the weights and the system;
- offer the corresponding source code of the AGPL-covered work (and, for a
  combined/derivative work, the whole work) under AGPL-3.0 to recipients /
  network users, at no extra charge;
- license modifications under AGPL-3.0 and mark what you changed;
- not add further restrictions on recipients' AGPL rights.

Internal use inside one organisation (for example the university's own gate,
not offered to the public) is the lowest-risk case, but the moment the system
is sold, given to another institution as a bundle, or hosted for outside
users, check the obligations first. Ultralytics also offers a commercial
licence as an alternative to AGPL for its models — that is a decision for the
deployer, and it only covers the Ultralytics parts, not other components.

## Practical checklist before packaging or hosting
1. Decide which model tiers you ship. A CPU Light-only bundle still includes
   the AGPL YOLO11n vehicle weights if you bundle them.
2. Keep `LICENSE`, `NOTICE`, `CONTRIBUTORS.md` and this file in the package,
   and keep each model's source/licence note from `docs/MODELS.md`.
3. Provide the corresponding source (this repository) to recipients / network
   users, or obtain commercial licences for the AGPL parts.
4. Do not present the university's name/logo as your own branding.
5. Re-check upstream licences at packaging time — model cards and terms can
   change between releases.
