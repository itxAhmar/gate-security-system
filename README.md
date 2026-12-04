# University Gate — Number Plate Recognition System (NPRS)

**Version 3.2** · Built by **Muhammad Ahmar** — BS Artificial Intelligence student at the University of Layyah · [GitHub](https://github.com/itxAhmar) · [LinkedIn](https://www.linkedin.com/in/muhammad-ahmar-5270b3390) · Licensed under MIT (see `LICENSE`, `NOTICE`).

A security-gate assistant for a university. A camera watches the gate, the software finds each vehicle and its number
plate, reads it, checks it against the approved faculty/staff vehicles and records every **entry** and **exit** with
pictures. Guards see the result at once (matched / unknown / unreadable) and make the decision; administrators manage
records, users, reports and settings. It follows the *NPRS SRS v1.2* (see `docs/SRS_TRACEABILITY.md`).

* **Runs on any computer; uses a GPU when one is available** — ONNX Runtime on the CPU by default, with optional GPU acceleration
  (NVIDIA CUDA or any Windows DirectX-12 GPU) and an automatic, reported fallback to the CPU. No PyTorch. See `docs/GPU.md`.
* **Offline after the first run** — fonts, icons, sounds and effects are bundled; only the OCR model is downloaded once.
* **Safe by design** — the system never opens a gate and never approves a vehicle by itself.
* **University of Layyah identity** — original logo, intro animation, landing page and sign-in page designed from the NPRS UI/UX deck;
  the working screens keep the liquid interface (cursor effects, click sounds, light/dark) in the university colours.
* **Accounts by invitation** — administrators invite people by e-mail; each person activates and chooses a password; optional
  “Continue with Google” for invited people only (`docs/GOOGLE_OAUTH.md`).

---

## 1. Quick start on Linux with VS Code

```bash
sudo apt install python3 python3-venv python3-pip        # only if missing
unzip university-gate-software-cpu-pipeline.zip && cd ugv
code .                                                    # open the folder in VS Code
```
In the VS Code terminal:
```bash
./setup.sh        # once: creates .venv, installs the packages, downloads the missing required AI models (internet needed)
                  # NVIDIA GPU? use  ./setup.sh --gpu   (see docs/GPU.md)
./run.sh          # starts the server
```
Open **http://localhost:8000**. First sign-in: **admin / admin123** — you must choose your own password immediately.
In VS Code you can also press **F5** (“University Gate (CPU)”) or use *Terminal → Run Task*.
First start: the university logo intro plays (press any key to skip), then the landing page; **Sign in** opens the login page.

Windows: double-click `run.bat`. Manual install on any OS:
```bash
pip install -r requirements.txt && pip install --no-deps rapidocr && python backend/main.py
```

## 2. Try it on Kaggle or Google Colab (no installation)
1. Open `notebooks/University_Gate_Kaggle_Colab.ipynb` in Colab (File → Upload notebook) or Kaggle (Create → Import notebook).
2. Upload `university-gate-software-cpu-pipeline.zip` (Colab: the cell asks for it; Kaggle: add it as a *Dataset*, and switch **Internet → On**).
3. Run the cells from top to bottom. The last cell prints a link; open it, sign in, press **Settings → Load demo data**,
   then use the sample video (`samples/gate_test.mp4`) under *Settings → Test video → “a video file already on the server”*.

A cloud notebook cannot reach a camera inside the campus network, which is why the test video exists. The notebook uses
the CPU only (no GPU needed). Everything is explained inside the notebook.

## 2b. Accounts, invitations and Google sign-in
1. Sign in as the first administrator (`admin` / `admin123`, then choose your own password). Put the real address in `ugv.env`: `UGV_PUBLIC_URL=http://localhost:8000` (or your domain).
2. **Users → Invite user**: enter the person's name, e-mail and role (Security guard or Administrator). They receive a University of Layyah e-mail with a
   single-use link (valid 72 hours by default). Without SMTP configured the link is shown to you so you can hand it over yourself.
   SMTP = **Settings → Daily e-mail report** or `UGV_SMTP_*` in `ugv.env`.
3. The person opens the link, confirms their e-mail address and chooses a password; the account becomes active and they are signed in. The link works once; resending an invitation cancels the older link.
4. Sign-in works with **user name or e-mail + password**, or **Continue with Google** (shown only when `GOOGLE_CLIENT_ID/SECRET` are set; setup in `docs/GOOGLE_OAUTH.md`).
   Google can only sign in people who were invited and activated, with the same e-mail, and never creates accounts or changes roles.
5. **Forgot password?** on the sign-in page e-mails a one-hour reset link (same answer whether or not the address exists). Administrators can still reset a password by hand (the person must then choose a new one).
6. Existing accounts keep working. To let an existing user use Google or reset links, set their e-mail with **Users → E-mail**. The old “create with temporary password” way is still available for people without e-mail.

## 2c. GPU, models and training
* **GPU**: `UGV_DEVICE=auto` (default) uses a GPU only if ONNX Runtime can start one, otherwise the CPU. **Settings → AI engine** shows the provider each model really runs on. `docs/GPU.md`.
* **Models**: three are required (vehicle, plate, OCR); optional ones are never downloaded automatically. Existing compatible files are reused, downloads are hash-verified. `python tools/models.py status`, `docs/MODELS.md`.
* **Training** your own plate model on Kaggle (dataset layout, training script, ONNX export, verify and install): `docs/TRAINING.md`. Training is not part of the running application.

## 3. Who can do what
| | Security guard | Administrator |
|---|---|---|
| Live gate screen, alerts, events, search, daily/monthly reports | ✔ | ✔ |
| Correct plate text / vehicle type | ✔ (if allowed in Settings) | ✔ |
| Record Allow / Refer / Refuse | ✔ | ✔ |
| Owners & vehicles (add, edit, deactivate, delete, photos) | – | ✔ |
| Users, settings, retention, backup, audit history, demo data | – | ✔ |
| Contact numbers | hidden | ✔ |

## 4. The screens
* **Live gate** — live picture with the gate line, the latest vehicle with a big verdict (green *Matched*, red *Unknown*, amber *Unreadable*), owner details, pictures, correction and decision buttons, **Entries** and **Exits** side by side, vehicles inside, what needs attention. A red banner appears if the camera or database fails.
* **Alerts** — the review queue for unknown/unreadable vehicles (Active → Investigating → Acknowledged → Cleared, with notes).
* **Events** — full history with filters, pictures and a detail drawer; administrators can export CSV.
* **Search** — by full/partial plate, owner name, employee ID or department.
* **Reports** — daily or monthly totals and rows; **Print / Save as PDF** and **CSV (Excel)**.
* **Owners & vehicles**, **Users**, **Audit history**, **Settings** (administrators), **Overview** with a “ready for live use?” checklist.

Click the speaker icon (top right) for **Display & sound**: sounds on/off, volume, hover ticks, liquid effects *Full / Lite / Off*, white or dark theme.

## 5. How recognition works
```
camera frame  (every Nth frame only: PROCESS_EVERY_N_FRAMES, default 5)
  └─ YOLO11n (nano, ONNX, CPU) ......... car / motorcycle / bus / truck
       └─ vehicle crop
            └─ YOLOv9-tiny plate detector (ONNX) .... plate, only inside the vehicle crop
                 └─ best-picture selection (sharp, large, contrasty) — at most 3 OCR runs per vehicle
                      └─ en_PP-OCRv5_mobile_rec (ONNX) reads the plate crop
                           └─ clean-up + vote across frames → plate → match → event + pictures + alert if needed
```
* Plate text is normalised: `LEA-4521`, `ABC-123`, `A-123`, `LEA-21-1234` (look-alike letters/digits repaired by position).
* A vehicle is recorded when it **crosses the gate line**; the **direction of travel** decides *entry* or *exit*
  (Settings → direction). The same plate is ignored again for 45 s in the same direction.
* If a model cannot load the app keeps running: no vehicle model → no detections; no plate model → a simple OpenCV finder is used; no OCR → vehicles are tracked and plates show as unreadable.

### Accuracy (please read)
The models are general-purpose, not trained on Pakistani plates. Clear, close, well-lit plates are read well; small,
distant, blurred, dirty or strongly tilted plates may be **unreadable**, and those always go to a person. For good
results mount the camera so the plate is **at least ~120 px wide** where the vehicle crosses the line, avoid strong
backlight, and test with your own video. Misreads can be corrected by the guard; corrections are audited.

## 6. Configuration
Environment variables (or a `ugv.env` file next to `run.sh` — copy `ugv.env.example`):

| Setting | Default | Meaning |
|---|---|---|
| `PROCESS_EVERY_N_FRAMES` | 5 | AI looks at 1 of every N camera frames (lower = more accurate, more CPU) |
| `VEHICLE_MODEL` / `PLATE_MODEL` / `OCR_MODEL` | yolo11n.onnx / yolo-v9-t-384-… / en_PP-OCRv5_mobile_rec | model files / names (in `models/`) |
| `VEHICLE_IMGSZ` | 416 | detector input size (320 = faster, 640 = sees smaller/farther vehicles) |
| `CONFIDENCE_THRESHOLD`, `PLATE_CONFIDENCE_THRESHOLD`, `OCR_CONFIDENCE_THRESHOLD` | 0.40 / 0.40 / 0.55 | minimum confidences |
| `VEHICLE_CLASSES` | car,motorcycle,bus,truck | which classes count |
| `UGV_CPU_THREADS` | auto (max 4) | CPU threads for the AI |
| `UGV_TIMEZONE` | Asia/Karachi | where a “day” starts (also in Settings) |
| `UGV_HOST`, `UGV_PORT` | 0.0.0.0, 8000 | server address (use `127.0.0.1` if only this PC needs it) |
| `UGV_DATA_DIR` | `./data` | database, pictures, photos |
| `UGV_MAX_UPLOAD_MB` | 300 | largest test video upload |
| `UGV_OCR_MODEL_PATH` | – | use an OCR `.onnx` file you copied by hand (fully offline PCs) |
| `UGV_DEVICE`, `UGV_GPU_ID` | auto, 0 | `auto` / `cpu` / `cuda` / `directml` / … (see `docs/GPU.md`) |
| `UGV_AUTO_DOWNLOAD_MODELS` | 1 | download missing **required** models on start-up (verified) |
| `UGV_PUBLIC_URL` | – | address users open; used in invitation links and Google redirect |
| `UGV_INVITE_HOURS`, `UGV_RESET_MINUTES` | 72, 60 | how long invitation / reset links work |
| `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET`, `GOOGLE_REDIRECT_URI` | – | Google sign-in (`docs/GOOGLE_OAUTH.md`); keep secrets only in `ugv.env` |
| `UGV_SMTP_HOST/PORT/USER/PASS/FROM` | – | e-mail for invitations and resets (Settings page values win) |

Everything else (camera link, gate line, direction, duplicate window, retention, e-mail, permissions) is in **Settings**.

## 7. Data, backup and privacy
* All data lives in the `data/` folder: `gate.db` (SQLite), `event_images/`, `photos/`. **Copy that folder for a complete backup**; Settings → *Download backup* saves the database part as one JSON file (no mail password inside).
* Retention is **off by default** (keep everything). The university decides the period; set it in Settings → Retention.
* Use only fictional data until the university approves real records (SRS 1.1). *Settings → Demo data* loads ~14 fictional vehicles and removes them again (with every test-video event) before live use.
* Passwords are stored as PBKDF2 hashes; sessions are hashed too. Forgot the password? Stop the server and run `python3 reset_password.py` (sets `admin` back to `admin123`; no data lost).

## 8. Tests
```bash
.venv/bin/pip install pytest httpx psutil
.venv/bin/python -m pytest tests -q                       # automatic checks of the API, rules, invitations, Google flow, security, device and model management
.venv/bin/python test_ocr.py [car_photo.jpg]              # AI self-test (vehicle → plate → OCR with timings)
.venv/bin/python tests/run_pipeline_check.py samples/gate_test.mp4   # real models end to end
```
Browser tests (`tests/ui/*.mjs`, run with `BT=/some/folder tests/ui/run_ui.sh t_interact.mjs seed` after `npm i puppeteer-core @sparticuz/chromium` in that folder) cover sign-in, every screen, forms, roles,
hostile text (no script injection), sounds, cursor effects, dark theme and phone width.

## 9. Troubleshooting
| Problem | Fix |
|---|---|
| Log says `OCR model could NOT be loaded` | internet is needed once: run `.venv/bin/python download_models.py` |
| Settings → AI engine says CPU but I have a GPU | read the reason shown there and `docs/GPU.md` |
| Google button missing | `GOOGLE_CLIENT_ID/SECRET` not set (`docs/GOOGLE_OAUTH.md`) |
| Invitation e-mail not received | SMTP not configured (the link is shown to the administrator), or check spam; resend from Users |
| Screen did not scroll (older version) | fixed: the layout grid row was unbounded; update `css/app.css` |
| Everything is “Unreadable” | camera too far/dark; raise `VEHICLE_IMGSZ` to 640; lower `OCR_CONFIDENCE_THRESHOLD` to 0.45; test with `test_ocr.py photo.jpg` |
| PC is slow | `PROCESS_EVERY_N_FRAMES=8`, `VEHICLE_IMGSZ=320`, `UGV_CPU_THREADS=2`, effects *Lite/Off* |
| Days start at the wrong hour | Settings → Time zone (default Asia/Karachi) |
| Live picture does not move behind some networks/tunnels | the screen switches to still pictures automatically |
| Locked out after wrong passwords | wait 5 minutes, or restart the server |
| Camera link | `rtsp://user:password@camera-ip:554/stream1` — try it in VLC first |

## 10. Project layout
```
backend/   main.py (API + workers)  database.py  auth.py  google_oauth.py  mailer.py  plates.py  timeutil.py  config.py
           detector.py  ai_models.py  device.py  model_manager.py  plate_locator.py  ocr_engine.py  camera.py  tracker.py
frontend/  index.html  css/ (app, brand)  js/ (main, intro, landing, auth, brand, sfx, fx, ui, api, views/*)  assets/brand/ (logo)  fonts/ (OFL)
models/    yolo11n.onnx  yolo-v9-t-384-license-plates-end2end.onnx   (+ the OCR model after setup)
tests/     test_*.py  run_pipeline_check.py  ui/*.mjs        docs/  notebooks/  samples/
tools/     models.py (model manager)  benchmark_ai.py        training/  (optional Kaggle training scripts)
```
The University of Layyah logo is the original image taken from the NPRS design deck (`frontend/assets/brand/ul-logo-original.png`) and is used unaltered (only resized copies exist). Licences: Outfit and Barlow Condensed fonts (SIL OFL, in `frontend/fonts/`), YOLO11n (Ultralytics, AGPL-3.0), the plate detector from the *open-image-models* project, PP-OCRv5 (Apache-2.0). Check the licence terms before any commercial or public deployment.
