@echo off
rem University Gate - GPU launcher (Windows). Checks the ONNX Runtime provider
rem first and reports it honestly: with no GPU provider installed it says so
rem and the app runs on CPU (labelled fallback, never claimed as GPU).
rem Install first (docs\GPU.md): pip uninstall -y onnxruntime, then
rem pip install onnxruntime-gpu (NVIDIA) or onnxruntime-directml (any DX12 GPU),
rem and create an empty .gpu file in this folder.
cd /d "%~dp0"
set CUDA_VISIBLE_DEVICES=
if not defined UGV_DEVICE set UGV_DEVICE=auto
if "%UGV_DEVICE%"=="cpu" set UGV_DEVICE=auto
python tools\check_provider.py
echo.
echo Starting University Gate Vehicle Security (GPU requested, device: %UGV_DEVICE%)...
echo After start, Settings -^> AI engine shows the provider each model really runs on.
echo Open http://localhost:8000 in your browser once you see "Application startup complete".
python backend\main.py
pause
