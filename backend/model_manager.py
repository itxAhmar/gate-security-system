# Copyright (c) 2026 Muhammad Ahmar. See LICENSE.
"""
model_manager.py - knows which AI models NPRS needs, finds the ones you already have, checks they fit, and downloads only
what is missing and required, from trusted sources, with size + SHA-256 verification.

Roles (what each model does)
  vehicle  YOLO11n (COCO, 80 classes)         finds car / motorcycle / bus / truck in the camera picture      REQUIRED
  plate    YOLOv9-tiny licence-plate detector  finds the number plate inside a vehicle crop                     REQUIRED
  ocr      PP-OCRv5 English recogniser         reads the characters of a cropped plate                          REQUIRED
Optional models (never downloaded unless you ask) trade speed for accuracy: yolo11s (vehicle), yolo-v9-s-608 / t-640 (plate).

A file you already have is reused when its real input/output shapes fit the role (it need not have the default name).
"""
import hashlib
import logging
import os
import shutil
import urllib.request
from typing import Dict, List, Optional

import config

log = logging.getLogger("ugv.ai")
MIN_BYTES = 100_000
ALLOW_UNPINNED = os.environ.get("UGV_ALLOW_UNPINNED_MODELS", "0") == "1"

_GH_ULTRA = "https://github.com/ultralytics/assets/releases/download/v8.4.0/"
_GH_PLATE = "https://github.com/ankandrew/open-image-models/releases/download/assets/"
_MS_OCR = "https://www.modelscope.cn/models/RapidAI/RapidOCR/resolve/v3.10.0/onnx/PP-OCRv5/rec/"

REGISTRY: List[dict] = [
    {"id": "yolo11n", "role": "vehicle", "file": "yolo11n.onnx", "required": True, "size": 10930182,
     "sha256": "634279b40c07c6391472c51ad45b81ebc48706a9a1fe72dd3396322acd0c053b", "url": _GH_ULTRA + "yolo11n.onnx",
     "license": "AGPL-3.0 (Ultralytics). Fine for internal university use; read the licence before redistributing or selling the system.",
     "what": "Finds cars, motorcycles, buses and trucks in the camera picture (default).", "source": "https://github.com/ultralytics/assets/releases"},
    {"id": "yolo-v9-t-384-plate", "role": "plate", "file": "yolo-v9-t-384-license-plates-end2end.onnx", "required": True, "size": 7771218,
     "sha256": "888397b96d761c89db40bc9c305838e8652660f5e282c2cadebbe8d2951a77a8", "url": _GH_PLATE + "yolo-v9-t-384-license-plates-end2end.onnx",
     "license": "open-image-models project (MIT licensed repository); check the model card if you redistribute.",
     "what": "Finds the number plate inside a vehicle crop (default, 384 px).", "source": "https://github.com/ankandrew/open-image-models"},
    {"id": "ppocrv5-en-rec", "role": "ocr", "file": "en_PP-OCRv5_rec_mobile.onnx", "required": True, "size": None,
     "sha256": "c3461add59bb4323ecba96a492ab75e06dda42467c9e3d0c18db5d1d21924be8", "url": _MS_OCR + "en_PP-OCRv5_rec_mobile.onnx",
     "license": "Apache-2.0 (PaddleOCR PP-OCRv5, converted to ONNX by RapidOCR).",
     "what": "Reads the characters of a cropped plate (default).", "source": "https://github.com/RapidAI/RapidOCR"},
    {"id": "yolo11s", "role": "vehicle", "file": "yolo11s.onnx", "required": False, "size": None, "sha256": None, "url": _GH_ULTRA + "yolo11s.onnx",
     "license": "AGPL-3.0 (Ultralytics).", "what": "OPTIONAL: bigger vehicle detector, better with distant or partly hidden vehicles, ~3x slower on CPU (ideal on a GPU).",
     "source": "https://github.com/ultralytics/assets/releases"},
    {"id": "yolo-v9-s-608-plate", "role": "plate", "file": "yolo-v9-s-608-license-plates-end2end.onnx", "required": False, "size": None, "sha256": None,
     "url": _GH_PLATE + "yolo-v9-s-608-license-plates-end2end.onnx", "license": "open-image-models (MIT licensed repository).",
     "what": "OPTIONAL: larger plate detector at 608 px, finds smaller plates; slower on CPU.", "source": "https://github.com/ankandrew/open-image-models"},
    {"id": "yolo-v9-t-640-plate", "role": "plate", "file": "yolo-v9-t-640-license-plates-end2end.onnx", "required": False, "size": None, "sha256": None,
     "url": _GH_PLATE + "yolo-v9-t-640-license-plates-end2end.onnx", "license": "open-image-models (MIT licensed repository).",
     "what": "OPTIONAL: tiny plate detector at 640 px, sees smaller plates than 384 px at modest cost.", "source": "https://github.com/ankandrew/open-image-models"},
]
BY_FILE = {e["file"]: e for e in REGISTRY}
BY_ID = {e["id"]: e for e in REGISTRY}


# ---------------------------------------------------------------------------------------------- inspection
def sha256_of(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def inspect(path: str) -> dict:
    """Opens a model on the CPU (cheap) and reports what it is. Never raises: {'ok': False, 'error': ...} instead."""
    try:
        import onnxruntime as ort
        so = ort.SessionOptions(); so.log_severity_level = 3
        s = ort.InferenceSession(path, sess_options=so, providers=["CPUExecutionProvider"])
        ins, outs = s.get_inputs(), s.get_outputs()
        info = {"ok": True, "input": list(ins[0].shape), "output": list(outs[0].shape), "n_outputs": len(outs),
                "has_charset": "character" in (s.get_modelmeta().custom_metadata_map or {})}
        role = None
        ish, osh = info["input"], info["output"]
        if len(ish) == 4 and len(osh) == 3 and isinstance(osh[1], int) and osh[1] >= 84 and osh[1] < 200:
            role = "vehicle"                                       # [1, 4+80, N] YOLO head with the COCO classes
        elif len(ish) == 4 and len(osh) == 2 and osh[-1] == 7:
            role = "plate"                                         # end-to-end rows [batch, x1, y1, x2, y2, class, score]
        elif len(ish) == 4 and len(osh) == 3 and isinstance(osh[1], int) and 5 <= osh[1] <= 12 and not info["has_charset"] and ish[2] not in (32, 48, 64):
            role = "plate"                                         # Ultralytics export [1, 4+nc, N] of a plate detector you trained
        elif len(ish) == 4 and len(osh) == 3 and (ish[2] in (48, 32, 64) or info["has_charset"]):
            role = "ocr"                                           # [N, T, characters]
        info["role"] = role
        return info
    except Exception as e:
        return {"ok": False, "error": f"{type(e).__name__}: {str(e)[:200]}", "role": None}


def verify(path: str, role: Optional[str] = None) -> dict:
    """Is this file a model NPRS can use (for `role`, or for whatever it turns out to be)?"""
    if not os.path.isfile(path):
        return {"ok": False, "error": "file not found"}
    if os.path.getsize(path) < MIN_BYTES:
        return {"ok": False, "error": "file is too small to be a model (broken download?)"}
    info = inspect(path)
    if not info["ok"]:
        return {"ok": False, "error": "not a loadable ONNX model: " + info["error"]}
    if role and info["role"] != role:
        want = {"vehicle": "input [1,3,H,W] and output [1,84,N] (YOLO with the 80 COCO classes)",
                "plate": "input [1,3,H,W] and either an end-to-end output [batch,7] or an Ultralytics export [1,4+nc,N] with 1-8 classes",
                "ocr": "a PP-OCR recogniser with its character list embedded"}[role]
        return {**info, "ok": False, "error": f"incompatible with the '{role}' role: needs {want}; this file has input {info['input']} output {info['output']}"
                + ("" if not info["role"] else f" (it looks like a '{info['role']}' model)")}
    return {"ok": True, **info}


def find_compatible(role: str, exclude: Optional[str] = None) -> Optional[str]:
    """A .onnx file already in models/ that fits the role (no duplicate download needed). Known registry names are preferred."""
    if not os.path.isdir(config.MODELS_DIR):
        return None
    names = sorted(os.listdir(config.MODELS_DIR), key=lambda n: (n not in BY_FILE, n))
    for n in names:
        p = os.path.join(config.MODELS_DIR, n)
        if not n.lower().endswith(".onnx") or os.path.abspath(p) == os.path.abspath(exclude or "") or not os.path.isfile(p) or os.path.getsize(p) < MIN_BYTES:
            continue
        e = BY_FILE.get(n)
        if e and e["role"] != role:
            continue
        if inspect(p).get("role") == role:
            return p
    return None


# ---------------------------------------------------------------------------------------------- download
def download(entry: dict, progress=None) -> str:
    """Fetches one registry model into models/, verifying size, SHA-256 and that it loads as the right role."""
    dest = os.path.join(config.MODELS_DIR, entry["file"])
    os.makedirs(config.MODELS_DIR, exist_ok=True)
    tmp = dest + ".part"
    log.info("Downloading %s (%s) from %s ...", entry["file"], entry["role"], entry["source"])
    try:
        req = urllib.request.Request(entry["url"], headers={"User-Agent": "UniversityGate-NPRS/3"})
        h = hashlib.sha256()
        with urllib.request.urlopen(req, timeout=60) as r, open(tmp, "wb") as f:
            while True:
                chunk = r.read(1 << 20)
                if not chunk:
                    break
                f.write(chunk); h.update(chunk)
                if progress:
                    progress(f.tell())
        size = os.path.getsize(tmp)
        if size < MIN_BYTES:
            raise ValueError("download is too small, probably an error page")
        if entry.get("size") and size != entry["size"]:
            raise ValueError(f"size {size} differs from the expected {entry['size']}")
        if entry.get("sha256") and h.hexdigest() != entry["sha256"] and not ALLOW_UNPINNED:
            raise ValueError("SHA-256 does not match the pinned value (the file at the source changed or the download is corrupt). "
                             "Set UGV_ALLOW_UNPINNED_MODELS=1 only if you trust the new file.")
        if entry["role"] != "ocr":                            # the OCR file is loaded by rapidocr, which checks it again
            v = verify(tmp, entry["role"])
            if not v["ok"]:
                raise ValueError(v["error"])
        os.replace(tmp, dest)
        log.info("Model ready: %s (%.1f MB, sha256 %s...)", entry["file"], size / 1e6, h.hexdigest()[:12])
        return dest
    except Exception:
        if os.path.exists(tmp):
            os.remove(tmp)
        raise


def instructions(entry: Optional[dict], name: str, role: str) -> str:
    if entry:
        return (f"Model file not found: {name}. Download it from {entry['url']} and save it in {config.MODELS_DIR} "
                f"(or run `python download_models.py`). What it does: {entry['what']}")
    return (f"Model file not found: {name}. Copy a compatible '{role}' ONNX file into {config.MODELS_DIR} and set its name in ugv.env, "
            f"see docs/MODELS.md.")


def resolve(name_or_path: str, role: str = "") -> str:
    """Used when the AI starts: configured file -> compatible existing file -> verified download -> clear error."""
    path = config.model_path(name_or_path)
    if os.path.isfile(path) and os.path.getsize(path) >= MIN_BYTES:
        return path
    entry = BY_FILE.get(os.path.basename(path))
    role = role or (entry or {}).get("role", "")
    if role:
        alt = find_compatible(role, exclude=path)
        if alt:
            log.warning("%s is missing; reusing the compatible %s model %s (nothing downloaded)", os.path.basename(path), role, os.path.basename(alt))
            return alt
    if entry and config.AUTO_DOWNLOAD_MODELS and entry["role"] != "ocr":
        return download(entry)
    raise FileNotFoundError(instructions(entry, os.path.basename(path), role))


# ---------------------------------------------------------------------------------------------- report
def status(deep: bool = True) -> dict:
    """Everything an administrator needs: required/optional models, what is present, compatible, missing, and what to do."""
    rows, known = [], set()
    for e in REGISTRY:
        p = os.path.join(config.MODELS_DIR, e["file"])
        row = {k: e[k] for k in ("id", "role", "file", "required", "what", "license", "source", "url")}
        row["present"] = os.path.isfile(p) and os.path.getsize(p) >= MIN_BYTES
        known.add(e["file"])
        if row["present"]:
            row["size_mb"] = round(os.path.getsize(p) / 1e6, 1)
            if e.get("sha256"):
                row["hash"] = "matches" if (deep and sha256_of(p) == e["sha256"]) else ("not checked" if not deep else "DIFFERS from the tested build")
            else:
                row["hash"] = "no pinned hash (optional model)"
            if deep and e["role"] != "ocr":
                v = verify(p, e["role"]); row["compatible"] = v["ok"]; row["problem"] = None if v["ok"] else v["error"]
        row["state"] = "ready" if row["present"] and row.get("compatible", True) and not row.get("problem") else ("missing" if not row["present"] else "problem")
        rows.append(row)
    extra = []
    if deep and os.path.isdir(config.MODELS_DIR):
        for n in sorted(os.listdir(config.MODELS_DIR)):
            if n.lower().endswith(".onnx") and n not in known:
                p = os.path.join(config.MODELS_DIR, n); i = inspect(p)
                extra.append({"file": n, "size_mb": round(os.path.getsize(p) / 1e6, 1), "detected_role": i.get("role"), "ok": i["ok"],
                              "note": ("can be reused as the '%s' model" % i["role"]) if i.get("role") else "not recognised as a vehicle, plate or OCR model for NPRS"})
    roles = {}
    cfg = {"vehicle": config.VEHICLE_MODEL, "plate": config.PLATE_MODEL, "ocr": config.OCR_MODEL}
    for role in ("vehicle", "plate", "ocr"):
        ready = [r for r in rows if r["role"] == role and r["state"] == "ready"]
        roles[role] = {"configured": cfg[role], "ready": bool(ready) or bool(extra and any(x["detected_role"] == role for x in extra)),
                       "action": "" if ready else ("run: python download_models.py" if role != "ocr" else "the OCR model downloads on first start (internet once) or run python download_models.py")}
    return {"models_dir": config.MODELS_DIR, "models": rows, "reusable_files": extra, "roles": roles,
            "all_required_ready": all(r["state"] == "ready" for r in rows if r["required"])}
