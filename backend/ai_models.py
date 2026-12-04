# Copyright (c) 2026 Muhammad Ahmar. See LICENSE.
"""
ai_models.py
The two detection models of the pipeline, both as ONNX files run by ONNX Runtime
(GPU when device.py finds a working GPU provider, otherwise CPU). No PyTorch, no Ultralytics package.

  OnnxVehicleDetector : YOLO11n (nano) -> car / motorcycle / bus / truck boxes
  OnnxPlateDetector   : YOLOv9-tiny (384px) -> number-plate box, used ONLY on a vehicle crop

Both return plain Python tuples so detector.py / main.py / tracker.py stay unchanged.
Missing model files are downloaded once from GitHub (first run only) and then used offline.
"""
import logging
import os
import time
from typing import List, Optional, Tuple

import cv2
import numpy as np

import config
import device

log = logging.getLogger("ugv.ai")
if not log.handlers:
    import sys
    _h = logging.StreamHandler(sys.stdout)
    _h.setFormatter(logging.Formatter("[AI] %(asctime)s %(levelname)s %(message)s", "%H:%M:%S"))
    log.addHandler(_h)
    log.setLevel(logging.INFO)
    log.propagate = False

# COCO ids used by the vehicle model, and the type names the rest of the software already uses
# (the dashboard/database know Car / Bike / Van, so bus + truck are reported as "Van" as before).
COCO_IDS = {"car": 2, "motorcycle": 3, "bus": 5, "truck": 7}
TYPE_NAME = {2: "Car", 3: "Bike", 5: "Van", 7: "Van"}


def ensure_model_file(name_or_path: str, role: str = "") -> str:
    """Path of a usable model file. Order: the configured file -> a compatible file already in models/ (no duplicate download)
    -> a verified download from the trusted source (required models only, if allowed) -> a clear error with instructions."""
    import model_manager
    return model_manager.resolve(name_or_path, role)


def _session(path: str, role: str = "model"):
    return device.create_session(path, role)


def _letterbox(img: np.ndarray, size_hw: Tuple[int, int]):
    """Resize keeping aspect ratio and pad to size_hw (grey). -> image, scale, (pad_x, pad_y)"""
    h, w = img.shape[:2]
    th, tw = size_hw
    r = min(th / h, tw / w)
    nw, nh = int(round(w * r)), int(round(h * r))
    if (nw, nh) != (w, h):
        img = cv2.resize(img, (nw, nh), interpolation=cv2.INTER_LINEAR)
    dw, dh = (tw - nw) / 2.0, (th - nh) / 2.0
    top, bottom = int(round(dh - 0.1)), int(round(dh + 0.1))
    left, right = int(round(dw - 0.1)), int(round(dw + 0.1))
    img = cv2.copyMakeBorder(img, top, bottom, left, right, cv2.BORDER_CONSTANT, value=(114, 114, 114))
    return img, r, (dw, dh)


def _to_tensor(img_bgr: np.ndarray) -> np.ndarray:
    x = img_bgr[:, :, ::-1].transpose(2, 0, 1)            # BGR->RGB, HWC->CHW
    return np.ascontiguousarray(x, dtype=np.float32)[None] / 255.0


# ---------------------------------------------------------------------------
class OnnxVehicleDetector:
    """YOLO11n (or YOLOv8n) exported to ONNX. Output [1, 84, N]: 4 box values + 80 class scores."""

    def __init__(self, model: str, imgsz: int, conf: float, classes: List[str]):
        self.path = ensure_model_file(model, "vehicle")
        self.sess = _session(self.path, "vehicle")
        self.input_name = self.sess.get_inputs()[0].name
        shp = self.sess.get_inputs()[0].shape
        # fixed-size exports keep their own size; dynamic ones use VEHICLE_IMGSZ
        self.size = (int(shp[2]), int(shp[3])) if isinstance(shp[2], int) and isinstance(shp[3], int) else (imgsz, imgsz)
        self.conf = conf
        self.class_ids = [COCO_IDS[c] for c in classes if c in COCO_IDS] or list(COCO_IDS.values())
        self.name = os.path.basename(self.path)
        self.sess.run(None, {self.input_name: np.zeros((1, 3, *self.size), np.float32)})   # warm-up

    def detect(self, frame: np.ndarray):
        """-> list of ((x1,y1,x2,y2), 'Car'|'Bike'|'Van', confidence)"""
        img, r, (dw, dh) = _letterbox(frame, self.size)
        t0 = time.perf_counter()
        out = self.sess.run(None, {self.input_name: _to_tensor(img)})[0]
        device.record("vehicle", (time.perf_counter() - t0) * 1000)
        pred = out[0].T                                   # (N, 84)
        scores = pred[:, 4:][:, self.class_ids]           # only the classes we care about
        best = scores.argmax(1)
        conf = scores[np.arange(len(scores)), best]
        keep = conf >= self.conf
        if not keep.any():
            return []
        pred, conf, best = pred[keep], conf[keep], best[keep]
        cx, cy, w, h = pred[:, 0], pred[:, 1], pred[:, 2], pred[:, 3]
        boxes_xywh = np.stack([cx - w / 2, cy - h / 2, w, h], 1)
        idx = cv2.dnn.NMSBoxes(boxes_xywh.tolist(), conf.tolist(), self.conf, 0.5)
        H, W = frame.shape[:2]
        res = []
        for i in np.array(idx).flatten():
            x, y, bw, bh = boxes_xywh[i]
            x1 = int(max(0, (x - dw) / r)); y1 = int(max(0, (y - dh) / r))
            x2 = int(min(W - 1, (x + bw - dw) / r)); y2 = int(min(H - 1, (y + bh - dh) / r))
            if x2 - x1 < 8 or y2 - y1 < 8:
                continue
            res.append(((x1, y1, x2, y2), TYPE_NAME[self.class_ids[int(best[i])]], float(conf[i])))
        return res


# ---------------------------------------------------------------------------
def decode_yolo_plate(pred: np.ndarray, conf: float, iou: float = 0.5):
    """Ultralytics-style export [1, 4+nc, N] (cx,cy,w,h,class scores...) -> [(x1,y1,x2,y2,score)] in model-input pixels, after NMS.
    This is what `model.export(format="onnx")` of a plate detector trained on Kaggle/Colab produces."""
    p = np.asarray(pred)
    p = p[0] if p.ndim == 3 else p
    if p.shape[0] < p.shape[1]:
        p = p.T                                                   # -> [N, 4+nc]
    scores = p[:, 4:].max(axis=1)
    keep = scores >= conf
    p, scores = p[keep], scores[keep]
    if len(p) == 0:
        return []
    boxes = np.stack([p[:, 0] - p[:, 2] / 2, p[:, 1] - p[:, 3] / 2, p[:, 2], p[:, 3]], axis=1)
    idx = cv2.dnn.NMSBoxes(boxes.tolist(), scores.tolist(), conf, iou)
    return [(float(boxes[i][0]), float(boxes[i][1]), float(boxes[i][0] + boxes[i][2]), float(boxes[i][1] + boxes[i][3]), float(scores[i]))
            for i in np.array(idx).reshape(-1)]


class OnnxPlateDetector:
    """Licence-plate detector. Two ONNX layouts are understood:
      * end-to-end (default YOLOv9-tiny): rows [batch_id, x1, y1, x2, y2, class_id, score], NMS already inside;
      * Ultralytics export [1, 4+nc, N] (what you get after training your own plate model): decoded here with NMS."""

    def __init__(self, model: str, conf: float):
        self.path = ensure_model_file(model, "plate")
        self.sess = _session(self.path, "plate")
        self.input_name = self.sess.get_inputs()[0].name
        self.output_name = self.sess.get_outputs()[0].name
        shp = self.sess.get_inputs()[0].shape
        oshp = self.sess.get_outputs()[0].shape
        self.mode = "end2end" if len(oshp) == 2 else "yolo"
        self.size = (int(shp[2]), int(shp[3]))
        self.conf = conf
        self.name = os.path.basename(self.path)
        self.sess.run(None, {self.input_name: np.zeros((1, 3, *self.size), np.float32)})   # warm-up

    def detect(self, vehicle_crop: np.ndarray):
        """-> list of ((x1,y1,x2,y2) in crop pixels, confidence), best first."""
        if vehicle_crop is None or vehicle_crop.size == 0:
            return []
        img, r, (dw, dh) = _letterbox(vehicle_crop, self.size)
        t0 = time.perf_counter()
        rows = np.asarray(self.sess.run([self.output_name], {self.input_name: _to_tensor(img)})[0])
        device.record("plate", (time.perf_counter() - t0) * 1000)
        H, W = vehicle_crop.shape[:2]
        out = []
        if self.mode == "yolo":
            cand = [(bx1, by1, bx2, by2, sc) for bx1, by1, bx2, by2, sc in decode_yolo_plate(rows, self.conf)]
        else:
            cand = [(row[1], row[2], row[3], row[4], float(row[6])) for row in rows.reshape(-1, rows.shape[-1])]
        for bx1, by1, bx2, by2, score in cand:
            if score < self.conf:
                continue
            x1 = int(max(0, (bx1 - dw) / r)); y1 = int(max(0, (by1 - dh) / r))
            x2 = int(min(W, (bx2 - dw) / r)); y2 = int(min(H, (by2 - dh) / r))
            if x2 - x1 >= 12 and y2 - y1 >= 6:
                out.append(((x1, y1, x2, y2), score))
        out.sort(key=lambda t: -t[1])
        return out
