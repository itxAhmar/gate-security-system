# Copyright (c) 2026 Muhammad Ahmar. See LICENSE.
"""
plate_locator.py
Finds the number plate INSIDE an already-detected vehicle box, so OCR only ever
sees a small plate crop (never the full frame, never the whole vehicle).

No neural network here: just OpenCV edge/morphology on a downscaled vehicle
crop (a few milliseconds on a weak CPU). The PP-OCR model is a text *reader*,
not a plate *finder*, so this is the cheap piece that points it at the plate.

Also contains:
  * crop_quality()      - sharpness/size/contrast score used for best-frame selection
  * PlateCollector      - keeps the best few crops of ONE vehicle and decides when
                          OCR is worth running (so one vehicle is never OCR'd 50 times)
"""
import os
from typing import List, Optional, Tuple

import cv2
import numpy as np

# ---- tunables (env override) -----------------------------------------------
SEARCH_WIDTH = 320            # vehicle crop is shrunk to this width for the search (speed)
# Fallback: if no plate-like rectangle is found, read the lower-centre band of the vehicle.
# Set UGV_PLATE_FALLBACK=0 to disable (then "no plate found" -> plate unclear).
USE_FALLBACK = os.environ.get("UGV_PLATE_FALLBACK", "1") != "0"
MAX_OCR_PER_VEHICLE = int(os.environ.get("UGV_OCR_MAX_PER_VEHICLE", "3"))   # hard cap of OCR runs per vehicle
KEEP_BEST = 3                 # best crops remembered per vehicle
MIN_QUALITY = 0.12            # crops below this are not worth OCR
IMPROVE_FACTOR = 1.25         # OCR again only if a new crop is >=25% better than the last OCR'd one
MIN_FRAME_GAP = 2             # at least this many AI-loop frames between two OCR runs of one vehicle
EARLY_STOP_CONF = 0.85        # two agreeing reads at/above this -> stop OCR for this vehicle


def locate_plate(frame: np.ndarray, box) -> Tuple[Optional[np.ndarray], float, bool]:
    """-> (plate_crop BGR or None, locator_score 0..1, found_by_search).
    `box` is the vehicle (x1,y1,x2,y2) in frame pixels."""
    try:
        x1, y1, x2, y2 = [int(v) for v in box]
        H, W = frame.shape[:2]
        x1, y1, x2, y2 = max(0, x1), max(0, y1), min(W, x2), min(H, y2)
        bw, bh = x2 - x1, y2 - y1
        if bw < 40 or bh < 30:
            return None, 0.0, False
        veh = frame[y1:y2, x1:x2]
        scale = SEARCH_WIDTH / float(bw) if bw > SEARCH_WIDTH else 1.0
        small = cv2.resize(veh, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA) if scale < 1 else veh
        sh, sw = small.shape[:2]

        gray = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)
        gray = cv2.bilateralFilter(gray, 7, 40, 40)
        # vertical edges (plate characters) -> blobs
        sob = cv2.Sobel(gray, cv2.CV_16S, 1, 0, ksize=3)
        sob = cv2.convertScaleAbs(sob)
        _, bw_img = cv2.threshold(sob, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
        k = cv2.getStructuringElement(cv2.MORPH_RECT, (max(9, sw // 18), max(3, sh // 40)))
        bw_img = cv2.morphologyEx(bw_img, cv2.MORPH_CLOSE, k)
        bw_img = cv2.erode(bw_img, None, iterations=1)
        bw_img = cv2.dilate(bw_img, None, iterations=2)
        cnts, _ = cv2.findContours(bw_img, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)

        best, best_score = None, 0.0
        area_all = float(sw * sh)
        for c in cnts:
            x, y, w, h = cv2.boundingRect(c)
            if h < 6 or w < 20:
                continue
            ar = w / float(h)
            frac = (w * h) / area_all
            if not (0.002 <= frac <= 0.25):
                continue
            ar_ok = 1.0 if 2.0 <= ar <= 6.5 else (0.6 if 1.0 <= ar < 2.0 else 0.0)  # <2 = two-line (bike) plates
            if ar_ok == 0.0:
                continue
            fill = cv2.contourArea(c) / float(w * h)
            roi = gray[y:y + h, x:x + w]
            contrast = float(roi.std()) / 64.0
            edge_density = float((sob[y:y + h, x:x + w] > 60).mean())
            # plates sit in the lower part of a vehicle: small bonus for that
            ypos = (y + h / 2.0) / sh
            pos_bonus = 1.0 if ypos > 0.4 else 0.75
            score = ar_ok * pos_bonus * (0.35 * min(1.0, fill) + 0.35 * min(1.0, contrast) + 0.30 * min(1.0, edge_density * 3))
            if score > best_score:
                best, best_score = (x, y, w, h), score

        if best is not None and best_score >= 0.30:
            x, y, w, h = best
            px, py = int(w * 0.08), int(h * 0.20)       # small padding so edge characters survive
            ix1 = int(max(0, (x - px) / scale)); iy1 = int(max(0, (y - py) / scale))
            ix2 = int(min(bw, (x + w + px) / scale)); iy2 = int(min(bh, (y + h + py) / scale))
            crop = veh[iy1:iy2, ix1:ix2]
            if crop.size:
                return crop, min(1.0, best_score), True

        if USE_FALLBACK:   # lower-centre band of the vehicle
            fy1, fy2 = int(bh * 0.52), int(bh * 0.98)
            fx1, fx2 = int(bw * 0.10), int(bw * 0.90)
            crop = veh[fy1:fy2, fx1:fx2]
            if crop.size:
                return crop, 0.2, False
        return None, 0.0, False
    except Exception:
        return None, 0.0, False


def crop_quality(crop: Optional[np.ndarray], locator_score: float = 0.0, found: bool = True) -> float:
    """0..1. Higher = better frame for OCR (big, sharp, contrasty, found by the locator)."""
    if crop is None or crop.size == 0:
        return 0.0
    h, w = crop.shape[:2]
    if h < 8 or w < 24:
        return 0.0
    g = cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY) if crop.ndim == 3 else crop
    g = cv2.resize(g, (128, max(8, int(128 * h / w)))) if w != 128 else g   # compare sharpness at equal size
    sharp = min(1.0, cv2.Laplacian(g, cv2.CV_64F).var() / 600.0)
    contrast = min(1.0, float(g.std()) / 60.0)
    size = min(1.0, (w * h) / (110.0 * 40.0))
    q = 0.40 * sharp + 0.25 * contrast + 0.20 * size + 0.15 * locator_score
    return float(q if found else q * 0.6)


class PlateCollector:
    """Per-vehicle memory. Offer it a crop every frame (cheap); it keeps the best
    few and tells you when to run the expensive OCR."""

    def __init__(self):
        self.crops: List[Tuple[float, int, np.ndarray]] = []   # (quality, frame_no, crop) best first
        self.reads: List[Tuple[Optional[str], float]] = []     # OCR results so far
        self.ocr_runs = 0
        self.last_ocr_quality = 0.0
        self.last_ocr_frame = -999
        self.frame_no = 0
        self.done = False       # locked: no more OCR for this vehicle
        self._pending: List[Tuple[float, int, np.ndarray]] = []  # good crops not OCR'd yet

    def offer(self, crop: Optional[np.ndarray], quality: float):
        self.frame_no += 1
        if crop is None or quality < MIN_QUALITY or self.done:
            return
        item = (quality, self.frame_no, crop.copy())
        self.crops.append(item)
        self.crops.sort(key=lambda t: -t[0])
        del self.crops[KEEP_BEST:]
        self._pending.append(item)
        self._pending.sort(key=lambda t: -t[0])
        del self._pending[KEEP_BEST:]

    def next_to_ocr(self) -> Optional[np.ndarray]:
        """Return a crop worth OCR-ing now, or None. Enforces: cap per vehicle,
        spacing between runs, and 'only if clearly better than last time'."""
        if self.done or self.ocr_runs >= MAX_OCR_PER_VEHICLE or not self._pending:
            return None
        if self.frame_no - self.last_ocr_frame < MIN_FRAME_GAP:
            return None
        q, _, crop = self._pending[0]
        if self.ocr_runs > 0 and q < self.last_ocr_quality * IMPROVE_FACTOR:
            return None
        self._pending.pop(0)
        self.ocr_runs += 1
        self.last_ocr_quality = q
        self.last_ocr_frame = self.frame_no
        return crop

    def flush_next(self) -> Optional[np.ndarray]:
        """At the gate line: next best crop not OCR'd yet (respecting the cap and the
        early-stop lock). Call in a loop, adding the read after each crop, so the loop
        ends as soon as two confident reads agree."""
        if self.done or self.ocr_runs >= MAX_OCR_PER_VEHICLE or not self._pending:
            return None
        _, _, crop = self._pending.pop(0)
        self.ocr_runs += 1
        return crop

    def add_read(self, plate: Optional[str], conf: float):
        self.reads.append((plate, conf))
        good = [p for p, c in self.reads if p and c >= EARLY_STOP_CONF]
        if len(good) >= 2 and len(set(good)) == 1:
            self.done = True     # two confident, agreeing reads -> stop spending CPU on this vehicle
