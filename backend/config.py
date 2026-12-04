# Copyright (c) 2026 Muhammad Ahmar. See LICENSE.
"""
config.py
One place for every AI setting. Nothing here needs editing for a normal install.

How to change a value (pick ONE way):
  1) environment variable:   PROCESS_EVERY_N_FRAMES=8 ./run.sh
  2) a file named  ugv.env  in the project folder (next to run.sh), one KEY=VALUE per line:
         PROCESS_EVERY_N_FRAMES=8
         CONFIDENCE_THRESHOLD=0.45
     Real environment variables win over the file. Lines starting with # are ignored.

Default value = what you get if you set nothing.   Custom value = what you may change.
"""
import os

_BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))   # project root (folder with run.sh)
BASE_DIR = _BASE_DIR
MODELS_DIR = os.environ.get("UGV_MODELS_DIR") or os.path.join(_BASE_DIR, "models")


def _load_env_file(path):
    out = {}
    try:
        with open(path, "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                k, v = line.split("=", 1)
                out[k.strip()] = v.strip().strip('"').strip("'")
    except OSError:
        pass
    return out


_FILE = _load_env_file(os.path.join(_BASE_DIR, "ugv.env"))


def _get(names, default):
    """First of `names` found in the environment, then in ugv.env, else default.
    (Extra names are old aliases kept so earlier setups keep working.)"""
    for n in names:
        if os.environ.get(n) not in (None, ""):
            return os.environ[n]
    for n in names:
        if _FILE.get(n) not in (None, ""):
            return _FILE[n]
    return default


def _num(names, default, cast=float, lo=None, hi=None):
    try:
        v = cast(_get(names, default))
    except (TypeError, ValueError):
        v = default
    if lo is not None:
        v = max(lo, v)
    if hi is not None:
        v = min(hi, v)
    return v


# ---- models -----------------------------------------------------------------
# Vehicle detector: a YOLO *nano* model in ONNX format (runs on onnxruntime CPU, no PyTorch).
# A bare file name is looked up inside the models/ folder; a full path also works.
VEHICLE_MODEL = _get(["VEHICLE_MODEL"], "yolo11n.onnx")
# Number-plate detector (tiny YOLOv9-t, ONNX). Runs ONLY inside the vehicle crop.
PLATE_MODEL = _get(["PLATE_MODEL"], "yolo-v9-t-384-license-plates-end2end.onnx")
# OCR recogniser. Format: <lang>_PP-OCR<version>_<size>_rec
OCR_MODEL = _get(["OCR_MODEL"], "en_PP-OCRv5_mobile_rec")

# ---- speed ------------------------------------------------------------------
# Run the AI on every Nth camera frame only (1 = every frame). On a weak CPU use 5-10.
PROCESS_EVERY_N_FRAMES = _num(["PROCESS_EVERY_N_FRAMES"], 5, int, lo=1, hi=60)
# Vehicle detector input size (pixels, multiple of 32). Smaller = faster, 320-416 is plenty for a gate.
VEHICLE_IMGSZ = _num(["VEHICLE_IMGSZ"], 416, int, lo=160, hi=1280)
VEHICLE_IMGSZ = max(160, (VEHICLE_IMGSZ // 32) * 32)
# Frames wider than this are shrunk once when they arrive (a 4K camera would otherwise slow every step down).
MAX_FRAME_WIDTH = _num(["MAX_FRAME_WIDTH"], 1280, int, lo=320, hi=3840)
# CPU threads for the ONNX models (0 = auto: min(4, cores)).
CPU_THREADS = _num(["UGV_CPU_THREADS", "UGV_OCR_THREADS"], 0, int, lo=0, hi=64)

# ---- thresholds (0..1) --------------------------------------------------------
CONFIDENCE_THRESHOLD = _num(["CONFIDENCE_THRESHOLD"], 0.40, float, lo=0.05, hi=0.95)          # vehicles
PLATE_CONFIDENCE_THRESHOLD = _num(["PLATE_CONFIDENCE_THRESHOLD"], 0.40, float, lo=0.05, hi=0.95)  # plates
OCR_CONFIDENCE_THRESHOLD = _num(["OCR_CONFIDENCE_THRESHOLD", "UGV_OCR_MIN_CONF"], 0.55, float, lo=0.05, hi=0.99)

# ---- which vehicle classes count (COCO names) ---------------------------------------
# car, motorcycle, bus, truck. Remove a name to ignore that class (e.g. "car,motorcycle").
VEHICLE_CLASSES = [c.strip().lower() for c in _get(["VEHICLE_CLASSES"], "car,motorcycle,bus,truck").split(",") if c.strip()]


# ---- GPU / device (see docs/GPU.md) -------------------------------------------------
# auto = use a GPU execution provider if ONNX Runtime offers one AND the model really loads on it, else CPU.
# cpu = never use a GPU.   cuda | tensorrt | directml | rocm | coreml | openvino = require that provider (falls back to CPU if it fails).
DEVICE = _get(["UGV_DEVICE"], "auto").strip().lower()
if DEVICE not in ("auto", "cpu", "cuda", "tensorrt", "directml", "rocm", "coreml", "openvino"):
    DEVICE = "auto"
GPU_DEVICE_ID = _num(["UGV_GPU_ID"], 0, int, lo=0, hi=16)
# Fetch a missing REQUIRED model from its trusted source on start-up (optional models are never downloaded automatically).
AUTO_DOWNLOAD_MODELS = _get(["UGV_AUTO_DOWNLOAD_MODELS"], "1").strip().lower() not in ("0", "false", "no", "off")
LOG_PERF = _get(["UGV_LOG_PERF"], "1").strip().lower() not in ("0", "false", "no", "off")

# ---- accounts, invitations, e-mail, Google sign-in (see docs/GOOGLE_OAUTH.md) ---------
# Public address users open in the browser, e.g. https://gate.ul.edu.pk  (used in invitation links and as the Google redirect base).
PUBLIC_URL = _get(["UGV_PUBLIC_URL"], "").strip().rstrip("/")
INVITE_HOURS = _num(["UGV_INVITE_HOURS"], 72, int, lo=1, hi=24 * 30)          # how long an invitation link works
RESET_MINUTES = _num(["UGV_RESET_MINUTES"], 60, int, lo=5, hi=24 * 60)        # how long a password-reset link works
GOOGLE_CLIENT_ID = _get(["GOOGLE_CLIENT_ID"], "").strip()
GOOGLE_CLIENT_SECRET = _get(["GOOGLE_CLIENT_SECRET"], "").strip()
GOOGLE_REDIRECT_URI = _get(["GOOGLE_REDIRECT_URI"], "").strip()               # optional; default <PUBLIC_URL>/api/auth/google/callback
# SMTP for invitation / reset e-mails. The Settings page (reports) is used first; these are the fallback.
SMTP_HOST = _get(["UGV_SMTP_HOST"], "")
SMTP_PORT = _num(["UGV_SMTP_PORT"], 587, int, lo=1, hi=65535)
SMTP_USER = _get(["UGV_SMTP_USER"], "")
SMTP_PASS = _get(["UGV_SMTP_PASS"], "")
SMTP_FROM = _get(["UGV_SMTP_FROM"], "")


def model_path(name_or_path: str) -> str:
    """Bare file name -> models/<name>; anything with a folder part is used as given."""
    if os.path.isabs(name_or_path) or os.path.dirname(name_or_path):
        return name_or_path
    return os.path.join(MODELS_DIR, name_or_path)


def cpu_threads() -> int:
    return CPU_THREADS or max(1, min(4, os.cpu_count() or 2))
