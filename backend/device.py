# Copyright (c) 2026 Muhammad Ahmar. See LICENSE.
"""
device.py - which hardware runs the AI, decided once and reported honestly.

  UGV_DEVICE=auto (default)  use a GPU execution provider when ONNX Runtime offers one AND the model really loads on it;
                              otherwise CPU. Nothing is ever *claimed*: the provider that is reported is read back from the
                              created session (session.get_providers()), not from the request.
  UGV_DEVICE=cpu             never use a GPU.
  UGV_DEVICE=cuda|tensorrt|directml|rocm|coreml|openvino   require that provider; if it cannot load, fall back to CPU and say why.

GPU packages are NOT part of the default install (see requirements-gpu.txt and docs/GPU.md). With only the normal
`onnxruntime` package installed, ONNX Runtime offers just CPUExecutionProvider and everything runs on the CPU.
"""
import logging
import threading
import time
from typing import Dict, List, Optional

import config

log = logging.getLogger("ugv.ai")

PROVIDER = {"cuda": "CUDAExecutionProvider", "tensorrt": "TensorrtExecutionProvider", "directml": "DmlExecutionProvider",
            "rocm": "ROCMExecutionProvider", "coreml": "CoreMLExecutionProvider", "openvino": "OpenVINOExecutionProvider"}
AUTO_ORDER = ["CUDAExecutionProvider", "DmlExecutionProvider", "ROCMExecutionProvider", "CoreMLExecutionProvider"]
CPU = "CPUExecutionProvider"
GPU_PROVIDERS = set(PROVIDER.values()) - {"OpenVINOExecutionProvider"}

_lock = threading.Lock()
MODELS: Dict[str, dict] = {}        # role -> {"model", "provider", "requested", "fallback", "load_s", "runs", "avg_ms", "last_ms"}


def available_providers() -> List[str]:
    try:
        import onnxruntime as ort
        return list(ort.get_available_providers())
    except Exception:
        return []


def wanted_providers() -> List[str]:
    """Provider names to try first (without CPU), in order, for the configured device."""
    avail = available_providers()
    if config.DEVICE == "cpu":
        return []
    if config.DEVICE == "auto":
        return [p for p in AUTO_ORDER if p in avail][:1]
    p = PROVIDER[config.DEVICE]
    return [p] if p in avail else []


def provider_options(name: str) -> dict:
    if name in ("CUDAExecutionProvider", "ROCMExecutionProvider"):
        return {"device_id": config.GPU_DEVICE_ID}
    if name == "DmlExecutionProvider":
        return {"device_id": config.GPU_DEVICE_ID}
    return {}


def create_session(path: str, role: str):
    """Creates the ONNX Runtime session for one model. Returns it; the real provider is recorded in MODELS[role]."""
    import onnxruntime as ort
    so = ort.SessionOptions()
    so.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_ALL
    so.log_severity_level = 3
    so.inter_op_num_threads = 1
    so.intra_op_num_threads = config.cpu_threads()
    t0 = time.perf_counter()
    info = {"model": path.replace("\\", "/").split("/")[-1], "requested": config.DEVICE, "fallback": "", "runs": 0, "avg_ms": 0.0, "last_ms": 0.0}
    sess = None
    gpu = wanted_providers()
    if config.DEVICE not in ("auto", "cpu") and not gpu:
        info["fallback"] = f"{PROVIDER[config.DEVICE]} is not available in this ONNX Runtime install (available: {', '.join(available_providers())})"
    for name in gpu:
        try:
            so_gpu = ort.SessionOptions()
            so_gpu.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_ALL
            so_gpu.log_severity_level = 3
            s = ort.InferenceSession(path, sess_options=so_gpu, providers=[(name, provider_options(name)), CPU])
            if s.get_providers()[0] == name:                      # ORT silently drops a provider whose libraries are missing: check
                sess = s
                break
            info["fallback"] = f"{name} was requested but ONNX Runtime did not activate it (missing CUDA/cuDNN or driver?)"
        except Exception as e:
            info["fallback"] = f"{name} failed to initialise: {type(e).__name__}: {str(e)[:160]}"
    if sess is None:
        so.intra_op_num_threads = config.cpu_threads()
        sess = ort.InferenceSession(path, sess_options=so, providers=[CPU])
    info["provider"] = sess.get_providers()[0]
    info["load_s"] = round(time.perf_counter() - t0, 2)
    with _lock:
        MODELS[role] = info
    if info["fallback"]:
        log.warning("%s model: %s -> running on CPU instead", role, info["fallback"])
    return sess


def note_ocr(model: str, provider: str, fallback: str, load_s: float):
    with _lock:
        MODELS["ocr"] = {"model": model, "provider": provider, "requested": config.DEVICE, "fallback": fallback, "load_s": round(load_s, 2),
                         "runs": 0, "avg_ms": 0.0, "last_ms": 0.0}


def record(role: str, ms: float):
    """Cheap running average of inference time per model (reported by /api/ai/status and the log)."""
    with _lock:
        m = MODELS.get(role)
        if not m:
            return
        m["runs"] += 1
        m["last_ms"] = round(ms, 1)
        m["avg_ms"] = round(m["avg_ms"] + (ms - m["avg_ms"]) / min(m["runs"], 50), 1)
        if config.LOG_PERF and m["runs"] in (1, 50, 500) or (config.LOG_PERF and m["runs"] % 5000 == 0):
            log.info("%s inference on %s: avg %.1f ms over %d runs", role, m["provider"], m["avg_ms"], m["runs"])


def is_gpu(provider: Optional[str]) -> bool:
    return provider in GPU_PROVIDERS


def summary() -> dict:
    with _lock:
        models = {k: dict(v, gpu=is_gpu(v.get("provider"))) for k, v in MODELS.items()}
    return {"requested": config.DEVICE, "gpu_id": config.GPU_DEVICE_ID, "available_providers": available_providers(),
            "gpu_available": any(p in available_providers() for p in GPU_PROVIDERS),
            "gpu_active": any(m["gpu"] for m in models.values()), "all_on_gpu": bool(models) and all(m["gpu"] for m in models.values()),
            "cpu_threads": config.cpu_threads(), "models": models}
