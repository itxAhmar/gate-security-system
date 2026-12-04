# Changelog
## 3.2 (2026-12-04)
* **Ownership made explicit**: the MIT license now names Muhammad Ahmar as the copyright holder (it previously named only the GitHub handle), a new `NOTICE` file names him as the author and owner with his GitHub and LinkedIn links, the README and the app footer carry a "Built by Muhammad Ahmar" line, and the main source files carry a short copyright header. No behaviour changed — the license is still MIT, and the published commit history remains the record of first publication.
## 3.1
* **Liquid-glass sign-in page**: the University of Layyah login design (side-view Faculty of Computer and Engineering building, glowing ring, trees background, faded UL watermark, "Secure • Smart • Seamless") is now the real sign-in screen — the same page as the `gate-login-page` demo, but wired to the backend. Every function works: username/e-mail + password sign-in, show/hide password (eye icon), Remember Me, Forgot Password, Continue with Google (only when configured), Invitation Only notice, camera-monitoring notice, back to home. Building tilt + click pulse and hover/press states throughout. The logo-only boot screen and the intro are unchanged; forgot / activation / reset / forced-change screens keep their old design.
* **Remember Me**: a ticked Remember Me signs in for 30 days (sliding) instead of 12 hours — the cookie `Max-Age` and the stored session both carry the 30-day TTL; unticked sign-ins stay at 12 hours. New test `test_remember_me_gives_a_30_day_session`.
* **Sign-in page, smaller on desktop**: the login card and the building are smaller, so the "Secure • Smart • Seamless" tagline no longer slides under the login box. "Continue with Google" is always shown now; when Google is not configured on the server, clicking it says so instead of hiding the button.
* **Display & sound popover stays on top**: the popover used to sink under the content cards and the liquid-effects canvas (its z-index was trapped inside the top bar's stacking context), so it was unreadable and partly unclickable. The top bar now sits above the liquid layer, so the popover is always on top.
* **New defaults**: liquid effects Lite, dark theme, sounds off (a fresh browser starts that way; a saved choice is kept).
## 3.0
* **University of Layyah branding**: original logo from the NPRS deck, logo + detection-scan intro (skippable, ~3.5 s), landing page, sign-in / activation / reset pages following the deck's design tokens (#242424, #0C9454, #FC9414, Georgia + Arial); app colours re-skinned.
* **Invitation-based accounts**: admin invites by name, e-mail, role; branded e-mail with single-use expiring link; activation with first password; forgot-password reset; sign-in by user name or e-mail; new Users screen. Schema v3 (automatic, idempotent upgrade).
* **Google sign-in** (OpenID Connect code flow with state, nonce, PKCE): invited and activated users only, same e-mail, never creates accounts or changes roles, Google account id pinned.
* **Scrolling fixed everywhere**: root cause was an unbounded grid row in `.shell` (the content column grew to its content and was clipped by `body{overflow:hidden}`); also the sign-in screens on short screens.
* **GPU support with honest fallback** (`device.py`): CUDA / DirectML / ROCm / CoreML / TensorRT / OpenVINO via ONNX Runtime; provider read back from the live session; CPU fallback with reason; per-model timings. Removed the launchers' `CUDA_VISIBLE_DEVICES=""`, which made a GPU impossible.
* **Model management** (`model_manager.py`, `tools/models.py`): required vs optional, reuse of compatible files by tensor shape, pinned SHA-256, verified downloads, `/api/ai/status`, `/api/models/status`, Settings → AI engine card. Plate models exported by Ultralytics (Kaggle-trained) are now supported.
* Docs: GPU, models, Google OAuth, Kaggle training; `training/` scripts; `tools/benchmark_ai.py`.
## 2.0
* Built to the NPRS SRS v1.2: Guard/Admin roles, owner records with several vehicles, event pictures, corrections, guard decisions, search, daily/monthly reports, audit trail with old/new values, retention, demo data.
* New white liquid interface (light/dark), cursor effects, per-click sounds, offline fonts.
* CPU-only pipeline: YOLO11n + YOLOv9-tiny plate detector + PP-OCRv5 mobile (all ONNX Runtime).
* Kaggle/Colab notebook; 89 API tests, browser tests, real-model pipeline check.
* 29 bugs/weaknesses of the previous version fixed (see `docs/CHANGES_AND_DECISIONS.md`).
* Test-video option kept for now; **it will be removed in the next version.**
