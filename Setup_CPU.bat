@echo off
setlocal EnableExtensions
cd /d "%~dp0"
set "ROOT=%CD%"
set "UV=%ROOT%\runtime\uv.exe"
set "PY=%ROOT%\.venv\Scripts\python.exe"
set "UV_CACHE_DIR=%ROOT%\cache\uv"
set "UV_PYTHON_INSTALL_DIR=%ROOT%\runtime\python"
set "UV_PYTHON_CACHE_DIR=%ROOT%\cache\python"
set "HF_HOME=%ROOT%\models\huggingface"
set "TRANSFORMERS_CACHE="
set "HUGGINGFACE_HUB_CACHE=%ROOT%\models\huggingface\hub"
set "TORCH_HOME=%ROOT%\models\torch"
set "XDG_CACHE_HOME=%ROOT%\cache"
set "PATH=%ROOT%\tools\ffmpeg\bin;%PATH%"

echo.
echo  WhisperX Studio - CPU setup
echo  ----------------------------
if not exist "%UV%" (
  echo Portable runtime not found. Running Download_Portable_Python.bat...
  call Download_Portable_Python.bat
  if errorlevel 1 exit /b 1
)
if not exist "%PY%" (
  "%UV%" venv --python 3.11 --python-preference only-managed .venv
  if errorlevel 1 goto :error
)

call Download_FFmpeg_Shared.bat nopause
if errorlevel 1 goto :error

echo.
echo [1/3] Installing PyTorch CPU wheels...
"%UV%" pip install --python "%PY%" -r requirements-cpu.txt --index-url https://download.pytorch.org/whl/cpu
if errorlevel 1 goto :error

echo.
echo [2/3] Installing WhisperX and the local web API...
"%UV%" pip install --python "%PY%" -r requirements.txt
if errorlevel 1 goto :error

echo.
echo [3/3] Verifying imports...
"%PY%" -c "import torch, whisperx, fastapi; print('Python runtime OK'); print('Torch:', torch.__version__); print('WhisperX import OK'); print('CUDA available:', torch.cuda.is_available())"
if errorlevel 1 goto :error

echo.
echo  Setup complete. Run Start_WebUI.bat to open the local interface.
echo  CPU mode is ready; first model download may take several GB for large models.
echo.
pause
exit /b 0

:error
echo.
echo ERROR: Setup did not complete. Review the error above.
echo For NVIDIA GPU setup, use Setup_GPU_CUDA128.bat instead.
echo.
pause
exit /b 1
