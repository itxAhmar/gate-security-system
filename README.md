# University Gate — Number Plate Recognition System (NPRS)

**Version 3.7.3** · Built by **Muhammad Ahmar** — BS Artificial Intelligence student at the University of Layyah · [GitHub](https://github.com/itxAhmar) · [LinkedIn](https://www.linkedin.com/in/muhammad-ahmar-5270b3390) · Licensed under MIT (see `LICENSE`, `NOTICE`; model-weight licences, including AGPL-3.0 Ultralytics weights, are summarised in `docs/LICENSING.md`).

[![CI](https://github.com/itxAhmar/gate-security-system/actions/workflows/ci.yml/badge.svg)](https://github.com/itxAhmar/gate-security-system/actions/workflows/ci.yml) [![DOI](https://zenodo.org/badge/DOI/10.5281/zenodo.25895247.svg)](https://doi.org/10.5281/zenodo.25895247)

![Gate Security System demo — live vehicle and plate detection at the university gate](docs/demo.gif)

*Live detection at the university gate: vehicles and number plates detected in real time, entry and exit recorded automatically.*


A security-gate assistant for a university. A camera watches the gate, the software finds each vehicle and its number
plate, reads it, checks it against the approved faculty/staff vehicles and records every **entry** and **exit** with
pictures. Guards see the result at once (matched / unknown / unreadable) and make the decision; administrators manage
records, users, reports and settings. It follows the *NPRS SRS v1.2* (see `docs/SRS_TRACEABILITY.md`).

* **GPU when available, CPU always** — ONNX Runtime uses CUDA (NVIDIA), DirectML (Windows), ROCm (AMD on Linux) or CoreML (Apple Silicon GPU / Neural Engine) automatically when present, and falls back to an ordinary CPU when there is no GPU. Runs on **Windows, macOS and Linux**. No PyTorch needed.
* **Offline after the first run** — fonts, icons, sounds and effects are bundled; models download once on the first run (or place them in `models/` by hand).
* **ENTRY / EXIT events** — a vehicle crossing the gate line is recorded with direction, pictures and stay time. A registered plate is **MATCHED** with no error alert; an unregistered plate is **UNKNOWN** and an unreadable plate is **UNCLEAR**, both raising an alert for the guard, who records **Allow / Refer / Refuse**. Repeated-entry or exit-without-entry raises an Entry/Exit Mismatch alert.
* **Optional daily e-mail report** — set it up in Settings (mail server, port, username, app password, sender and recipients); without it, reports are still created every day and downloadable in Reports.
* **Safe by design** — the system never opens a gate and never approves a vehicle by itself.
* **White “liquid” interface** with click effects and a different click sound for each kind of click
  (can be turned down or off for slow computers, light or dark theme). No mouse-following water trail.

---

## 1. Quick start

### 1.1 Windows

1. Install **Python 3.10 or newer** from [python.org](https://www.python.org/downloads/) and tick **“Add python.exe to PATH”** during installation.
2. Unzip the project and open the folder.
3. Double-click **`run.bat`** — the only Windows launcher. It auto-detects GPU/CPU (GPU provider when it really loads, otherwise CPU), and on the first run it installs the packages and downloads **all models by itself** — Vehicle/Plate/OCR Light, Medium and Heavy, plus the Plate Ultra model and OCR config files (internet needed once; files already in `models/` are not downloaded again), then starts the server. Force CPU any time with `set UGV_DEVICE=cpu` before `run.bat`.
4. Open **http://localhost:8000**. First sign-in: **admin / admin123** — you must choose your own password immediately.

Manual install on Windows (PowerShell or Command Prompt, inside the project folder):
```powershell
py -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
pip install --no-deps rapidocr
python download_models.py   # downloads ALL models automatically (Light to Ultra)
python backend\main.py
```
If model downloading fails or times out on a PC (for example an SSL certificate error, or `WinError 10060` when the network/firewall blocks GitHub or ModelScope), do not keep retrying blindly: either fix the internet/firewall and run `python download_models.py` again, or use the manual fallback — download the model files (or a models pack) on another computer/phone and copy them into the `models/` folder inside the project, keeping the exact filenames:

```
models/yolo11n.onnx
models/yolo-v9-t-384-license-plates-end2end.onnx
models/en_PP-OCRv5_rec_mobile.onnx
```

Then run `python download_models.py` again — it will report the models ready and download nothing, because the system always uses model files that are already in `models/`. The same manual fallback works for the Medium/Heavy/Ultra files listed in section 11.

### 1.2 macOS (Apple)

1. Install **Python 3.10 or newer** from [python.org](https://www.python.org/downloads/macos/) or with Homebrew: `brew install python`
2. Unzip the project, open **Terminal** in the folder, and run:
```bash
bash setup.sh     # once, CPU install: creates .venv, installs the packages, downloads the models (internet needed once)
bash run.sh       # the only launcher: auto GPU/CPU (incl. CoreML on Apple Silicon); force CPU: UGV_DEVICE=cpu bash run.sh
```
3. Open **http://localhost:8000**. First sign-in: **admin / admin123** — you must choose your own password immediately.

On **Apple Silicon** (M1/M2/M3/M4) the AI engine uses the GPU / Neural Engine through **CoreML** automatically,
with CPU fallback if CoreML is unavailable. Intel Macs run on CPU. Details: `docs/GPU.md`.

### 1.3 Linux

```bash
sudo apt install python3 python3-venv python3-pip        # only if missing
unzip university-gate-software-cpu-pipeline.zip && cd ugv
./setup.sh        # once, CPU install: creates .venv, installs the packages, downloads the models (internet needed once)
./run.sh          # the only launcher: auto GPU-if-available, else CPU; force CPU: UGV_DEVICE=cpu ./run.sh
```
Open **http://localhost:8000**. First sign-in: **admin / admin123** — you must choose your own password immediately.
With VS Code you can also open the folder (`code .`) and press **F5** or use *Terminal → Run Task*.
If `./setup.sh` says permission denied (non-apt distributions), run `bash setup.sh` and then `bash run.sh`.

## 2. Try it on Kaggle or Google Colab (no installation)
1. Open `notebooks/University_Gate_Kaggle_Colab.ipynb` in Colab (File → Upload notebook) or Kaggle (Create → Import notebook).
2. Upload `university-gate-software-cpu-pipeline.zip` (Colab: the cell asks for it; Kaggle: add it as a *Dataset*, and switch **Internet → On**).
3. Run the cells from top to bottom. The last cell prints a link; open it, sign in, press **Settings → Load demo data**,
   then use the sample video (`samples/gate_test.mp4`) under *Settings → Test video → “a video file already on the server”*.

A cloud notebook cannot reach a camera inside the campus network, which is why the test video exists. The notebook uses
the GPU when the session provides one and falls back to CPU otherwise. Everything is explained inside the notebook.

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

Everything else (camera link, gate line, direction, duplicate window, retention, e-mail, permissions) is in **Settings**.

## 7. Data, backup and privacy
* All data lives in the `data/` folder: `gate.db` (SQLite), `event_images/`, `photos/`. **Copy that folder for a complete backup**; Settings → *Download backup* saves the database part as one JSON file (no mail password inside).
* Retention is **off by default** (keep everything). The university decides the period; set it in Settings → Retention.
* Use only fictional data until the university approves real records (SRS 1.1). *Settings → Demo data* loads ~14 fictional vehicles and removes them again (with every test-video event) before live use.
* Passwords are stored as PBKDF2 hashes; sessions are hashed too. Forgot the password? Stop the server and run `python3 reset_password.py` (sets `admin` back to `admin123`; no data lost).

## 8. Tests
```bash
.venv/bin/pip install pytest httpx psutil
.venv/bin/python -m pytest tests -q                       # 156 passed, 7 skipped (model-file tests) — API, rules, security, event/alert flow
.venv/bin/python test_ocr.py [car_photo.jpg]              # AI self-test (vehicle → plate → OCR with timings)
.venv/bin/python tests/run_pipeline_check.py samples/gate_test.mp4   # real models end to end
```
Browser tests (`tests/ui/*.mjs`, run with `BT=/some/folder tests/ui/run_ui.sh t_interact.mjs seed` after `npm i puppeteer-core @sparticuz/chromium` in that folder) cover sign-in, every screen, forms, roles,
hostile text (no script injection), sounds, cursor effects, dark theme and phone width.

## 9. Troubleshooting
| Problem | Fix |
|---|---|
| Models fail to download / time out (`WinError 10060`, SSL error) | the network/firewall is blocking GitHub/ModelScope: fix the internet and run `python download_models.py` again, or copy the model files into `models/` by hand with the exact filenames in section 1.1 (manual models-pack fallback), then re-run `python download_models.py` |
| Log says `OCR model could NOT be loaded` | internet is needed once: run `.venv/bin/python download_models.py`, or place `en_PP-OCRv5_rec_mobile.onnx` in `models/` by hand |
| Everything is “Unreadable” | camera too far/dark; raise `VEHICLE_IMGSZ` to 640; lower `OCR_CONFIDENCE_THRESHOLD` to 0.45; test with `test_ocr.py photo.jpg` |
| PC is slow | `PROCESS_EVERY_N_FRAMES=8`, `VEHICLE_IMGSZ=320`, `UGV_CPU_THREADS=2`, effects *Lite/Off* |
| Days start at the wrong hour | Settings → Time zone (default Asia/Karachi) |
| Live picture does not move behind some networks/tunnels | the screen switches to still pictures automatically |
| Locked out after wrong passwords | wait 5 minutes, or restart the server |
| Camera link | `rtsp://user:password@camera-ip:554/stream1` — try it in VLC first |

## 10. Project layout
```
backend/   main.py (API + workers)  database.py  auth.py  plates.py  timeutil.py  config.py
           detector.py  ai_models.py  plate_locator.py  ocr_engine.py  camera.py  tracker.py
frontend/  index.html  css/  js/ (main, sfx, fx, ui, api, views/*)  fonts/ (OFL)
models/    yolo11n.onnx  yolo-v9-t-384-license-plates-end2end.onnx   (+ the OCR model after setup)
tests/     test_*.py  run_pipeline_check.py  ui/*.mjs        docs/  notebooks/  samples/
```
Licences: this project's code is MIT; Outfit and Barlow Condensed fonts are SIL OFL (in `frontend/fonts/`), the YOLO11 vehicle/plate weights are AGPL-3.0 (Ultralytics / MorseTechLab), the default plate detector is from the *open-image-models* project, PP-OCRv5 is Apache-2.0. Downloading AGPL weights on first run does not remove AGPL obligations when bundling, hosting or selling the system — read `docs/LICENSING.md` before any commercial or public deployment.

## 11. AI models — Light / Medium / Heavy selection

The **3-3-3 model selection**: every AI stage — vehicle, plate and OCR — has **Light** (fast, for ordinary PCs),
**Medium** (balanced) and **Heavy** (most accurate, best with a GPU) models in **Settings → AI Engine**,
plus an extra **Ultra** plate tier for distant plates. Any combination works.

| Category | Light (default) | Medium | Heavy | Ultra |
|---|---|---|---|---|
| Vehicle detection | YOLO11n | YOLO11s | YOLO11m | — |
| Plate detection | YOLOv9-tiny | YOLO11s plate | YOLO11m plate | YOLO11x plate (1280 px) |
| OCR (plate reading) | PP-OCRv5 Mobile | FastPlateOCR CCT-XS v2 Global | FastPlateOCR CCT-S v2 Global | — |

The Ultra plate model downloads on demand the first time it is selected. It is slow on CPU
(about 7.6 s/frame on a small test machine), so it is an optional tier for stopped-vehicle accuracy,
not a default — on a GPU it runs comfortably.

**Where to change:** sign in as administrator → **Settings → AI Engine**. Pick any combination, then
**Test** (loads the models without changing anything), **Apply** (saves and switches now) or **Save**
(takes effect after restart). All models download automatically on the first run (internet needed once), or install everything up front:

```bash
pip install -r requirements.txt
pip install --no-deps rapidocr
python download_models.py   # downloads ALL models automatically (Light to Ultra)
```
Sources: Ultralytics assets (vehicle), [MorseTechLab](https://huggingface.co/morsetechlab/yolov11-license-plate-detection) (YOLO11 plate, AGPL-3.0), open-image-models (YOLOv9-t), ankandrew FastPlateOCR releases.

### GPU support with automatic CPU fallback

The AI engine picks the best available device automatically, in this order:
**CUDA (NVIDIA) → DirectML (Windows) → ROCm (AMD on Linux) → CoreML (Apple Silicon) → CPU**.
If no GPU is present, or a GPU provider fails to load, it falls back to CPU by itself — the system keeps
running either way, on Windows, macOS and Linux, and Settings shows which provider is in use.
Full details: `docs/GPU.md`.

CPU and GPU installs are separate — never install `onnxruntime` and a GPU build together:

* **CPU (default):** Windows: `run.bat` (macOS/Linux: `./setup.sh` then `./run.sh`) — the single launcher auto-detects GPU/CPU
* **NVIDIA GPU (Windows):** `pip uninstall onnxruntime` then `pip install onnxruntime-gpu`, create an empty `.gpu` file, then `run.bat`
* **Windows GPU without CUDA:** `pip install onnxruntime-directml` (same `.gpu` file), then `run.bat`
* **Apple Silicon (macOS):** nothing extra — the standard `onnxruntime` package includes CoreML; use `./run.sh`
* **NVIDIA GPU (Linux):** `./setup.sh --gpu` then `./run.sh` — the launcher checks and prints the provider first
* **AMD ROCm (Linux):** install the matching ONNX Runtime ROCm build, set `UGV_DEVICE=rocm`, then `./run.sh`
* **Force CPU:** set `UGV_DEVICE=cpu` and start the same single launcher (`run.bat` / `./run.sh`)

The active provider is read back from each live model session and shown in
**Settings → AI engine** and `GET /api/ai/status`; if a GPU provider cannot
load, the system runs on CPU and shows the reason — GPU is never claimed for a
CPU session. CI verifies the CPU path on Windows and Linux; real GPU hardware
still needs a manual check (see `docs/GPU.md`).

Heavy models on CPU are slower (about a second per frame) — fine at a gate where vehicles stop, and frames can be
buffered. On a GPU the Heavy combination runs comfortably in real time.

### Heavy accuracy path — by Fouz Khan (wired in)

Collaborator **Fouz Khan** ([@fouzbuilds](https://github.com/fouzbuilds)) contributed the heavy accuracy update
and wired it into the backend, strictly gated by the model selection in Settings:

* **Gate rule:** plate or OCR model selected is **Heavy/Ultra** → the heavy path runs.
  **Light/Medium selected → the original pipeline runs unchanged.** The vehicle tier alone does not trigger it.
  The frontend is untouched; the Ultra option appears in Settings automatically.
* **Plate crop enhancement before OCR** (upscale + CLAHE contrast + sharpen, `backend/heavy_accuracy.py`) —
  OCR runs on both the original and enhanced crops and the better-confidence read is kept.
* **Pakistani plate format correction** after OCR (O/0, I/1, S/5 type errors fixed by position).
* **Fuzzy database suggestion** for a one-character misread, shown in the alert note for the guard.
  Suggestion only: plate text, status and owner are never changed automatically, and the guard still
  makes the Allow / Refer / Refuse decision.
* **Low-confidence warning** (below 75%) in the alert note, plus an amber alert for a matched-but-low-confidence read.
* **Fail-safe:** any heavy-path error falls back to the original OCR result; the pipeline never crashes because of this code.

Original modules and plan: `heavy-update/` (`code/plate_voting.py`, `code/plate_enhance.py`,
`code/plate_format.py`, `docs/UPDATE_PLAN.md`). Covered by `tests/test_heavy_accuracy.py` (15 tests).

## 12. Limitations (honest)

* Plate reading is not perfect: small, distant, blurred, dirty, tilted or two-line plates can be misread or unreadable, especially with the Light OCR model. Those vehicles go to the guard for a decision; nothing is auto-approved.
* On a slow CPU a fast vehicle can cross the line between AI checks and the ENTRY/EXIT event can be missed. Use Light models, a suitable gate-line position and slow gate traffic for the most reliable demo/live use.
* Heavy and Ultra models are much slower on CPU and are best with a GPU. The system auto-detects GPU/CPU and honestly reports the active provider; it never claims GPU when running on CPU.
* First-run model download needs internet once. If the network blocks the download, place the exact model files in `models/` by hand (section 1.1).
* The daily e-mail report is optional and needs a real mailbox with an app password; it is not required for detection, events, alerts or reports.
* This is a university project / demonstration system, not a certified security product. Keep it on a trusted network, change the first admin password immediately, and back up the `data/` folder.

## Contributors

- **Muhammad Ahmar** ([@itxAhmar](https://github.com/itxAhmar)) — author and maintainer
- **Fouz Khan** ([@fouzbuilds](https://github.com/fouzbuilds)) — collaborator; helped out with the heavy accuracy update and wired it into the backend behind Heavy/Ultra model selection: multi-frame voting, plate crop enhancement, Pakistani plate format correction with fuzzy database match, low-confidence warning, and the Ultra plate tier. See [CONTRIBUTORS.md](CONTRIBUTORS.md).
