WHISPERX STUDIO - UPLOAD PREVIEW + AUTO FALLBACK PATCH

Apply this patch to your existing WhisperX-Studio-Portable folder:
1. Stop the running server (close the Start_WebUI console window).
2. Extract this ZIP into the folder that contains Start_WebUI.bat.
3. Keep the folder paths intact and allow files to overwrite.
4. Run Start_WebUI.bat again.
5. Hard-refresh the browser with Ctrl+F5.

Updated files:
- app.py
- README.md
- static/index.html
- static/app.js
- static/style.css
- static/WhisperX-Local-API-Sample.html

NEW: LOCAL UPLOAD PREVIEW
After selecting an audio/video file, the main Web UI displays a local preview panel with Play/Pause and a seek bar. The media uses a browser object URL and is not uploaded until you click Start.

NEW: AUTOMATIC LOW-MEMORY MODEL FALLBACK
The Web UI enables this by default. On recognized memory-pressure errors during WhisperX ASR model loading or inference:
- releases the failed model reference;
- runs garbage collection and clears the CUDA cache where available;
- retries with Whisper Small for larger-model requests using batch size 1;
- if Small also fails on CUDA due to memory pressure, retries Small on CPU using INT8;
- if Small was requested and fails, retries Small with batch size 1 and/or CPU/INT8;
- requests already using Tiny or Base are not upgraded to a larger fallback model.

The retry happens in the current worker process; it does not restart the server. The final result reports requested_model, model, fallback_used and a warning. The same option is supported by /api/jobs, /v2/audio/transcriptions, /v1/audio/transcriptions and /v1/audio/translations through the optional auto_fallback form field. Send auto_fallback=false to disable it.

NOTE: Whisper does not provide an official Nano model in this supported model list. Small is the default/balanced recovery target for requests larger than Small; Base and Tiny requests are not upgraded to a larger model. Fallback is limited to recognized memory errors; unrelated failures such as missing DLLs, invalid models or network errors are not hidden.

Your existing Python runtime, virtual environment, Torch/PyTorch packages, WhisperX models, FFmpeg files, and model cache are not replaced by this patch.
