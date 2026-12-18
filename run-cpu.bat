@echo off
rem University Gate - CPU-ONLY launcher (Windows). Clearly named: this one
rem deliberately forces the CPU provider. For GPU use run-gpu.bat.
cd /d "%~dp0"
set UGV_DEVICE=cpu
set CUDA_VISIBLE_DEVICES=-1
echo Installing/updating CPU requirements ^(no PyTorch^)...
pip install -r requirements.txt
pip install --no-deps rapidocr
python tools\check_provider.py
echo.
echo Starting University Gate Vehicle Security (CPU mode)...
echo Open http://localhost:8000 in your browser once you see "Application startup complete".
python backend\main.py
pause
