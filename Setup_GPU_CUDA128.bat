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
echo  WhisperX Studio - NVIDIA CUDA 12.8 setup
echo  -----------------------------------------
echo  Required: 64-bit Windows, supported NVIDIA GPU/driver, CUDA 12.x, cuBLAS 12,
echo  and cuDNN 9 for CTranslate2. Install the Microsoft VC++ runtime if missing.
echo  This script installs the PyTorch cu128 wheels; it does not install system CUDA DLLs.
echo  See README.md for the required NVIDIA library links.
echo.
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
echo [1/3] Installing PyTorch CUDA 12.8 wheels...
"%UV%" pip install --python "%PY%" -r requirements-cuda128.txt --index-url https://download.pytorch.org/whl/cu128
if errorlevel 1 goto :error

echo.
echo [2/3] Installing WhisperX and the local web API...
"%UV%" pip install --python "%PY%" -r requirements.txt
if errorlevel 1 goto :error

echo.
echo [3/3] Checking CUDA visibility...
"%PY%" -c "import torch, whisperx; print('Torch:', torch.__version__); print('CUDA available:', torch.cuda.is_available()); print('GPU:', torch.cuda.get_device_name(0) if torch.cuda.is_available() else 'NOT DETECTED')"
if errorlevel 1 goto :error

echo.
echo  GPU setup complete. Start with Start_WebUI.bat and select Auto detect or NVIDIA CUDA.
echo.
pause
exit /b 0

:error
echo.
echo ERROR: CUDA setup failed. Ensure the NVIDIA driver and CUDA Toolkit 12.8 are installed.
echo You can still run Setup_CPU.bat for CPU inference.
echo.
pause
exit /b 1
