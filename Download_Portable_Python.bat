@echo off
setlocal EnableExtensions
cd /d "%~dp0"
set "ROOT=%CD%"
set "UV_DIR=%ROOT%\runtime"
set "UV_CACHE_DIR=%ROOT%\cache\uv"
set "UV_PYTHON_INSTALL_DIR=%ROOT%\runtime\python"
set "UV_PYTHON_CACHE_DIR=%ROOT%\cache\python"
if not exist "%UV_DIR%" mkdir "%UV_DIR%"
if not exist "%UV_CACHE_DIR%" mkdir "%UV_CACHE_DIR%"

echo.
echo  WhisperX Studio - portable Python bootstrap
echo  --------------------------------------------
echo  This downloads a local Python 3.11 runtime and uv package manager.
echo  No system-wide Python installation is required.
echo.

if not exist "%UV_DIR%\uv.exe" (
  echo [1/3] Downloading uv for Windows x64...
  powershell -NoProfile -ExecutionPolicy Bypass -Command ^
    "$ErrorActionPreference='Stop'; $ProgressPreference='SilentlyContinue'; [Net.ServicePointManager]::SecurityProtocol=[Net.SecurityProtocolType]::Tls12; $zip=Join-Path $env:TEMP 'whisperx-uv-win64.zip';" ^
    "Invoke-WebRequest -UseBasicParsing 'https://github.com/astral-sh/uv/releases/latest/download/uv-x86_64-pc-windows-msvc.zip' -OutFile $zip;" ^
    "$out=Join-Path $env:TEMP 'whisperx-uv-extract'; if(Test-Path $out){Remove-Item $out -Recurse -Force};" ^
    "Expand-Archive -LiteralPath $zip -DestinationPath $out -Force;" ^
    "$exe=Get-ChildItem -LiteralPath $out -Filter 'uv.exe' -Recurse | Select-Object -First 1; if(-not $exe){throw 'uv.exe not found in archive'};" ^
    "Copy-Item $exe.FullName '%UV_DIR%\uv.exe' -Force; Remove-Item $zip -Force; Remove-Item $out -Recurse -Force"
  if errorlevel 1 goto :error
) else (
  echo [1/3] uv.exe already exists - keeping current copy.
)

 echo [2/3] Downloading portable CPython 3.11...
"%UV_DIR%\uv.exe" python install 3.11
if errorlevel 1 goto :error

 echo [3/3] Creating the project-local virtual environment...
"%UV_DIR%\uv.exe" venv --python 3.11 --python-preference only-managed .venv
if errorlevel 1 goto :error

echo.
echo  Portable Python is ready.
echo  Next: run Setup.bat (CPU) or Setup_GPU_CUDA128.bat (NVIDIA CUDA 12.8).
echo.
pause
exit /b 0

:error
echo.
echo ERROR: Portable runtime download/setup failed.
echo Check your internet connection and try again.
echo.
pause
exit /b 1
