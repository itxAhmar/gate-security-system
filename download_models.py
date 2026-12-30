# Copyright (c) 2026 Muhammad Ahmar. See LICENSE.
"""
download_models.py - fetch every AI model once (needs internet), so the app can run fully offline later.

    python download_models.py

Vehicle (YOLO11n) and plate (YOLOv9-t) models are already in models/, this only re-downloads them if missing.
The OCR model en_PP-OCRv5_mobile_rec is downloaded into models/ on first use.
"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "backend"))
import ai_models
import config
import ocr_engine

ok = True
for name in (config.VEHICLE_MODEL, config.PLATE_MODEL):
    try:
        print("OK  ", ai_models.ensure_model_file(name))
    except Exception as e:
        ok = False
        print("FAIL", name, "-", e)

eng = ocr_engine.PlateOCR()
if eng.load():
    print("OK   OCR model", config.OCR_MODEL, "ready in", config.MODELS_DIR)
else:
    ok = False
    print("FAIL OCR model:", eng.error)
    print("     Check the internet connection, or place en_PP-OCRv5_rec_mobile.onnx")
    print("     manually in the models folder (see the note at the end).")
if "--all" in sys.argv:          # the other six selectable models
    import detector
    for cat, tiers in ai_models.REGISTRY.items():
        for tier in ("medium", "heavy"):
            try:
                detector.Detector.build(cat, tier)
                print("OK  ", cat, tiers[tier][0])
            except Exception as e:
                ok = False
                print("FAIL", cat, tiers[tier][0], "-", e)
if ok:
    print("\nAll models ready - the app can now run offline.")
else:
    print("\nSome models are missing (see above).")
    print("The download failed or timed out - this usually means the internet/firewall")
    print("on this PC is blocking GitHub or ModelScope (for example WinError 10060")
    print("or an SSL certificate error). Either fix the internet connection and run")
    print("this script again, or place the model files manually in the models folder:")
    print("  " + config.MODELS_DIR)
    print("with these exact filenames (download them, or a models pack, on another")
    print("computer/phone and copy them in):")
    print("  yolo11n.onnx")
    print("  yolo-v9-t-384-license-plates-end2end.onnx")
    print("  en_PP-OCRv5_rec_mobile.onnx")
    print("Then run this script again - files already in models/ are used as-is")
    print("and nothing is downloaded.")
sys.exit(0 if ok else 1)
