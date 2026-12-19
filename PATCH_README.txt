WhisperX Studio - Model Cache / Offline Mode Patch

Install:
1. Stop Start_WebUI.bat (Ctrl+C in the terminal).
2. Extract this ZIP into the folder containing Start_WebUI.bat.
3. Allow the listed files to overwrite.
4. Run Start_WebUI.bat again and refresh the browser with Ctrl+F5.

Files:
- app.py: detects Hugging Face reachability at startup, enables local-only mode
  when offline, checks model snapshots, returns immediate already-cached state,
  and calls WhisperX with local_files_only=True when offline.
- static/app.js: displays cache state, avoids the stale Starting... state,
  and refreshes model readiness after downloads.
- tools/download_model.py: checks for cached models and exits with a clear
  message if offline and the requested model is missing.
- Start_WebUI.bat: sets HF cache paths and WHISPERX_OFFLINE_MODE=auto by default.
- README.md: documents offline setup and troubleshooting.

Offline mode:
- Auto detection is performed once when the server starts.
- Force offline: set WHISPERX_OFFLINE_MODE=1 in Start_WebUI.bat.
- Force online: set WHISPERX_OFFLINE_MODE=0 in Start_WebUI.bat.
- In offline mode, selected ASR model and optional alignment/diarization models
  must already exist in the local cache. Missing files fail quickly without
  repeated Hugging Face download attempts.

No Python, PyTorch, WhisperX, FFmpeg, or model files are included in this patch.


STARTUP FIX (2026-12-19)
- The launcher no longer opens the browser before Uvicorn is ready.
- It performs a fast import-spec check instead of importing WhisperX/Torch twice.
- It starts the API in its own console and waits for /api/health (up to 180 seconds).
- The browser opens only after the health endpoint returns HTTP 200.
- If startup times out, inspect the visible WhisperX Studio Server console for the real traceback.
- If the API is already running, the launcher reuses it instead of starting a duplicate process.
