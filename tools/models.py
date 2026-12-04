#!/usr/bin/env python3
# Copyright (c) 2026 Muhammad Ahmar. See LICENSE.
"""
tools/models.py - manage the NPRS AI models.

  python tools/models.py status                         what is required / optional / present / missing / reusable
  python tools/models.py download                       download the REQUIRED models that are missing
  python tools/models.py download --optional yolo11s    download one optional model (ids are listed by `status`)
  python tools/models.py verify FILE.onnx [--role vehicle|plate|ocr]
                                                        check that a file (e.g. one you trained on Kaggle) fits NPRS
  python tools/models.py use FILE.onnx --role vehicle|plate  copy a verified model into models/ and select it in ugv.env
"""
import argparse
import os
import shutil
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "backend"))
import config  # noqa: E402
import model_manager as mm  # noqa: E402

ENV_KEY = {"vehicle": "VEHICLE_MODEL", "plate": "PLATE_MODEL"}


def cmd_status(_):
    st = mm.status(deep=True)
    print(f"Models folder: {st['models_dir']}\n")
    for r in st["models"]:
        tag = "REQUIRED" if r["required"] else "optional"
        print(f"[{r['state'].upper():7}] {tag:8} {r['role']:7} {r['file']}")
        print(f"           {r['what']}")
        if r["present"]:
            print(f"           {r.get('size_mb')} MB, hash: {r.get('hash')}" + (f", PROBLEM: {r['problem']}" if r.get("problem") else ""))
        print(f"           licence: {r['license']}")
    for x in st["reusable_files"]:
        print(f"[extra  ] {x['file']} ({x['size_mb']} MB): {x['note']}")
    print()
    for role, v in st["roles"].items():
        print(f"{role:8} configured: {v['configured']:55} {'READY' if v['ready'] else 'MISSING -> ' + v['action']}")
    return 0 if st["all_required_ready"] else 1


def cmd_download(a):
    ok = True
    if a.optional:
        todo = [mm.BY_ID[i] for i in a.optional if i in mm.BY_ID]
        for i in a.optional:
            if i not in mm.BY_ID:
                print("Unknown model id:", i, "(see `status`)"); ok = False
    else:
        todo = [e for e in mm.REGISTRY if e["required"]]
    for e in todo:
        p = os.path.join(config.MODELS_DIR, e["file"])
        if os.path.isfile(p) and os.path.getsize(p) >= mm.MIN_BYTES:
            print("OK   already present:", e["file"]); continue
        if e["required"] and e["role"] != "ocr":
            alt = mm.find_compatible(e["role"], exclude=p)
            if alt:
                print(f"OK   reusing compatible {e['role']} model {os.path.basename(alt)} (not downloading {e['file']})"); continue
        try:
            mm.download(e); print("OK   downloaded:", e["file"])
        except Exception as ex:
            ok = False
            print(f"FAIL {e['file']}: {ex}\n     Manual download: {e['url']}\n     Save it into: {config.MODELS_DIR}")
    return 0 if ok else 1


def cmd_verify(a):
    v = mm.verify(a.file, a.role)
    print(("COMPATIBLE" if v["ok"] else "NOT COMPATIBLE"), "-", v.get("error") or f"detected role: {v.get('role')}, input {v.get('input')}, output {v.get('output')}")
    return 0 if v["ok"] else 1


def cmd_use(a):
    v = mm.verify(a.file, a.role)
    if not v["ok"]:
        print("NOT COMPATIBLE -", v["error"]); return 1
    dest = os.path.join(config.MODELS_DIR, os.path.basename(a.file))
    os.makedirs(config.MODELS_DIR, exist_ok=True)
    if os.path.abspath(dest) != os.path.abspath(a.file):
        shutil.copy2(a.file, dest)
    env = os.path.join(ROOT, "ugv.env")
    lines = open(env, encoding="utf-8").read().splitlines() if os.path.exists(env) else []
    lines = [l for l in lines if not l.strip().startswith(ENV_KEY[a.role] + "=")] + [f"{ENV_KEY[a.role]}={os.path.basename(dest)}"]
    open(env, "w", encoding="utf-8").write("\n".join(lines) + "\n")
    print(f"OK  {os.path.basename(dest)} is now the {a.role} model (written to ugv.env). Restart the server.")
    return 0


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("status").set_defaults(fn=cmd_status)
    d = sub.add_parser("download"); d.add_argument("--optional", nargs="+"); d.set_defaults(fn=cmd_download)
    v = sub.add_parser("verify"); v.add_argument("file"); v.add_argument("--role", choices=["vehicle", "plate", "ocr"]); v.set_defaults(fn=cmd_verify)
    u = sub.add_parser("use"); u.add_argument("file"); u.add_argument("--role", required=True, choices=["vehicle", "plate"]); u.set_defaults(fn=cmd_use)
    a = ap.parse_args()
    sys.exit(a.fn(a))


if __name__ == "__main__":
    main()
