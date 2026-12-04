# Copyright (c) 2026 Muhammad Ahmar. See LICENSE.
"""
download_models.py - fetch the AI models NPRS needs (needs internet once), so the app can then run fully offline.

    python download_models.py              # only the REQUIRED models that are missing (vehicle, plate, OCR)
    python download_models.py --status     # what is present / missing / reusable, no download
    python download_models.py --optional yolo11s     # one optional model (see docs/MODELS.md)

Existing files are never downloaded again, and a compatible file that you already placed in models/ (even under another
name) is reused. Every download is checked for size and SHA-256 and test-loaded before it is kept.
Same tool with more options: python tools/models.py --help
"""
import os
import runpy
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.argv = [os.path.join(HERE, "tools", "models.py")] + (["status"] if "--status" in sys.argv else ["download"] + [a for a in sys.argv[1:] if a != "--status"])
runpy.run_path(os.path.join(HERE, "tools", "models.py"), run_name="__main__")
