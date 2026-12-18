# Copyright (c) 2026 Muhammad Ahmar. See LICENSE.
"""Report which ONNX Runtime execution providers this install really offers.

Used by the GPU launchers before start-up. It never claims GPU acceleration:
a GPU provider is only named when ONNX Runtime lists it as available, and the
app itself re-checks the provider read back from each live session
(Settings -> AI engine, GET /api/ai/status). Exit code is always 0 when
onnxruntime imports, so a CPU-only machine still starts (on CPU, clearly
labelled); it is 1 only when onnxruntime is not installed at all.
"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "backend"))

GPU_PROVIDERS = ("CUDAExecutionProvider", "DmlExecutionProvider",
                 "ROCMExecutionProvider", "CoreMLExecutionProvider",
                 "TensorrtExecutionProvider", "OpenVINOExecutionProvider")


def main() -> int:
    try:
        import onnxruntime as ort
    except Exception as e:
        print(f"ONNX Runtime is NOT installed ({type(e).__name__}: {e}).")
        print("Run ./setup.sh (CPU) or ./setup.sh --gpu (GPU) first. See docs/GPU.md.")
        return 1
    available = list(ort.get_available_providers())
    requested = os.environ.get("UGV_DEVICE", "auto").strip().lower() or "auto"
    gpu = [p for p in GPU_PROVIDERS if p in available]
    print(f"ONNX Runtime {ort.__version__} | requested device: {requested}")
    print(f"Available providers: {', '.join(available) or 'none'}")
    if requested == "cpu":
        print("CPU mode requested (UGV_DEVICE=cpu): the GPU will not be used.")
    elif gpu:
        print(f"GPU provider available: {gpu[0]}. The app will use it only if each "
              "model session really loads on it; check Settings -> AI engine after start.")
    else:
        print("No GPU provider in this install: the app will run on CPU "
              "(CPUExecutionProvider). This is a CPU fallback, not GPU acceleration. "
              "For GPU install steps see docs/GPU.md.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
