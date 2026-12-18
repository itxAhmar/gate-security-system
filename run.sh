#!/bin/bash
# University Gate - auto launcher (Linux/macOS). Uses a GPU provider when one really
# loads, otherwise CPU. It does NOT hide GPUs. For CPU-only use ./run-cpu.sh,
# for an explicit GPU check use ./run-gpu.sh. Run ./setup.sh once first.
cd "$(dirname "$0")"
export UGV_DEVICE="${UGV_DEVICE:-auto}"

if [ ! -x .venv/bin/python ]; then
  echo ".venv not found - running setup first ..."
  ./setup.sh || exit 1
fi

.venv/bin/python tools/check_provider.py || exit 1
echo "Starting University Gate Vehicle Security (device: $UGV_DEVICE)..."
echo "Open http://localhost:8000 once you see 'Application startup complete'."
exec .venv/bin/python backend/main.py
