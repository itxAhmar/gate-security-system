#!/bin/bash
# University Gate - CPU-ONLY launcher (Linux/macOS). Clearly named: this one
# deliberately hides NVIDIA GPUs and forces the CPU provider. Use it on
# CPU-only machines or to rule the GPU out while debugging. For GPU use
# ./run-gpu.sh; for auto (GPU if it really loads, else CPU) use ./run.sh.
cd "$(dirname "$0")"
export UGV_DEVICE=cpu
export CUDA_VISIBLE_DEVICES=""

if [ ! -x .venv/bin/python ]; then
  echo ".venv not found - running CPU setup first ..."
  ./setup.sh --cpu || exit 1
fi

.venv/bin/python tools/check_provider.py || exit 1
echo "Starting University Gate Vehicle Security (CPU mode)..."
echo "Open http://localhost:8000 once you see 'Application startup complete'."
exec .venv/bin/python backend/main.py
