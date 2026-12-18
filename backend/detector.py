# Copyright (c) 2026 Muhammad Ahmar. See LICENSE.
"""
detector.py
Vehicle detection + plate reading, all on CPU with ONNX Runtime (no PyTorch, no Ultralytics, no CUDA).

Pipeline (the public methods used by main.py are unchanged):
  frame -> YOLO11n (nano) vehicle boxes            detect_vehicles()
        -> vehicle crop -> tiny YOLOv9-t plate box extract_plate()
        -> plate crop  -> PP-OCRv5 mobile rec      read_plate_crop()  /  read_plate()
Multi-frame best-crop selection and voting live in main.py (ai_worker) using
plate_locator.PlateCollector and ocr_engine.combine_reads.

Every model loads in a background thread at start-up (the login page works meanwhile).
If a model cannot load, the app keeps running and says why in the log and in the status API:
  - no vehicle model  -> no detections (app and dashboard still work)
  - no plate detector -> falls back to the OpenCV plate finder
  - no OCR model      -> vehicles tracked, plates shown as "unclear"
"""
import os
import re
import threading
import time
import cv2
import numpy as np

import ai_models
import config
import database
import device
import heavy_accuracy
import ocr_engine
import plate_locator
import plates

PLATE_CHARS = "ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789-"  # kept for compatibility with other modules

# COCO class ids -> our vehicle types (kept for compatibility; the real mapping is in ai_models.py)
COCO_CLASSES = ai_models.TYPE_NAME


def normalize_plate(raw: str):
    """Typed/stored plate text -> canonical plate ('LEA-4521', 'LEA-21-1234') or None.
    Kept under this name for older callers; the rules are in plates.py."""
    return plates.normalize(raw)


class Detector:
    def __init__(self):
        self._vehicle = None        # ai_models.OnnxVehicleDetector
        self._plate = None          # ai_models.OnnxPlateDetector
        self._ocr = None
        self._loaded = False
        self.active = {}            # category -> loaded tier
        self.errors = {}
        self._switch = threading.Lock()
        self.ready = False          # True once loading finished AND the vehicle detector works
        self.plate_ready = False    # True when the ONNX plate detector is loaded
        self.ocr_ready = False      # True once the OCR model is loaded
        self.loading_error = ""

    def load_in_background(self):
        threading.Thread(target=self._load, daemon=True).start()

    # ---- model selection -----------------------------------------------------
    def selection(self) -> dict:
        """Saved tier per category ('light' when nothing valid is saved)."""
        out = {}
        for cat, tiers in ai_models.REGISTRY.items():
            v = database.get_setting("ai_" + cat, "light")
            out[cat] = v if v in tiers else "light"
        return out

    @staticmethod
    def build(cat: str, tier: str):
        """Load one model; raises with the reason when it cannot be loaded."""
        name = ai_models.REGISTRY[cat][tier][1]
        if cat == "vehicle":
            return ai_models.OnnxVehicleDetector(name, config.VEHICLE_IMGSZ, config.CONFIDENCE_THRESHOLD,
                                                 config.VEHICLE_CLASSES)
        if cat == "plate":
            return ai_models.OnnxPlateDetector(name, config.PLATE_CONFIDENCE_THRESHOLD,
                                               imgsz=1280 if tier == "ultra" else 640)
        eng = (ocr_engine.PlateOCR if tier == "light" else ocr_engine.FastPlateEngine)(name)
        if not eng.load():
            raise RuntimeError(eng.error)
        return eng

    def apply(self, sel: dict) -> dict:
        """Hot-load the selection. A model that fails leaves the previous one running.
        -> {category: error text or ''}"""
        with self._switch:
            result = {}
            for cat, tier in sel.items():
                if self.active.get(cat) == tier:
                    result[cat] = ""
                    continue
                try:
                    model = self.build(cat, tier)
                    setattr(self, "_" + cat, model)
                    self.active[cat] = tier
                    result[cat] = ""
                    self.errors.pop(cat, None)
                except Exception as e:
                    result[cat] = self.errors[cat] = f"{type(e).__name__}: {e}"[:300]
                    ai_models.log.error("%s model '%s' not loaded: %s", cat, tier, result[cat])
            if self._vehicle is not None and self._loaded:
                self.ready = True                       # a later Apply can recover from a failed start
            self.plate_ready = self._plate is not None
            self.ocr_ready = bool(self._ocr and self._ocr.ready)
            self.loading_error = " | ".join(f"{c}: {e}" for c, e in self.errors.items())
            return result

    def device(self) -> dict:
        """Provider each loaded model is really running on."""
        out = {}
        for cat in ("vehicle", "plate", "ocr"):
            m = getattr(self, "_" + cat)
            sess = getattr(m, "sess", None) or getattr(getattr(m, "_rec", None), "model", None)
            if m is not None:
                # Never claim a GPU from the request: only a live session (or the
                # provider recorded when it was created) counts; otherwise CPU.
                out[cat] = sess.get_providers()[0] if hasattr(sess, "get_providers") else device.MODELS.get(cat, {}).get("provider", device.CPU)
        return out

    def _load(self):
        ai_models.log.info("ONNX Runtime providers: %s", ", ".join(ai_models.providers()))
        failed = {c: e for c, e in self.apply(self.selection()).items() if e}
        if failed:                                  # a saved model cannot load: keep the gate working
            self.apply({c: "light" for c in failed})
            self.errors.update({c: f"saved model failed, using Light ({e})" for c, e in failed.items()})
            self.loading_error = " | ".join(f"{c}: {e}" for c, e in self.errors.items())
        self._loaded = True
        self.ready = self._vehicle is not None   # flips last, after every model was attempted

    def detect_vehicles(self, frame: np.ndarray):
        """-> list of (box(x1,y1,x2,y2), vehicle_type, confidence)"""
        if not self.ready or self._vehicle is None:
            return []
        try:
            return self._vehicle.detect(frame)
        except Exception as e:
            ai_models.log.warning("Vehicle detection failed on this frame (%s: %s)", type(e).__name__, str(e)[:100])
            return []

    # ---- plate reading -----------------------------------------------------
    def extract_plate(self, frame: np.ndarray, box):
        """Cheap step (no OCR): vehicle box -> vehicle crop -> plate box -> plate crop.
        -> (plate_crop or None, quality 0..1)."""
        try:
            x1, y1, x2, y2 = [int(v) for v in box]
            H, W = frame.shape[:2]
            x1, y1, x2, y2 = max(0, x1), max(0, y1), min(W, x2), min(H, y2)
            veh = frame[y1:y2, x1:x2]
            if veh.size == 0 or (x2 - x1) < 40 or (y2 - y1) < 30:
                return None, 0.0
            if self._plate is not None:
                hits = self._plate.detect(veh)
                if hits:
                    (px1, py1, px2, py2), score = hits[0]
                    padx, pady = int((px2 - px1) * 0.06), int((py2 - py1) * 0.15)
                    crop = veh[max(0, py1 - pady):py2 + pady, max(0, px1 - padx):px2 + padx]
                    if crop.size:
                        return crop, plate_locator.crop_quality(crop, score, True)
                if not plate_locator.USE_FALLBACK:
                    return None, 0.0
            # no plate model, or it saw nothing: simple OpenCV finder (see plate_locator.py)
            crop, score, found = plate_locator.locate_plate(frame, box)
            return crop, plate_locator.crop_quality(crop, score, found)
        except Exception as e:
            ai_models.log.warning("Plate detection failed (%s: %s)", type(e).__name__, str(e)[:100])
            return None, 0.0

    def heavy_accuracy_enabled(self) -> bool:
        """True only when the plate or OCR model selected in Settings and
        actually loaded is Heavy/Ultra. Light/Medium keep the original path."""
        return (heavy_accuracy.is_heavy_tier(self.active.get("plate"))
                or heavy_accuracy.is_heavy_tier(self.active.get("ocr")))

    def read_plate_crop(self, crop: np.ndarray):
        """OCR a plate crop -> (plate_text or None, confidence). Never raises.

        Heavy/Ultra plate or OCR selected: also OCR an enhanced crop
        (upscale/contrast/sharpen, Fouz Khan PR #2) and keep the better read.
        Any heavy-path failure falls back to the original result. With
        Light/Medium selected this is exactly the original behaviour."""
        if not self.ocr_ready:
            return None, 0.0
        plate, conf, _ms = self._ocr.read(crop)
        if not self.heavy_accuracy_enabled():
            return plate, conf
        try:
            enhanced = heavy_accuracy.enhance_plate(crop)
            e_plate, e_conf, _e_ms = self._ocr.read(enhanced)
            e_plate = (heavy_accuracy.correct_plate_text(e_plate) or e_plate) if e_plate else None
            plate = (heavy_accuracy.correct_plate_text(plate) or plate) if plate else None
            if e_plate and (not plate or e_conf > conf):
                return e_plate, e_conf
            return plate, conf
        except Exception as e:
            ai_models.log.warning("Heavy accuracy path failed (%s: %s); using original OCR result",
                                  type(e).__name__, str(e)[:100])
            return plate, conf

    def read_plate(self, frame: np.ndarray, box):
        """Backward-compatible API: -> (plate_text or None, confidence).
        Finds the plate crop inside the vehicle box, then runs OCR on that crop only."""
        if not self.ocr_ready:
            return None, 0.0
        crop, _q = self.extract_plate(frame, box)
        if crop is None:
            return None, 0.0
        return self.read_plate_crop(crop)
