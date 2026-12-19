@echo off
setlocal EnableExtensions
cd /d "%~dp0"
set "ROOT=%CD%"
set "PY=%ROOT%\.venv\Scripts\python.exe"
set "HF_HOME=%ROOT%\models\huggingface"
set "HF_HUB_CACHE=%ROOT%\models\huggingface\hub"
set "HUGGINGFACE_HUB_CACHE=%ROOT%\models\huggingface\hub"
set "TORCH_HOME=%ROOT%\models\torch"
set "XDG_CACHE_HOME=%ROOT%\cache"
set "HF_HUB_DISABLE_TELEMETRY=1"
if not defined WHISPERX_OFFLINE_MODE set "WHISPERX_OFFLINE_MODE=auto"
if exist "%ROOT%\tools\ffmpeg\bin" set "PATH=%ROOT%\tools\ffmpeg\bin;%PATH%"

if not exist "%PY%" (
  echo Python environment not found. Run Download_Portable_Python.bat and Setup.bat first.
  pause
  exit /b 1
)
"%PY%" -c "import whisperx, fastapi, uvicorn" >nul 2>&1
if errorlevel 1 (
  echo WhisperX dependencies are missing or broken. Run Setup.bat again.
  pause
  exit /b 1
)
echo.
echo  WhisperX Studio is starting...
echo  Local UI : http://127.0.0.1:8765
echo  Local API: http://127.0.0.1:8765/api
echo  HF mode  : %WHISPERX_OFFLINE_MODE% (auto detects offline and uses local cache)
 echo API docs : http://127.0.0.1:8765/docs
echo  Press CTRL+C in this window to stop the server.
echo.
start "" "http://127.0.0.1:8765"
"%PY%" -m uvicorn app:app --host 127.0.0.1 --port 8765 --workers 1
pause
