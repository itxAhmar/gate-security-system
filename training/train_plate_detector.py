# Copyright (c) 2026 Muhammad Ahmar. See LICENSE.
"""
train_plate_detector.py - OPTIONAL, run on Kaggle / Colab / a GPU PC, NOT on the gate computer.
Trains a one-class licence-plate detector and exports it as ONNX in a layout NPRS accepts.

    pip install ultralytics
    python train_plate_detector.py --data data.yaml --epochs 80 --imgsz 640

Result: runs/plate/weights/best.onnx  ->  check it with:  python tools/models.py verify best.onnx --role plate
(see docs/TRAINING.md). Ultralytics is AGPL-3.0: it is used only here, never inside the NPRS application.
"""
import argparse

from ultralytics import YOLO

ap = argparse.ArgumentParser()
ap.add_argument("--data", default="data.yaml")
ap.add_argument("--model", default="yolo11n.pt", help="starting weights: yolo11n.pt (fast) or yolo11s.pt (more accurate)")
ap.add_argument("--epochs", type=int, default=80)
ap.add_argument("--imgsz", type=int, default=640)
ap.add_argument("--batch", type=int, default=16)
a = ap.parse_args()

model = YOLO(a.model)
model.train(data=a.data, epochs=a.epochs, imgsz=a.imgsz, batch=a.batch, project="runs", name="plate", patience=20, exist_ok=True)
metrics = model.val(data=a.data, split="test" if "test:" in open(a.data).read() else "val")
print("mAP50:", metrics.box.map50, " mAP50-95:", metrics.box.map)
# static 1x3xSxS input, opset 12, NMS NOT embedded -> output [1, 5, N]; NPRS decodes it and applies its own NMS
path = model.export(format="onnx", imgsz=a.imgsz, opset=12, simplify=True, dynamic=False, nms=False)
print("Exported:", path)
