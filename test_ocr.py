# Copyright (c) 2026 Muhammad Ahmar. See LICENSE.
"""
test_ocr.py - self-test for the lightweight CPU AI pipeline.

  python test_ocr.py                 -> offline checks (text cleanup, voting, plate finder,
                                        best-crop logic) + loads the OCR model
  python test_ocr.py photo.jpg       -> also runs the FULL pipeline on a photo:
                                        YOLO nano vehicles -> plate detector -> OCR, with timings.
                                        (a tight plate crop image is read directly by the OCR)

Exit code 0 = all checks passed.
"""
import os
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "backend"))

import cv2
import numpy as np

import ocr_engine
import plate_locator

failed = 0


def check(name, cond, extra=""):
    global failed
    print(("PASS  " if cond else "FAIL  ") + name + (f"  {extra}" if extra else ""))
    if not cond:
        failed += 1


def fake_plate(text="LEA-4521", w=300, h=90):
    img = np.full((h, w, 3), 255, np.uint8)
    cv2.rectangle(img, (2, 2), (w - 3, h - 3), (0, 0, 0), 3)
    cv2.putText(img, text, (18, int(h * 0.7)), cv2.FONT_HERSHEY_DUPLEX, 1.9, (0, 0, 0), 4, cv2.LINE_AA)
    return img


print("== 1. text normalization ==")
n = ocr_engine.normalize_ocr_plate
check("spaces removed", n(" lea 4521 ") == "LEA-4521")
check("O in digit part -> 0", n("RIP77O") == "RIP-770")
check("RIP-778 not corrupted", n("RIP-778") == "RIP-778")
check("5 in letter part -> S", n("5LA1234") == "SLA-1234")
check("1-letter bike plate", n("A1234") == "A-1234")
check("garbage rejected", n("HELLO WORLD") is None and n("12") is None)

print("== 2. multi-frame combine ==")
p, c = ocr_engine.combine_reads([("LEA-4521", 0.9), ("LEA-4521", 0.8), ("LEA-4S21", 0.6)])
check("majority wins", p == "LEA-4521", f"-> {p} {c}")
p, c = ocr_engine.combine_reads([("ABC-1234", 0.7), ("A8C-1234", 0.6), ("ABC-1Z34", 0.65), ("XBC-1234", 0.4)])
check("character vote repairs mixed reads", p == "ABC-1234", f"-> {p} {c}")
check("empty -> None", ocr_engine.combine_reads([(None, 0.0)]) == (None, 0.0))

print("== 3. plate finder on a synthetic vehicle ==")
frame = np.full((480, 640, 3), 90, np.uint8)
cv2.rectangle(frame, (150, 100), (500, 420), (60, 60, 160), -1)            # "car body"
plate = fake_plate()
frame[330:420, 190:490] = plate
crop, score, found = plate_locator.locate_plate(frame, (150, 100, 500, 420))
check("plate crop returned", crop is not None and crop.size > 0)
check("found by search (not fallback)", found, f"score={score:.2f}")
if crop is not None:
    check("crop is small, not the full vehicle", crop.shape[0] * crop.shape[1] < 0.3 * 350 * 320, str(crop.shape))
check("invalid box handled", plate_locator.locate_plate(frame, (0, 0, 5, 5))[0] is None)
check("blank crop quality is 0", plate_locator.crop_quality(None) == 0.0)

print("== 4. best-crop / OCR budget ==")
col = plate_locator.PlateCollector()
runs = 0
for i in range(40):                                  # 40 frames of the same vehicle
    q = 0.4 + 0.01 * i
    col.offer(fake_plate(), q)
    if col.next_to_ocr() is not None:
        runs += 1
check(f"OCR runs capped ({runs} of 40 frames)", runs <= plate_locator.MAX_OCR_PER_VEHICLE)
col2 = plate_locator.PlateCollector()
col2.add_read("LEA-4521", 0.95); col2.add_read("LEA-4521", 0.92)
check("2 confident agreeing reads -> locked", col2.done)

print("== 5. load OCR model (CPU) ==")
eng = ocr_engine.PlateOCR()
t0 = time.time()
ok = eng.load()
check(f"model '{ocr_engine.MODEL_NAME}' loaded", ok, f"({time.time() - t0:.1f}s) {eng.error}")
if ok:
    p, c, ms = eng.read(fake_plate())
    print(f"      synthetic plate read -> {p}  conf={c:.2f}  {ms:.0f} ms  (synthetic font; real plates differ)")
    check("invalid crop does not crash", eng.read(np.zeros((0, 0, 3), np.uint8))[0] is None and eng.read(None)[0] is None)

if len(sys.argv) > 1:
    print("== 6. your image: full pipeline ==")
    img = cv2.imread(sys.argv[1])
    if img is None:
        print("Could not open image:", sys.argv[1]); sys.exit(2)
    h, w = img.shape[:2]
    if w / h > 2.0 and h < 250:                       # looks like a plate crop already
        p, c, ms = eng.read(img) if ok else (None, 0.0, 0.0)
        print(f"      plate crop -> plate={p} confidence={c:.2f} time={ms:.0f} ms")
    else:
        import detector
        det = detector.Detector()
        det._load()                                    # logs: AI Device / Vehicle Model / Plate Model / OCR Model
        check("vehicle detector loaded", det.ready, det.loading_error)
        t0 = time.perf_counter()
        vehicles = det.detect_vehicles(img)
        print(f"      {len(vehicles)} vehicle(s) found in {(time.perf_counter() - t0) * 1000:.0f} ms")
        for box, vtype, vconf in vehicles:
            t1 = time.perf_counter()
            crop, q = det.extract_plate(img, box)
            t2 = time.perf_counter()
            plate, conf = det.read_plate_crop(crop) if crop is not None else (None, 0.0)
            t3 = time.perf_counter()
            print(f"      {vtype} {vconf:.2f} box={box} | plate crop={'yes' if crop is not None else 'no'} "
                  f"(find {(t2 - t1) * 1000:.0f} ms) | OCR plate={plate} conf={conf:.2f} ({(t3 - t2) * 1000:.0f} ms)")

print("\nALL PASSED" if failed == 0 else f"\n{failed} CHECK(S) FAILED")
sys.exit(1 if failed else 0)
