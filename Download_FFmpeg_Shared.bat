@echo off
setlocal EnableExtensions
cd /d "%~dp0"
set "NO_PAUSE="
if /i "%~1"=="nopause" set "NO_PAUSE=-NoPause"

echo.
echo  WhisperX Studio - GitHub FFmpeg shared build downloader
echo  -------------------------------------------------------
echo  Downloads the pinned FFmpeg 7.1.1 full-shared release and verifies SHA-256.
echo.
powershell -NoLogo -NoProfile -ExecutionPolicy Bypass -File "%~dp0tools\Download_FFmpeg_Shared.ps1" %NO_PAUSE%
if errorlevel 1 goto :error
if /i not "%~1"=="nopause" pause
exit /b 0

:error
echo.
echo FFmpeg download/configuration failed. Review the message above.
echo GitHub release: https://github.com/GyanD/codexffmpeg/releases/tag/7.1.1
if /i not "%~1"=="nopause" pause
exit /b 1
