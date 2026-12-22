@echo off
setlocal EnableExtensions
cd /d "%~dp0"
set "ROOT=%CD%"
set "PY=%ROOT%\.venv\Scripts\python.exe"
set "HF_HOME=%ROOT%\models\huggingface"
set "TRANSFORMERS_CACHE="
set "HUGGINGFACE_HUB_CACHE=%ROOT%\models\huggingface\hub"
set "TORCH_HOME=%ROOT%\models\torch"
set "XDG_CACHE_HOME=%ROOT%\cache"
if not exist "%PY%" (
  echo Python environment not found. Run Download_Portable_Python.bat and Setup.bat first.
  pause
  exit /b 1
)
echo.
echo  Download WhisperX model
 echo -----------------------
echo  1. tiny          - smallest / fastest
echo  2. base          - light
echo  3. small         - recommended starting point
echo  4. medium        - more accurate, slower
echo  5. large-v2      - high accuracy
echo  6. large-v3      - high accuracy
echo  7. turbo         - large model, optimized for speed
echo.
set /p CHOICE=Choose model [3]: 
if "%CHOICE%"=="" set "CHOICE=3"
if "%CHOICE%"=="1" set "MODEL=tiny"
if "%CHOICE%"=="2" set "MODEL=base"
if "%CHOICE%"=="3" set "MODEL=small"
if "%CHOICE%"=="4" set "MODEL=medium"
if "%CHOICE%"=="5" set "MODEL=large-v2"
if "%CHOICE%"=="6" set "MODEL=large-v3"
if "%CHOICE%"=="7" set "MODEL=turbo"
if not defined MODEL (
  echo Invalid choice.
  pause
  exit /b 1
)
echo.
echo Downloading %MODEL% to the local models folder...
"%PY%" tools\download_model.py --model "%MODEL%"
if errorlevel 1 goto :error
echo.
echo Model %MODEL% is downloaded and cached locally.
echo.
pause
exit /b 0
:error
echo.
echo Model download failed. Check network access and available disk space.
echo.
pause
exit /b 1
