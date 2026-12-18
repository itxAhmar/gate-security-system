#!/bin/bash
# University Gate - GPU launcher (Linux/macOS). Checks the ONNX Runtime
# provider first and reports it honestly: if no GPU provider is installed it
# says so and the app runs on CPU (a labelled fallback, never claimed as GPU).
# Install the GPU runtime first: ./setup.sh --gpu   (see docs/GPU.md)
cd "$(dirname "$0")"
unset CUDA_VISIBLE_DEVICES
export UGV_DEVICE="${UGV_DEVICE:-auto}"
if [ "$UGV_DEVICE" = "cpu" ]; then UGV_DEVICE=auto; fi

if [ ! -x .venv/bin/python ]; then
  echo ".venv not found - running GPU setup first ..."
  ./setup.sh --gpu || exit 1
fi

.venv/bin/python tools/check_provider.py || exit 1
echo "Starting University Gate Vehicle Security (GPU requested, device: $UGV_DEVICE)..."
echo "After start, Settings -> AI engine shows the provider each model really runs on."
echo "Open http://localhost:8000 once you see 'Application startup complete'."
exec .venv/bin/python backend/main.py
