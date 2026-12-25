@echo off
setlocal EnableExtensions
cd /d "%~dp0"
set "ROOT=%CD%"
set "PY=%ROOT%\.venv\Scripts\python.exe"
set "HF_HOME=%ROOT%\models\huggingface"
set "TRANSFORMERS_CACHE="
set "HF_HUB_CACHE=%ROOT%\models\huggingface\hub"
set "HUGGINGFACE_HUB_CACHE=%ROOT%\models\huggingface\hub"
set "TORCH_HOME=%ROOT%\models\torch"
set "XDG_CACHE_HOME=%ROOT%\cache"
set "HF_HUB_DISABLE_TELEMETRY=1"
if not defined WHISPERX_OFFLINE_MODE set "WHISPERX_OFFLINE_MODE=auto"
REM CORS allows local dev frontends (localhost/127.0.0.1 on any port) by default.
REM Optional: uncomment and set extra trusted origins (origin only, no path or trailing slash).
REM set "WHISPERX_CORS_ORIGINS=https://yourname.github.io"
if exist "%ROOT%\tools\ffmpeg\bin" set "PATH=%ROOT%\tools\ffmpeg\bin;%PATH%"

if not exist "%PY%" (
  echo Python environment not found. Run Download_Portable_Python.bat and Setup.bat first.
  pause
  exit /b 1
)

REM Fast dependency presence check: do not import Torch/WhisperX twice at startup.
"%PY%" -c "import importlib.util,sys; names=('whisperx','fastapi','uvicorn'); missing=[n for n in names if importlib.util.find_spec(n) is None]; print('Missing packages: '+', '.join(missing)) if missing else None; sys.exit(bool(missing))"
if errorlevel 1 (
  echo WhisperX dependencies are missing or broken. Run Setup.bat again.
  pause
  exit /b 1
)

echo.
echo  WhisperX Studio launcher
echo  Local UI : http://127.0.0.1:8765
echo  Local API: http://127.0.0.1:8765/api
echo  API docs : http://127.0.0.1:8765/docs
echo  CORS     : localhost / 127.0.0.1 development origins enabled
echo  HF mode  : %WHISPERX_OFFLINE_MODE%
echo  Cache    : %ROOT%\models
echo.

REM Avoid launching a duplicate server if this instance is already healthy.
powershell -NoProfile -ExecutionPolicy Bypass -Command "try { $r=Invoke-WebRequest -Uri 'http://127.0.0.1:8765/api/health' -UseBasicParsing -TimeoutSec 2; if ($r.StatusCode -eq 200) { exit 0 } } catch {}; exit 1" >nul 2>&1
if errorlevel 1 (
  echo Starting API server in a separate console window...
  start "WhisperX Studio Server" "%ComSpec%" /k ""%PY%" -m uvicorn app:app --host 127.0.0.1 --port 8765 --workers 1"
) else (
  echo An existing WhisperX Studio server is already responding.
)

echo Waiting for WhisperX to finish startup and become ready...
powershell -NoProfile -ExecutionPolicy Bypass -File "%ROOT%\tools\Wait_For_WebUI.ps1" -TimeoutSeconds 180
if errorlevel 1 (
  echo.
  echo ERROR: WhisperX did not become ready within 180 seconds.
  echo Check the "WhisperX Studio Server" console window for the Python traceback.
  echo Do not reinstall immediately; first inspect the server console error.
  pause
  exit /b 1
)
echo.
echo WhisperX Studio is ready. The browser has been opened.
echo Keep the "WhisperX Studio Server" console open while using the app.
echo Close that server window or press CTRL+C there to stop WhisperX Studio.
echo.
pause
