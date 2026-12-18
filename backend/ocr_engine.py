# Copyright (c) 2026 Muhammad Ahmar. See LICENSE.
"""
ocr_engine.py
Lightweight, CPU-only number-plate OCR for University Gate.

Model : en_PP-OCRv5_mobile_rec  (PaddleOCR PP-OCRv5 English *recognition-only*
        model, ~8 MB, exported to ONNX and run by ONNX Runtime CPU through the
        small "rapidocr" wrapper).
Why   : it only READS a cropped text line. No text-detection network, no
        angle classifier, no PyTorch, no CUDA. It is meant to be fed a tight
        crop of the number plate (see plate_locator.py), never a whole frame.

First run downloads the .onnx file once into  <project>/models/  (needs
internet one time). After that everything is offline. For a fully offline PC,
copy the file there by hand or point UGV_OCR_MODEL_PATH at it (see README).

This file also holds the pure-Python helpers that make OCR output usable:
  * normalize_ocr_plate()  - clean text + fix O/0, I/1, S/5 ... by position
  * combine_reads()        - merge reads from several frames into one plate
"""
import logging
import os
import re
import sys
import threading
import time
from collections import defaultdict
from typing import List, Optional, Tuple

import cv2
import numpy as np

import ai_models
import config
import plates

MODEL_NAME = config.OCR_MODEL          # default "en_PP-OCRv5_mobile_rec"

# ---- tunables: all come from config.py (env vars / ugv.env) -------------------
MODEL_DIR = config.MODELS_DIR
MODEL_PATH_OVERRIDE = os.environ.get("UGV_OCR_MODEL_PATH", "").strip()   # optional: use a local .onnx file
MIN_CONF = config.OCR_CONFIDENCE_THRESHOLD                                # reads below this are ignored
OCR_THREADS = config.CPU_THREADS                                          # 0 = auto

# ---- logging ---------------------------------------------------------------
log = logging.getLogger("ugv.ocr")
if not log.handlers:
    _h = logging.StreamHandler(sys.stdout)
    _h.setFormatter(logging.Formatter("[OCR] %(asctime)s %(levelname)s %(message)s", "%H:%M:%S"))
    log.addHandler(_h)
    log.setLevel(logging.INFO)
    log.propagate = False


# ---------------------------------------------------------------------------
# Text normalisation (the rules live in plates.py so OCR, forms, search and reports agree)
# ---------------------------------------------------------------------------
def clean_text(raw: str) -> str:
    """'  abc - 12 34 ' -> 'ABC1234' (spaces/punctuation removed, upper-case)."""
    return plates.clean(raw)


def normalize_ocr_plate(raw: str) -> Optional[str]:
    """Raw OCR text -> canonical plate ('LEA-4521', 'LEA-21-1234') or None when it cannot be a plate
    (the caller then treats the read as 'unclear'). Look-alike characters (0/O, 1/I, 5/S ...) are fixed
    by position and clean reads are never altered. See plates.normalize_ocr()."""
    return plates.normalize_ocr(raw)


def combine_reads(reads: List[Tuple[Optional[str], float]]) -> Tuple[Optional[str], float]:
    """Combine OCR reads from several frames of the SAME vehicle.

    Step 1: confidence-weighted vote on the whole plate string.
    Step 2: if the winner is not overwhelming, vote character-by-character among
            reads with the same length (fixes e.g. 3 reads of ABC-1234 / A8C-1234 /
            ABC-1Z34 -> ABC-1234).
    Returns (plate or None, confidence 0..1)."""
    valid = [(p, float(c)) for p, c in reads if p]
    if not valid:
        return None, 0.0
    weight = defaultdict(float)
    best_conf = defaultdict(float)
    count = defaultdict(int)
    for p, c in valid:
        weight[p] += c
        best_conf[p] = max(best_conf[p], c)
        count[p] += 1
    total = sum(weight.values())
    winner = max(weight, key=lambda p: (weight[p], best_conf[p]))
    share = weight[winner] / total if total else 0.0

    if share < 0.7 and len(valid) >= 3:
        same_len = [(p, c) for p, c in valid if len(p) == len(winner)]
        if len(same_len) >= 3:
            out = []
            for i, ch in enumerate(winner):
                if ch == "-":
                    out.append("-"); continue
                votes = defaultdict(float)
                for p, c in same_len:
                    if p[i] != "-":
                        votes[p[i]] += c
                out.append(max(votes, key=votes.get) if votes else ch)
            merged = "".join(out)
            # accept only if it is still a legal plate shape
            if normalize_ocr_plate(merged) == merged:
                winner = merged
                share = max(share, 0.6)
                best_conf.setdefault(winner, max(c for _, c in same_len))

    # confidence: best single read, nudged by how much the frames agreed
    conf = best_conf[winner] * (0.85 + 0.15 * share)
    if count.get(winner, 0) >= 2:
        conf = min(1.0, conf + 0.03)
    return winner, round(min(1.0, conf), 4)


# ---------------------------------------------------------------------------
# The OCR model
# ---------------------------------------------------------------------------
def _parse_model_name(name: str):
    """'en_PP-OCRv5_mobile_rec' -> (LangRec.EN, OCRVersion.PPOCRV5, ModelType.MOBILE)"""
    from rapidocr.utils.typings import LangRec, ModelType, OCRVersion
    m = re.match(r"^([a-z_]+?)_PP-OCRv(\d)_(mobile|small|tiny|medium|server)_rec$", name or "")
    if not m:
        raise ValueError(f"OCR_MODEL '{name}' is not like 'en_PP-OCRv5_mobile_rec'")
    return LangRec(m.group(1)), OCRVersion(f"PP-OCRv{m.group(2)}"), ModelType(m.group(3))


class PlateOCR:
    """Thin wrapper around the PP-OCRv5 English mobile recognition model."""

    def __init__(self, model_name: str = MODEL_NAME):
        self.ready = False
        self.error = ""
        self.model_name = model_name
        self._rec = None
        self._lock = threading.Lock()   # ONNX session is shared by threads; keep calls serial

    # -- loading ------------------------------------------------------------
    def load(self) -> bool:
        t0 = time.perf_counter()
        try:
            os.makedirs(MODEL_DIR, exist_ok=True)

            from rapidocr.ch_ppocr_rec import TextRecognizer
            from rapidocr.utils.parse_parameters import ParseParams
            from rapidocr.utils.typings import EngineType, LangRec, ModelType, OCRVersion
            from rapidocr import main as _rapid_main

            from rapidocr.utils.log import logger as _rapid_log
            _rapid_log.setLevel("WARNING")        # silence the wrapper's own chatter; we log what matters

            threads = config.cpu_threads()
            lang, version, size = _parse_model_name(self.model_name)
            cfg = ParseParams.load(_rapid_main.DEFAULT_CFG_PATH)
            cfg = ParseParams.update_batch(cfg, {
                "Global.log_level": "warning",
                "Rec.engine_type": EngineType.ONNXRUNTIME,   # CPU provider only
                "Rec.lang_type": lang,
                "Rec.model_type": size,
                "Rec.ocr_version": version,
                "Rec.rec_batch_num": 4,
                "EngineConfig.onnxruntime.use_cuda": "CUDAExecutionProvider" in ai_models.providers(),
                "EngineConfig.onnxruntime.use_dml": "DmlExecutionProvider" in ai_models.providers(),
                "EngineConfig.onnxruntime.intra_op_num_threads": threads,
                "EngineConfig.onnxruntime.inter_op_num_threads": 1,
            })
            cfg.Global.model_root_dir = MODEL_DIR
            cfg.Rec.engine_cfg = cfg.EngineConfig[cfg.Rec.engine_type.value]
            cfg.Rec.font_path = None
            cfg.Rec.model_root_dir = cfg.Global.model_root_dir
            if MODEL_PATH_OVERRIDE:
                if not os.path.isfile(MODEL_PATH_OVERRIDE):
                    raise FileNotFoundError(f"UGV_OCR_MODEL_PATH not found: {MODEL_PATH_OVERRIDE}")
                cfg.Rec.model_path = MODEL_PATH_OVERRIDE
            self._rec = TextRecognizer(cfg.Rec)
            self._threads = threads

            # warm-up so the first real plate is not slow
            self._run([np.full((48, 160, 3), 255, np.uint8)])
            self.ready = True
            self.error = ""
            if MODEL_PATH_OVERRIDE:
                log.warning("Using a custom model file from UGV_OCR_MODEL_PATH: %s", MODEL_PATH_OVERRIDE)
            log.info("OCR model loaded: %s | ONNX Runtime, %d thread(s) | load time %.2fs",
                     self.model_name, threads, time.perf_counter() - t0)
            return True
        except Exception as e:  # missing package, download failed, corrupt model ...
            self.ready = False
            self.error = f"{type(e).__name__}: {e}"[:300]
            log.error("OCR model could NOT be loaded (%s). Plate reading is disabled; the rest of the "
                      "system keeps running. If this is the first run, check the internet connection "
                      "once, or place the model file manually (see README).", self.error)
            return False

    # -- inference ----------------------------------------------------------
    def _run(self, imgs: List[np.ndarray]):
        from rapidocr.ch_ppocr_rec import TextRecInput
        with self._lock:
            out = self._rec(TextRecInput(img=imgs))
        return list(out.txts or []), list(out.scores or [])

    @staticmethod
    def _prepare(crop: np.ndarray) -> Optional[np.ndarray]:
        """Make the crop a clean single text line for the recognizer."""
        if crop is None or not isinstance(crop, np.ndarray) or crop.ndim < 2 or crop.size == 0:
            return None
        h, w = crop.shape[:2]
        if h < 8 or w < 16:
            return None
        if crop.ndim == 2:
            crop = cv2.cvtColor(crop, cv2.COLOR_GRAY2BGR)
        elif crop.shape[2] == 4:
            crop = cv2.cvtColor(crop, cv2.COLOR_BGRA2BGR)
        # Two-line plates (many bikes): top row + bottom row -> one long strip.
        if w / float(h) < 1.9:
            mid = h // 2
            top, bot = crop[:mid], crop[mid:]
            th = 48
            def fit(a):
                return cv2.resize(a, (max(8, int(a.shape[1] * th / max(1, a.shape[0]))), th))
            crop = np.hstack([fit(top), fit(bot)])
        # recognizer works at height 48; give it a sane, not-tiny, not-huge size
        h, w = crop.shape[:2]
        if h < 48:
            crop = cv2.resize(crop, (int(w * 48 / h), 48), interpolation=cv2.INTER_CUBIC)
        elif h > 96:
            crop = cv2.resize(crop, (int(w * 96 / h), 96), interpolation=cv2.INTER_AREA)
        return crop

    def read(self, crop: np.ndarray) -> Tuple[Optional[str], float, float]:
        """Plate crop -> (normalized plate or None, confidence 0..1, milliseconds).
        Never raises: bad input / model problems return (None, 0.0, ms)."""
        t0 = time.perf_counter()
        if not self.ready:
            return None, 0.0, 0.0
        try:
            img = self._prepare(crop)
            if img is None:
                log.debug("Invalid / empty plate crop skipped")
                return None, 0.0, (time.perf_counter() - t0) * 1000
            txts, scores = self._run([img])
            raw, conf = (txts[0] if txts else ""), float(scores[0] if scores else 0.0)
            ms = (time.perf_counter() - t0) * 1000
            plate = normalize_ocr_plate(raw)
            if plate and conf >= MIN_CONF:
                log.info("Detected plate: %s | OCR confidence %.2f | raw '%s' | processing time %.0f ms",
                         plate, conf, raw, ms)
                return plate, conf, ms
            log.info("Unclear read (raw '%s', conf %.2f) | processing time %.0f ms", raw, conf, ms)
            return None, conf, ms
        except Exception as e:
            log.warning("OCR failed on this crop (%s: %s)", type(e).__name__, str(e)[:120])
            return None, 0.0, (time.perf_counter() - t0) * 1000


class FastPlateEngine(PlateOCR):
    """FastPlateOCR CCT models. Same read() interface and plate normalisation as PlateOCR."""

    def load(self) -> bool:
        try:
            from fast_plate_ocr import LicensePlateRecognizer
            onnx = ai_models.ensure_model_file(self.model_name + ".onnx")
            cfg = config.model_path(self.model_name + "_plate_config.yaml")
            if not os.path.isfile(cfg):   # small file, below ensure_model_file's size check
                import urllib.request
                urllib.request.urlretrieve(ai_models._DOWNLOADS[os.path.basename(cfg)], cfg)
            self._rec = LicensePlateRecognizer(onnx_model_path=onnx, plate_config_path=cfg,
                                               providers=ai_models.providers())
            self._run([np.full((64, 128, 3), 255, np.uint8)])
            self.ready, self.error = True, ""
        except Exception as e:
            self.ready, self.error = False, f"{type(e).__name__}: {e}"[:300]
            log.error("OCR model could NOT be loaded (%s)", self.error)
        return self.ready

    @staticmethod
    def _prepare(crop):
        if crop is None or crop.ndim != 3 or crop.shape[0] < 8 or crop.shape[1] < 16:
            return None
        return crop          # the library resizes; two-line plates are handled by the model

    def _run(self, imgs):
        mode = self._rec.config.image_color_mode
        imgs = [cv2.cvtColor(i, cv2.COLOR_BGR2GRAY if mode == "grayscale" else cv2.COLOR_BGR2RGB) for i in imgs]
        with self._lock:
            out = self._rec.run(imgs, return_confidence=True)
        conf = [float(np.mean(p.char_probs[:max(1, len(p.plate))])) if p.plate and p.char_probs is not None else 0.0 for p in out]
        return [p.plate for p in out], conf
