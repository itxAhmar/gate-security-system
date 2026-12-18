#!/bin/bash
# University Gate - one-time setup (Linux/macOS). Creates a private virtual environment in .venv
# so nothing is installed system-wide.
#   ./setup.sh          CPU install (default): plain onnxruntime, no CUDA. Start with ./run-cpu.sh or ./run.sh
#   ./setup.sh --gpu    GPU install: onnxruntime-gpu instead of onnxruntime (NVIDIA CUDA; see docs/GPU.md
#                       for DirectML/ROCm/CoreML). Start with ./run-gpu.sh. Never install both runtimes.
set -e
cd "$(dirname "$0")"
MODE=cpu
case "${1:-}" in
  ""|--cpu) MODE=cpu ;;
  --gpu) MODE=gpu ;;
  *) echo "Usage: ./setup.sh [--cpu|--gpu]"; exit 2 ;;
esac

PY=${PYTHON:-python3}
$PY -c "import sys; assert sys.version_info >= (3,10), 'Python 3.10+ is required'"
if ! $PY -c "import venv, ensurepip" 2>/dev/null; then
  echo "Python venv support is missing. Install it with:  sudo apt install python3-venv python3-pip"
  exit 1
fi

echo "[1/3] Creating virtual environment (.venv) ..."
$PY -m venv .venv
. .venv/bin/activate
python -m pip install --upgrade pip -q

echo "[2/3] Installing requirements ($MODE mode, no PyTorch) ..."
pip install -r requirements.txt
pip install --no-deps rapidocr
if [ "$MODE" = "gpu" ]; then
  echo "Swapping CPU onnxruntime for the GPU build (requirements-gpu.txt) ..."
  pip uninstall -y onnxruntime
  pip install -r requirements-gpu.txt
  touch .gpu
  .venv/bin/python tools/check_provider.py || true
fi

echo "[3/3] Downloading the OCR model (needs internet this one time) ..."
python download_models.py || echo "!! OCR model download failed. Connect to the internet and run:  .venv/bin/python download_models.py"

echo
if [ "$MODE" = "gpu" ]; then
  echo "Setup finished (GPU).  Start the app with:  ./run-gpu.sh"
  echo "If the provider check above listed only CPUExecutionProvider, the GPU runtime/driver"
  echo "is not usable yet and the app will run on CPU - see docs/GPU.md."
else
  echo "Setup finished (CPU).  Start the app with:  ./run-cpu.sh   (or ./run.sh for auto, or press F5 in VS Code)"
fi
