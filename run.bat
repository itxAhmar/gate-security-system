@echo off
rem University Gate - auto launcher (Windows). Uses a GPU provider when one
rem really loads, otherwise CPU. It does NOT hide GPUs. This is the only
rem Windows launcher. Force CPU with: set UGV_DEVICE=cpu  (see docs\GPU.md)
cd /d "%~dp0"
if not defined UGV_DEVICE set UGV_DEVICE=auto
if exist .gpu (
  echo GPU install marker .gpu found - keeping the installed GPU runtime.
) else (
  echo Installing/updating CPU requirements ^(no PyTorch^)...
  pip install -r requirements.txt
  pip install --no-deps rapidocr
)
echo Downloading all AI models automatically (first run only, Light to Ultra)...
python download_models.py
python tools\check_provider.py
echo.
echo Starting University Gate Vehicle Security (device: %UGV_DEVICE%)...
echo Open http://localhost:8000 in your browser once you see "Application startup complete".
python backend\main.py
pause
