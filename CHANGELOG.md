# Changelog
## 3.7.1 (2026-12-18)
* Documentation order only (no behaviour change): setup instructions in `README.md` and `docs/GPU.md` now run **Windows first, then Apple/macOS, then Linux**, since most users are on Windows. All setup content is preserved — Auto/CPU/GPU launchers, GPU provider order CUDA → DirectML → ROCm → CoreML → CPU with CPU fallback, the 36 model combinations (3 vehicle × 4 plate × 3 OCR, incl. Ultra plate tier), and the heavy accuracy path by Fouz Khan (@fouzbuilds, v3.6, wired in PR #4, Heavy/Ultra only) are unchanged, as are `LICENSE`/`NOTICE` ownership and licensing notes.
* Full test suite executed for this release (`pytest tests -q`, Python 3.12, CPU path): **126 passed, 1 failed, 7 skipped, 28 errors**. The failures are pre-existing and unrelated to v3.7/v3.7.1: the Google sign-in and e-mail invitation tests expect backend helpers (`auth._rl`) that are not part of this backend, and the bootstrap demo test depends on records/sample video not present in a fresh clone. Skips are model-file tests (models download on first run, not in the repo). Documented honestly; not fixed in this docs-only release.
## 3.7 (2026-12-18)
* CPU/GPU launchers fixed (GitHub audit Phase 2): `run.sh`/`run.bat` no longer hide GPUs and run in auto mode; new clearly named CPU-only launchers (`run-cpu.sh`/`run-cpu.bat`) and GPU launchers (`run-gpu.sh`/`run-gpu.bat`) that check and report the ONNX Runtime provider first. `setup.sh --gpu` installs `onnxruntime-gpu` instead of the CPU runtime; CPU and GPU installs are documented separately in `docs/GPU.md`.
* Honest provider reporting wired end to end: model sessions are created through `backend/device.py`, the active provider is read back from each live session, and Settings → AI engine plus the new administrator-only `GET /api/ai/status` (and `GET /api/models/status`) show requested/available/active providers and any CPU fallback reason. GPU is never claimed when the session runs on CPU. Detection pipeline and frontend look are unchanged; the heavy accuracy path by Fouz Khan (@fouzbuilds, v3.6, wired in PR #4) still runs only for Heavy/Ultra plate/OCR selections.
* Licensing documented in `docs/LICENSING.md`: this project's code is MIT, while the downloadable Ultralytics YOLO11 vehicle/plate weights are AGPL-3.0 — obligations to check before bundling, hosting or selling the system, with a per-component table.
* CI added (`.github/workflows/ci.yml`): the existing test suite runs on Linux and Windows, Python 3.11/3.12, CPU path (`UGV_DEVICE=cpu`). Real GPU hardware is not available in CI and still needs a manual check.
## 3.6 (2026-12-16)
* Heavy accuracy update by Fouz Khan (@fouzbuilds), merged from PR #2 — new `heavy-update/` folder, nothing existing overwritten: multi-frame voting + best-frame selection (`code/plate_voting.py`), plate crop enhancement before OCR (`code/plate_enhance.py`), Pakistani plate format correction + fuzzy database match (`code/plate_format.py`), plus the Ultra tier plan and low-confidence guard warning (`docs/UPDATE_PLAN.md`). The modules are ready to wire into the tracker/OCR pipeline; the Settings Light/Medium/Heavy model selection (27 combinations) is unchanged.
## 3.5 (2026-12-15)
* Frontend look restored from v3.2: University of Layyah logo landing/front page, liquid-glass login page, UL branding on landing/auth/app shell and the "Built by Muhammad Ahmar" footer. The v3.4 pipeline-fixed zip had brought back an older UI; that is fixed.
* Backend and AI pipeline unchanged from v3.4 (9 selectable AI models — vehicle/plate/OCR x Light/Medium/Heavy — and the pipeline fixes). The restored frontend is wired to the v3.4 APIs, including the AI model selection (Save / Apply / Test) in Settings.
* Google sign-in, e-mail invitations and e-mail password reset are not part of the v3.4 backend, so those buttons now show a clear "not set up on this server" message instead of failing; username/password sign-in and "Create with password" work as before.
* The liquid cursor trail / card-glow mouse animation stays removed (as in v3.4) and the Display & sound popover layout fix (opens above page cards, scrolls when tall) is preserved.
* MIT LICENSE, NOTICE and copyright headers kept/restored.
## 3.4 (2026-12-15)
* Pipeline fixes and 9 selectable AI models (vehicle/plate/OCR x Light/Medium/Heavy) with a Settings model picker.
## 3.3 (2026-12-14)
* Debugged build relabelled 3.3; MIT LICENSE/NOTICE preserved.
## 2.0
* Built to the NPRS SRS v1.2: Guard/Admin roles, owner records with several vehicles, event pictures, corrections, guard decisions, search, daily/monthly reports, audit trail with old/new values, retention, demo data.
* New white liquid interface (light/dark), cursor effects, per-click sounds, offline fonts.
* CPU-only pipeline: YOLO11n + YOLOv9-tiny plate detector + PP-OCRv5 mobile (all ONNX Runtime).
* Kaggle/Colab notebook; 89 API tests, browser tests, real-model pipeline check.
* 29 bugs/weaknesses of the previous version fixed (see `docs/CHANGES_AND_DECISIONS.md`).
* Test-video option kept for now; **it will be removed in the next version.**
