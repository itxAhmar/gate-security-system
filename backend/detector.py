# Copyright (c) 2026 Muhammad Ahmar. See LICENSE.
"""
detector.py
Vehicle detection + plate reading with ONNX Runtime: GPU when a working GPU provider is found (device.py), otherwise CPU.
No PyTorch, no Ultralytics package.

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

# A GPU is only hidden when the administrator chose UGV_DEVICE=cpu (see device.py / docs/GPU.md).
import config as _cfg
if _cfg.DEVICE == "cpu":
    os.environ.setdefault("CUDA_VISIBLE_DEVICES", "")

import ai_models
import config
import device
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
        self._ocr = ocr_engine.PlateOCR()
        self.ready = False          # True once loading finished AND the vehicle detector works
        self.plate_ready = False    # True when the ONNX plate detector is loaded
        self.ocr_ready = False      # True once the OCR model is loaded
        self.loading_error = ""

    def load_in_background(self):
        threading.Thread(target=self._load, daemon=True).start()

    def _load(self):
        errors = []
        log = ai_models.log
        log.info("AI device setting: %s | ONNX Runtime providers available: %s", config.DEVICE, ", ".join(device.available_providers()) or "none")
        try:
            t0 = time.perf_counter()
            self._vehicle = ai_models.OnnxVehicleDetector(config.VEHICLE_MODEL, config.VEHICLE_IMGSZ,
                                                          config.CONFIDENCE_THRESHOLD, config.VEHICLE_CLASSES)
            log.info("Vehicle Model: YOLO Nano (%s, input %dx%d, classes: %s) | %.2fs",
                     self._vehicle.name, self._vehicle.size[1], self._vehicle.size[0],
                     ",".join(config.VEHICLE_CLASSES), time.perf_counter() - t0)
        except Exception as e:
            errors.append(f"Vehicle model: {type(e).__name__}: {e}")
            log.error("Vehicle model could NOT be loaded (%s). No vehicles will be detected.", e)
        try:
            t0 = time.perf_counter()
            self._plate = ai_models.OnnxPlateDetector(config.PLATE_MODEL, config.PLATE_CONFIDENCE_THRESHOLD)
            self.plate_ready = True
            log.info("Plate Model: YOLOv9-tiny plate detector (%s, input %dx%d) | %.2fs",
                     self._plate.name, self._plate.size[1], self._plate.size[0], time.perf_counter() - t0)
        except Exception as e:
            errors.append(f"Plate model: {type(e).__name__}: {e}")
            log.warning("Plate detector could NOT be loaded (%s). Using the simple OpenCV plate finder instead.", e)
        # OCR loads independently: if it fails, vehicles are still detected
        # and plates simply show as "unclear" instead of crashing the system.
        self.ocr_ready = self._ocr.load()
        if self.ocr_ready:
            log.info("OCR Model: PP-OCRv5 Mobile (%s)", config.OCR_MODEL)
        else:
            errors.append(f"OCR: {self._ocr.error}")
        self.loading_error = " | ".join(errors)
        sm = device.summary()
        for role, m in sm["models"].items():
            log.info("Running %s on: %s%s", role, m["provider"], " (GPU)" if m["gpu"] else " (CPU)")
        if not sm["gpu_active"]:
            log.info("AI is running on the CPU%s", "" if sm["gpu_available"] or config.DEVICE == "cpu" else " (no usable GPU provider found, see docs/GPU.md)")
        # `ready` flips last, after every model was attempted, so no vehicle can cross
        # the line while OCR is still loading.
        self.ready = self._vehicle is not None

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

    def read_plate_crop(self, crop: np.ndarray):
        """OCR a plate crop -> (plate_text or None, confidence). Never raises."""
        if not self.ocr_ready:
            return None, 0.0
        plate, conf, _ms = self._ocr.read(crop)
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
