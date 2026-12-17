# Copyright (c) 2026 Muhammad Ahmar. See LICENSE.
"""Heavy-accuracy helpers contributed by Fouz Khan (PR #2), wired in safely.

These helpers are used ONLY when the plate or OCR model selected in Settings
is Heavy/Ultra. With Light/Medium selected the original pipeline is untouched.
Every helper is fail-safe: callers fall back to the original OCR result, and a
fuzzy suggestion never changes a plate, a status, or an owner by itself. The
guard still makes the Allow / Refer / Refuse decision.
"""
import difflib
import re

import plates

HEAVY_TIERS = {"heavy", "ultra"}
LOW_CONFIDENCE_THRESHOLD = 0.75

_TO_DIGIT = {"O": "0", "Q": "0", "I": "1", "L": "1", "Z": "2", "S": "5",
             "G": "6", "B": "8", "A": "4", "T": "7"}
_TO_LETTER = {"0": "O", "1": "I", "2": "Z", "5": "S", "6": "G", "8": "B",
              "4": "A", "7": "T"}


def is_heavy_tier(tier) -> bool:
    return str(tier or "").lower() in HEAVY_TIERS


def enhance_plate(crop, target_width=320):
    """Upscale + local contrast + sharpen a plate crop before OCR.

    Raises on unusable input so the caller can fall back to the original crop.
    """
    import cv2

    if crop is None or getattr(crop, "size", 0) == 0 or crop.ndim < 2:
        raise ValueError("empty plate crop")
    img = crop
    h, w = img.shape[:2]
    if h < 4 or w < 8:
        raise ValueError("plate crop too small")
    if w < target_width:
        scale = target_width / max(w, 1)
        img = cv2.resize(img, (target_width, max(1, int(h * scale))),
                         interpolation=cv2.INTER_CUBIC)
    if img.ndim == 3 and img.shape[2] == 4:
        img = cv2.cvtColor(img, cv2.COLOR_BGRA2BGR)
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY) if img.ndim == 3 else img
    clahe = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8))
    gray = clahe.apply(gray)
    blur = cv2.GaussianBlur(gray, (0, 0), 3)
    sharp = cv2.addWeighted(gray, 1.8, blur, -0.8, 0)
    return cv2.cvtColor(sharp, cv2.COLOR_GRAY2BGR)


def correct_plate_text(text):
    """Pakistani letters-then-digits correction -> canonical plate or None.

    Clean reads are returned unchanged (plates.normalize_ocr already agrees).
    """
    cleaned = plates.clean(text)
    if not cleaned:
        return None
    direct = plates.normalize_ocr(cleaned)
    if direct:
        return direct
    m = re.match(r"^([A-Z0-9]{1,3})([A-Z0-9]{2,6})$", cleaned)
    if not m:
        return None
    letters = "".join(_TO_LETTER.get(c, c) for c in m.group(1))
    digits = "".join(_TO_DIGIT.get(c, c) for c in m.group(2))
    return plates.normalize(letters + digits)


def fuzzy_suggestion(plate_text, registered_plates, cutoff=0.80):
    """Closest registered plate for a one-character misread, or None.

    Suggestion only: this never rewrites the read plate or matches a vehicle.
    Returns {"plate": ..., "similarity": 0..1} for the single best candidate.
    """
    target = plates.clean(plate_text)
    if not target:
        return None
    best_plate, best_ratio, second_ratio = None, 0.0, 0.0
    for registered in registered_plates or []:
        candidate = plates.clean(registered)
        if not candidate or candidate == target:
            continue
        ratio = difflib.SequenceMatcher(None, target, candidate).ratio()
        if ratio > best_ratio:
            second_ratio = best_ratio
            best_plate, best_ratio = registered, ratio
        elif ratio > second_ratio:
            second_ratio = ratio
    # Require a clear winner so the guard is not handed an ambiguous guess.
    if best_plate and best_ratio >= cutoff and best_ratio > second_ratio:
        return {"plate": best_plate, "similarity": round(best_ratio, 3)}
    return None


def is_low_confidence(confidence, threshold=LOW_CONFIDENCE_THRESHOLD) -> bool:
    try:
        return float(confidence or 0.0) < threshold
    except (TypeError, ValueError):
        return True
