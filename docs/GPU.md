# CPU and GPU: install, launchers, and honest provider reporting

**The default install runs on the CPU and needs no GPU.** NPRS uses a GPU only
when ONNX Runtime can really start one, and it tells you exactly what happened:
the launcher provider check, **Settings → AI engine** ("Running on: …" plus the
requested/available providers and any fallback reason), `GET /api/ai/status`
(administrator only), and the start-up log. If anything fails it falls back to
the CPU and says why; detection still works. GPU acceleration is never claimed
when the active provider is `CPUExecutionProvider` — the provider shown is read
back from each live model session (`session.get_providers()`), not from the
request.

Provider order in `auto` mode:
**CUDA (NVIDIA) → DirectML (Windows) → ROCm (AMD on Linux) → CoreML (Apple
Silicon) → CPU**.

## Launchers (pick one, they are named for what they do)

| Launcher | Windows | macOS / Linux | Behaviour |
|---|---|---|---|
| Auto | `run.bat` | `./run.sh` | GPU provider if it really loads, else CPU. Does **not** hide GPUs. |
| CPU-only | `run-cpu.bat` | `./run-cpu.sh` | Deliberately forces CPU (`UGV_DEVICE=cpu`, hides NVIDIA devices). For CPU-only machines or debugging. |
| GPU | `run-gpu.bat` | `./run-gpu.sh` | Checks and prints the available ONNX Runtime providers first; with no GPU provider installed it says so plainly and the app runs on CPU as a labelled fallback. |

If a `.sh` file is not executable (for example after unzipping), run it with
`bash run-gpu.sh` (same for the others).

## CPU install (default, tested)

Python 3.10 or newer.

Windows: double-click `run-cpu.bat` (or `run.bat`), or manually
`pip install -r requirements.txt` then `pip install --no-deps rapidocr`.

macOS / Linux:

```bash
./setup.sh            # macOS/Linux: .venv + requirements.txt (plain onnxruntime)
./run-cpu.sh          # or ./run.sh
```

The CPU path is what CI verifies on Windows and Linux (`.github/workflows/ci.yml`,
`UGV_DEVICE=cpu`).

## GPU install (separate, optional)

Never install `onnxruntime` and a GPU build in the same environment.

### NVIDIA (CUDA) — Windows or Linux
Needs an NVIDIA GPU, a current driver, and **CUDA 12.x + cuDNN 9** installed.

Windows: `pip uninstall -y onnxruntime`, `pip install onnxruntime-gpu`, create
an empty file named `.gpu` in the project folder (so `run.bat` does not
reinstall the CPU runtime over it), then `run-gpu.bat`.

Linux:

```bash
./setup.sh --gpu      # Linux: swaps onnxruntime for onnxruntime-gpu (requirements-gpu.txt)
./run-gpu.sh
```

### Any Windows GPU (DirectML)
`pip uninstall -y onnxruntime`, `pip install onnxruntime-directml`, create the
`.gpu` file, set `UGV_DEVICE=directml`, start with `run-gpu.bat`.

### Apple Silicon (macOS)
Nothing extra: the standard `onnxruntime` package includes CoreML. Use
`./run.sh` or `./run-gpu.sh`. Intel Macs run on CPU.

### AMD ROCm (Linux)
Install the ONNX Runtime ROCm build matching your ROCm version (see the ONNX
Runtime install docs; no single version is pinned in `requirements-gpu.txt`),
set `UGV_DEVICE=rocm`, start with `./run-gpu.sh`.

## Settings (`ugv.env`)
```
UGV_DEVICE=auto     # auto (default) | cpu | cuda | tensorrt | directml | rocm | coreml | openvino
UGV_GPU_ID=0        # which GPU if there are several
```
`cpu` never touches a GPU. A named provider is required; if it cannot load,
the model runs on the CPU and the reason is logged and shown in Settings.

## Check that it works
1. Start with the GPU launcher and read its provider check output.
2. Open **Settings → AI engine**: "Running on:" names the provider each loaded
   model really uses, with the requested device, the providers this install
   offers, and any fallback reason.
3. Or, signed in as administrator, open `GET /api/ai/status`.
4. Or run `python tools/check_provider.py` (install-level check) /
   `python tools/benchmark_ai.py` (timings).

## Tested versions and honest limits
- CPU: Python 3.10+ with `requirements.txt`; verified by CI on Windows and
  Linux, Python 3.11 and 3.12.
- GPU packages are pinned only as `onnxruntime-gpu>=1.19` /
  `onnxruntime-directml>=1.19` in `requirements-gpu.txt`. The provider
  selection, fallback and reporting logic is covered by tests (including a
  simulated CUDA provider), but **real GPU hardware has not been verified by
  the maintainer yet** — if you run it on a GPU, check Settings → AI engine
  and report what it shows. CI runners have no GPU, so CI verifies the CPU
  path only.
- Moving to the GPU does not change the models, thresholds or post-processing,
  so detections stay the same except for tiny floating-point differences.
  Video decoding, resizing, tracking, NMS and drawing stay on the CPU.

## If it says CPU although you have a GPU
Read the fallback reason in Settings → AI engine. Typical causes:
`onnxruntime-gpu` not installed (only `CPUExecutionProvider` found — you
probably used the CPU install or `run-cpu`), CUDA/cuDNN version mismatch or
missing from `PATH`, old driver. Compatible CUDA/cuDNN versions:
<https://onnxruntime.ai/docs/execution-providers/CUDA-ExecutionProvider.html>.
