@echo off
setlocal EnableExtensions
cd /d "%~dp0"
set "WHISPERX_OFFLINE_MODE=1"
REM Optional: uncomment and set extra trusted origins (origin only, no path or trailing slash).
REM set "WHISPERX_CORS_ORIGINS=https://yourname.github.io"
echo.
echo  WhisperX Studio - forced OFFLINE mode
echo  Hugging Face access is restricted to locally cached files.
echo.
call "%~dp0Start_WebUI.bat"
endlocal
