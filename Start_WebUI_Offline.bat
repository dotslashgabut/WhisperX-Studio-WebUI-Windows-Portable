@echo off
setlocal EnableExtensions
cd /d "%~dp0"
set "WHISPERX_OFFLINE_MODE=1"
echo.
echo  WhisperX Studio - forced OFFLINE mode
echo  Hugging Face access is restricted to locally cached files.
echo.
call "%~dp0Start_WebUI.bat"
endlocal
