# Copyright (c) 2026 Muhammad Ahmar. See LICENSE.
"""Heavy-accuracy wiring (Fouz Khan PR #2): active ONLY when the plate or OCR
model selected in Settings is Heavy/Ultra. Light/Medium must behave exactly
as the original pipeline, and any heavy-path error falls back safely."""
import numpy as np
import pytest
from conftest import new_frame

import ai_models
import database
import detector as detector_mod
import heavy_accuracy
import main


class FakeOCR:
    ready = True

    def __init__(self, results):
        self.results = list(results)
        self.calls = 0

    def read(self, crop):
        self.calls += 1
        return self.results.pop(0)


def make_detector(active, ocr_results):
    det = detector_mod.Detector()
    det.active = dict(active)
    det._ocr = FakeOCR(ocr_results)
    det.ocr_ready = True
    return det


def crop():
    return np.full((40, 160, 3), 200, np.uint8)


# ---- gate -----------------------------------------------------------------
@pytest.mark.parametrize("active,expected", [
    ({"vehicle": "light", "plate": "light", "ocr": "light"}, False),
    ({"vehicle": "heavy", "plate": "medium", "ocr": "medium"}, False),
    ({"vehicle": "light", "plate": "heavy", "ocr": "light"}, True),
    ({"vehicle": "light", "plate": "light", "ocr": "heavy"}, True),
    ({"vehicle": "light", "plate": "ultra", "ocr": "light"}, True),
    ({}, False),
])
def test_heavy_gate_only_on_plate_or_ocr_heavy(active, expected):
    assert make_detector(active, []).heavy_accuracy_enabled() is expected


def test_light_medium_path_is_original_single_ocr_call():
    det = make_detector({"plate": "medium", "ocr": "medium"}, [("LEA-1234", 0.9, 1.0)])
    assert det.read_plate_crop(crop()) == ("LEA-1234", 0.9)
    assert det._ocr.calls == 1


def test_heavy_path_uses_enhanced_read_when_better():
    det = make_detector({"plate": "heavy", "ocr": "heavy"},
                        [(None, 0.4, 1.0), ("LEA-1234", 0.92, 1.0)])
    assert det.read_plate_crop(crop()) == ("LEA-1234", 0.92)
    assert det._ocr.calls == 2


def test_heavy_path_keeps_original_when_enhanced_is_worse():
    det = make_detector({"plate": "heavy", "ocr": "heavy"},
                        [("LEA-1234", 0.95, 1.0), ("LEA-1239", 0.60, 1.0)])
    assert det.read_plate_crop(crop()) == ("LEA-1234", 0.95)


def test_heavy_path_error_falls_back_to_original(monkeypatch):
    det = make_detector({"plate": "ultra", "ocr": "heavy"}, [("LEA-1234", 0.9, 1.0)])
    monkeypatch.setattr(heavy_accuracy, "enhance_plate",
                        lambda c: (_ for _ in ()).throw(RuntimeError("boom")))
    assert det.read_plate_crop(crop()) == ("LEA-1234", 0.9)


# ---- helpers ---------------------------------------------------------------
def test_enhance_plate_upscales_and_keeps_colour():
    out = heavy_accuracy.enhance_plate(crop())
    assert out.shape[1] == 320 and out.ndim == 3


def test_correct_plate_text_and_fuzzy_suggestion():
    assert heavy_accuracy.correct_plate_text("LEA1234") == "LEA-1234"
    assert heavy_accuracy.correct_plate_text("LEA-21-1234") == "LEA-21-1234"
    sug = heavy_accuracy.fuzzy_suggestion("LEA-1239", ["LEA-1234", "ABC-9999"])
    assert sug["plate"] == "LEA-1234" and sug["similarity"] >= 0.8
    assert heavy_accuracy.fuzzy_suggestion("XYZ-0000", ["LEA-1234"]) is None
    assert heavy_accuracy.is_low_confidence(0.5) is True
    assert heavy_accuracy.is_low_confidence(0.9) is False


def test_ultra_plate_tier_registered_with_download():
    label, fname = ai_models.REGISTRY["plate"]["ultra"]
    assert "YOLO11x" in label and fname == "license-plate-finetune-v1x.onnx"
    assert ai_models._DOWNLOADS[fname].startswith("https://huggingface.co/")


# ---- crossing: suggestion/warning only in Heavy, never auto-match ----------
def _seed_vehicle(admin, plate):
    if database.find_vehicle(plate, active_only=False):
        return
    r = admin.post("/api/faculty", json={"full_name": "Heavy Test Owner", "employee_id": "HEV-1",
                                         "department": "Test", "designation": "Staff",
                                         "vehicles": [{"plate": plate, "type": "Car"}]})
    assert r.status_code == 200, r.text


def test_crossing_heavy_suggests_but_does_not_match(admin, monkeypatch):
    _seed_vehicle(admin, "HEV-4321")
    monkeypatch.setattr(main.detector_obj, "active", {"plate": "heavy", "ocr": "heavy"})
    seen = {}
    main.handle_crossing("HEV-4329", "Car", 0.60, new_frame(), (200, 100, 450, 300), None,
                         "ENTRY", "camera", 5, seen, 45)
    ev = database.query_events(limit=1)[0][0]
    assert ev["plate"] == "HEV-4329" and ev["status"] == "UNKNOWN"     # never auto-matched
    alerts = database.list_alerts(limit=5)
    notes = " ".join(a.get("note") or "" for a in alerts)
    assert "HEV-4321" in notes and "not an automatic match" in notes
    assert "Low-confidence" in notes


def test_crossing_light_has_no_heavy_suggestion(admin, monkeypatch):
    monkeypatch.setattr(main.detector_obj, "active", {"plate": "light", "ocr": "light"})
    seen = {}
    main.handle_crossing("HEV-4328", "Car", 0.60, new_frame(), (200, 100, 450, 300), None,
                         "ENTRY", "camera", 5, seen, 45)
    ev = database.query_events(limit=1)[0][0]
    assert ev["plate"] == "HEV-4328" and ev["status"] == "UNKNOWN"
    alerts = database.list_alerts(limit=5)
    notes = " ".join(a.get("note") or "" for a in alerts if a.get("event_id") == ev["id"])
    assert "Heavy accuracy suggestion" not in notes and "Low-confidence" not in notes
