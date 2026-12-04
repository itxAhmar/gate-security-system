#!/usr/bin/env python3
# Copyright (c) 2026 Muhammad Ahmar. See LICENSE.
"""
tools/benchmark_ai.py - time the vehicle and plate models on one picture, on the CPU and then with UGV_DEVICE=auto.
    python tools/benchmark_ai.py [picture.jpg]
Prints the provider that ONNX Runtime REALLY used for each run. If no GPU is usable both runs show the CPU (and say so).
"""
import json
import os
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CODE = r'''
import sys, time, json, cv2, numpy as np
sys.path.insert(0, %r)
import ai_models, config, device
img = cv2.imread(sys.argv[1]) if len(sys.argv) > 1 and sys.argv[1] else None
if img is None:
    img = np.random.RandomState(1).randint(0, 255, (720, 1280, 3), np.uint8)
import detector
d = detector.Detector(); d._load()
for _ in range(3): d.detect_vehicles(img)
t = time.perf_counter(); N = 30
for _ in range(N): d.detect_vehicles(img)
ms = (time.perf_counter() - t) / N * 1000
print(json.dumps({"vehicle_ms": round(ms, 1), "providers": {k: v["provider"] for k, v in device.MODELS.items()}}))
''' % os.path.join(ROOT, "backend")


def run(device_setting, pic):
    env = dict(os.environ, UGV_DEVICE=device_setting, UGV_SKIP_MAINTENANCE="1")
    p = subprocess.run([sys.executable, "-c", CODE, pic or ""], env=env, capture_output=True, text=True, cwd=ROOT)
    line = [l for l in p.stdout.splitlines() if l.startswith("{")]
    return json.loads(line[-1]) if line else {"error": (p.stderr or p.stdout)[-400:]}


if __name__ == "__main__":
    pic = sys.argv[1] if len(sys.argv) > 1 else ""
    for setting in ("cpu", "auto"):
        print(f"UGV_DEVICE={setting:5}", run(setting, pic))
