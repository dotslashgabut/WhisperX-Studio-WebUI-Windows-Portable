@echo off
setlocal EnableExtensions
cd /d "%~dp0"
set "ROOT=%CD%"

 echo.
echo  WhisperX Studio - configure existing FFmpeg shared build
echo  --------------------------------------------------------
echo  No FFmpeg download is started by this script.
echo  Select the folder you already extracted when the folder picker opens.
echo  It must be a FULL-BUILD-SHARED build containing FFmpeg DLL files.
echo.

if /i "%~1"=="nopause" (
  powershell -NoLogo -NoProfile -STA -ExecutionPolicy Bypass -File "%ROOT%\tools\Configure_FFmpeg_Shared.ps1"
) else if not "%~1"=="" (
  powershell -NoLogo -NoProfile -STA -ExecutionPolicy Bypass -File "%ROOT%\tools\Configure_FFmpeg_Shared.ps1" -SourcePath "%~1"
) else (
  powershell -NoLogo -NoProfile -STA -ExecutionPolicy Bypass -File "%ROOT%\tools\Configure_FFmpeg_Shared.ps1"
)
if errorlevel 1 goto :error

echo.
echo  FFmpeg is ready. Continue or rerun Setup_CPU.bat / Setup_GPU_CUDA128.bat.
echo.
if /i not "%~1"=="nopause" pause
exit /b 0

:error
echo.
echo  Could not configure FFmpeg shared libraries.
echo  Select the extracted FULL-BUILD-SHARED folder, not only an ffmpeg.exe folder.
echo  The selected bin folder must contain avcodec-*.dll and related FFmpeg DLLs.
echo.
if /i not "%~1"=="nopause" pause
exit /b 1
