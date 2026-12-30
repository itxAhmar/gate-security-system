# Copyright (c) 2026 Muhammad Ahmar. See LICENSE.
"""
download_models.py - fetch every AI model once (needs internet), so the app can run fully offline later.

    python download_models.py          # downloads ALL models by itself
    python download_models.py --light  # only the 3 Light models

By default every selectable model downloads automatically into models/:
Vehicle Light/Medium/Heavy, Plate Light/Medium/Heavy/Ultra and
OCR Light/Medium/Heavy, plus the OCR config (.yaml) files. Files already
present in models/ are used as-is and are not downloaded again. Models are
not committed to the Git repository; they download on first run.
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
if "--light" not in sys.argv:    # default (and --all): every other selectable model
    import urllib.request
    for name in ("yolo11s.onnx", "yolo11m.onnx",
                 "license-plate-finetune-v1s.onnx", "license-plate-finetune-v1m.onnx",
                 "license-plate-finetune-v1x.onnx",          # Plate Ultra
                 "cct_xs_v2_global.onnx", "cct_s_v2_global.onnx"):
        try:
            print("OK  ", ai_models.ensure_model_file(name))
        except Exception as e:
            ok = False
            print("FAIL", name, "-", e)
    for name in ("cct_xs_v2_global_plate_config.yaml", "cct_s_v2_global_plate_config.yaml"):
        path = os.path.join(config.MODELS_DIR, name)
        try:
            if not (os.path.isfile(path) and os.path.getsize(path) > 100):
                os.makedirs(config.MODELS_DIR, exist_ok=True)
                urllib.request.urlretrieve(ai_models._DOWNLOADS[name], path + ".part")
                os.replace(path + ".part", path)
            print("OK  ", path)
        except Exception as e:
            ok = False
            print("FAIL", name, "-", e)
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
    for _f in ("yolo11n.onnx", "yolo11s.onnx", "yolo11m.onnx",
               "yolo-v9-t-384-license-plates-end2end.onnx",
               "license-plate-finetune-v1s.onnx", "license-plate-finetune-v1m.onnx",
               "license-plate-finetune-v1x.onnx", "en_PP-OCRv5_rec_mobile.onnx",
               "cct_xs_v2_global.onnx", "cct_xs_v2_global_plate_config.yaml",
               "cct_s_v2_global.onnx", "cct_s_v2_global_plate_config.yaml"):
        print("  " + _f)
    print("Then run this script again - files already in models/ are used as-is")
    print("and nothing is downloaded.")
sys.exit(0 if ok else 1)
