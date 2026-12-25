# WhisperX Studio — Portable Windows Local Web UI

A self-hosted browser interface and REST API for [WhisperX](https://github.com/m-bain/WhisperX). It is designed for Windows 10/11 x64 and keeps its Python runtime, packages, FFmpeg shared libraries, model caches, uploads, and exported transcripts inside this project folder.

## Features

- Local browser UI at `http://127.0.0.1:8765`.
- Local REST API and interactive OpenAPI docs at `http://127.0.0.1:8765/docs`.
- Upload common audio/video files: WAV, MP3, M4A, AAC, FLAC, OGG, OPUS, WMA, MP4, MKV, MOV, WEBM, AVI, MPEG.
- Whisper model selector: tiny, base, small, medium, large-v2, large-v3, turbo.
- Automatic or forced spoken-language selection, including Indonesian.
- Two task modes: Transcribe (default, original language) and Translate (optional Whisper translation into English). Translation uses segment timing; forced word alignment against source-language audio is deliberately disabled.
- Word-level alignment (when an alignment model exists for the detected language).
- Optional speaker diarization using pyannote and a Hugging Face read token.
- Exports: TXT, SRT, VTT, JSON, LRC, enhanced LRC (ELRC), and TTML. ELRC/TTML include word-level timing when WhisperX alignment is available.
- Built-in audio/video playback preview with timestamp-synced active-line and active-word highlighting. Click a transcript timestamp or aligned word to seek playback.
- Abort control for queued/running transcription and model download jobs, with safe cancellation checkpoints and temporary-file cleanup.
- CPU setup by default; optional NVIDIA CUDA 12.8 setup.
- Model downloads are stored under `models/` and do not need to be repeated after the first download.

## Quick start

1. Extract this folder somewhere with plenty of free disk space, for example `D:\AI\WhisperX-Studio`. Keep it at that path after setup; moving the folder may require rerunning the portable Python and setup scripts.
2. Double-click **`Download_Portable_Python.bat`**. It downloads `uv` and a portable CPython 3.11 runtime into `runtime\` and creates `.venv\`. It does not install Python system-wide.
3. Double-click **`Setup.bat`** for CPU mode. It installs PyTorch CPU, WhisperX and the API dependencies. If a compatible FFmpeg shared build is not already configured, setup downloads the pinned **FFmpeg 7.1.1 full-build-shared** ZIP from [Gyan's GitHub Release](https://github.com/GyanD/codexffmpeg/releases/tag/7.1.1), verifies its SHA-256, extracts it and installs its DLLs into `tools\ffmpeg\bin`.
4. Double-click **`Download_Model.bat`** and choose a model (small is a reasonable first try). The UI can also download models.
5. Double-click **`Start_WebUI.bat`**. Your browser opens the local interface.

For an NVIDIA GPU, use **`Setup_GPU_CUDA128.bat`** instead of `Setup.bat`. That setup installs the PyTorch CUDA 12.8 wheels. For CTranslate2 GPU inference, also install a compatible NVIDIA driver, CUDA 12.x / cuBLAS 12, and cuDNN 9; the batch file cannot install these system DLLs automatically. The current faster-whisper guidance specifies cuBLAS 12 and cuDNN 9 for CUDA 12. See the [NVIDIA cuDNN Windows installation guide](https://docs.nvidia.com/deeplearning/cudnn/installation/latest/windows.html). If unsure, use CPU setup.

### Batch files

| File | Purpose |
|---|---|
| `Download_Portable_Python.bat` | Downloads the project-local CPython 3.11 runtime and creates `.venv`. |
| `Setup.bat` | CPU setup shortcut. |
| `Setup_CPU.bat` | Installs CPU PyTorch, WhisperX, API dependencies and downloads/configures compatible FFmpeg 7.1.1 shared libraries when needed. |
| `Setup_GPU_CUDA128.bat` | Installs CUDA 12.8 PyTorch and WhisperX; downloads/configures compatible FFmpeg 7.1.1 shared libraries when needed. |
| `Download_FFmpeg_Shared.bat` | Downloads the pinned FFmpeg 7.1.1 full-build-shared ZIP from GitHub Releases, verifies SHA-256 and configures it. |
| `Configure_FFmpeg_Shared.bat` | Optional manual import of an already-extracted, compatible FFmpeg 4-7 full-shared build. |
| `Download_Model.bat` | Interactive model downloader. |
| `Start_WebUI.bat` | Starts the local UI/API. Press Ctrl+C to stop. |

## Storage layout

- `runtime\python\` — portable CPython supplied by Astral's `python-build-standalone` through `uv`.
- `runtime\uv.exe` — local package/runtime manager.
- `.venv\` — isolated Python dependencies.
- `tools\ffmpeg\bin\` — FFmpeg executable and shared libraries.
- `models\faster-whisper\` — downloaded transcription models.
- `models\huggingface\` — alignment/diarization and Hugging Face model cache.
- `uploads\` — temporary uploads; source files are removed after a job completes.
- `outputs\<job-id>\` — generated transcript exports and the source media copy used for local playback preview. Delete a job folder to remove its media and exports.

The Python runtime and Python packages are local to the project. The batch scripts do not register Python globally or modify system PATH permanently. They set PATH and model cache variables only for the launched process. The project uses uv-managed portable CPython rather than python.org's minimal embeddable ZIP because WhisperX needs a normal isolated environment for pip packages and native dependencies.

## Using the interface

1. Choose a Whisper model and compute device. `Auto detect` uses CUDA only when both PyTorch and CTranslate2 can load the NVIDIA runtime; otherwise it uses CPU.
2. Choose **Transcribe** to retain the spoken language (default), or **Translate** to produce English text. Translation is optional and does not require a separate model.
3. Choose the spoken/input language or leave `Auto detect` enabled.
4. Enable word-level alignment for word timestamps in Transcribe mode. If WhisperX has no usable alignment model for the detected language, the transcript still completes and the UI shows a warning.
5. Enable speaker diarization only after accepting the pyannote terms and creating a Hugging Face read token. The token is used for the request and is not saved to disk.
6. Choose **Audio file** to drop/select a media file, or choose **Microphone** to record speech in the browser. Stop the recording to create a previewable audio file, then start transcription. Use the **Abort** button in the progress panel to cancel a queued/running transcription or model-download job. Queued jobs are cancelled immediately. Running native inference is stopped at the next safe stage boundary; the active WhisperX/Pyannote call is not force-killed, to avoid corrupting the Python process or GPU state.
7. When transcription or translation completes, use the Playback Preview player to listen while the transcript follows the current line and aligned word. Click a line timestamp or word to jump to that moment.
8. Download TXT/SRT/VTT/JSON from the completed job. The Lyrics / Word Timing section also provides LRC (line timestamps), ELRC (per-word timestamps when aligned), and TTML (timed paragraphs and word spans when aligned).

### Model download size and performance

The first use of each model downloads its weights. Large models can require several GB of disk space and substantial RAM/VRAM. Start with `small` or `base` if you are unsure. Lower the batch size if you run out of GPU memory. CPU inference works but can be much slower than a supported NVIDIA GPU.

## Local REST API

The server binds to `127.0.0.1` only; it is not exposed to other computers on your network.

### API versions

The server exposes both OpenAI-style synchronous routes and native asynchronous WhisperX routes. The older `/api` routes remain available for compatibility.

| Route | Purpose |
|---|---|
| `POST /v1/audio/transcriptions` | Synchronous OpenAI-compatible transcription. Accepts multipart `file`, `model`, `language`, `response_format`, and `timestamp_granularities[]`. |
| `POST /v1/audio/translations` | Synchronous OpenAI-style translation into English. |
| `POST /v2/audio/transcriptions` | Native asynchronous WhisperX job. Accepts `file` (or legacy `audio`), `task=transcribe|translate`, model/device/compute options, alignment and diarization. Returns a job ID. |
| `GET /v2/audio/transcriptions/{job_id}` | Poll progress and retrieve the completed result. |
| `POST /v2/audio/transcriptions/{job_id}/abort` | Request safe cancellation. |
| `GET /v2/audio/transcriptions/{job_id}/content` | Retrieve completed transcript data. |
| `GET /v2/audio/transcriptions/{job_id}/exports/{format}` | Download TXT/SRT/VTT/JSON/LRC/ELRC/TTML. |
| `GET /v2/audio/transcriptions/{job_id}/media` | Playback media with byte-range seeking. |

`/v1` is synchronous, so the HTTP request waits until inference completes and has no job progress/abort endpoint. `/v2` is recommended for the local Web UI and tools that need progress, cancellation, playback, and exports. `model=whisper-1` is accepted as an alias for the local `small` model; local WhisperX model names are also accepted.

### API examples

OpenAI-compatible transcription (word timestamps require `verbose_json`):

```bat
curl -X POST http://127.0.0.1:8765/v1/audio/transcriptions ^
  -F "file=@sample.mp3" ^
  -F "model=whisper-1" ^
  -F "language=id" ^
  -F "response_format=verbose_json" ^
  -F "timestamp_granularities[]=word"
```

OpenAI-style English translation:

```bat
curl -X POST http://127.0.0.1:8765/v1/audio/translations ^
  -F "file=@sample.mp3" ^
  -F "model=whisper-1" ^
  -F "response_format=verbose_json"
```

Asynchronous native v2 translation:

```bat
curl -X POST http://127.0.0.1:8765/v2/audio/transcriptions ^
  -F "file=@sample.mp3" ^
  -F "task=translate" ^
  -F "model=small" ^
  -F "language=auto" ^
  -F "device=auto"
```

The v2 response includes `job_id`. Poll `/v2/audio/transcriptions/<job_id>` until `status=completed`; call the `/abort` sub-route to request cancellation. Translation uses WhisperX's English translation task. It keeps segment timestamps, but word-level alignment is not run because the generated English words do not correspond phonetically to speech in the original language. Speaker diarization remains available.

The standalone sample client is included at `static/WhisperX-Local-API-Sample.html`. Open it at `http://127.0.0.1:8765/static/WhisperX-Local-API-Sample.html` to select v1 or v2 and Transcribe or Translate.

- `GET /api/health` — runtime, WhisperX and CUDA status.
- `GET /api/models` — available transcription models.
- `POST /api/jobs` — multipart upload and start a transcription job.
- `GET /api/jobs/{job_id}` — poll job status/result.
- `GET /api/jobs` — recent in-memory jobs.
- `POST /api/models/download` — download/cache a model.
- `POST /api/jobs/{job_id}/abort` — request cancellation of a queued or running job. Running inference stops at the next safe checkpoint.
- `GET /api/jobs/{job_id}/files/{txt|srt|vtt|json|lrc|elrc|ttml}` — fetch an export.
- `GET /api/jobs/{job_id}/media` — stream the source media with HTTP byte-range support for browser playback/seeking.
- `GET /docs` — interactive API documentation.

Example using curl:

```bat
curl -X POST http://127.0.0.1:8765/api/jobs ^
  -F "audio=@sample.mp3" ^
  -F "model=small" ^
  -F "device=auto" ^
  -F "language=id" ^
  -F "align=true"
```

The response contains a `job_id`. Poll `GET http://127.0.0.1:8765/api/jobs/<job_id>` until `status` is `completed`, then retrieve `result.files.srt` or the other export URLs.

## Diarization setup

Speaker diarization needs a Hugging Face account/token and acceptance of the gated model conditions. Follow the `Speaker Diarization` section in the [official WhisperX README](https://github.com/m-bain/WhisperX#speaker-diarization) and accept the pyannote model terms before entering a read token into the UI. The token is not written into project settings or logs by this app.


### Offline operation and cached models

- Persistent model/cache locations are inside this portable folder: `models/faster-whisper/` for faster-whisper ASR checkpoints, `models/huggingface/` (the Hugging Face Hub cache) for alignment and other Hub-hosted assets, and `models/torch/` for Torch cache data. These are ordinary files on disk, not temporary RAM downloads; they remain after closing the app or restarting Windows. Do not delete `models/` if you want to retain downloads.
- `Start_WebUI.bat` keeps automatic online/offline detection. Use `Start_WebUI_Offline.bat` to force offline mode and prevent Hugging Face download/metadata requests.
- The deprecated `TRANSFORMERS_CACHE` setting is cleared; the project uses `HF_HOME` and `HF_HUB_CACHE`.
- `Download_Model.bat` downloads the selected faster-whisper ASR model. Alignment assets are fetched on first use for each language while online. To use alignment offline, run a successful online transcription with alignment for each required language first. Diarization assets also need to be cached before offline diarization; gated Pyannote assets require accepted model terms and a valid access token during preparation.

- At server startup the app performs a short Hugging Face connectivity check. If Hugging Face is unreachable, it automatically enables `HF_HUB_OFFLINE`, `TRANSFORMERS_OFFLINE`, and `HF_DATASETS_OFFLINE` for this server process. WhisperX is also called with `local_files_only=True` in this mode, so model loading never starts a Hub download/retry loop. Model and alignment/diarization requests use local caches only and fail promptly with a clear message if required files are missing.
- Set `WHISPERX_OFFLINE_MODE=1` before starting the server to force offline mode, or `WHISPERX_OFFLINE_MODE=0` to force online mode even when the startup probe fails. Example: add `set WHISPERX_OFFLINE_MODE=1` to `Start_WebUI.bat` for a permanently offline machine.
- The model-download endpoint checks the local faster-whisper and Hugging Face snapshot caches first. If the selected model is complete, the UI reports **Already downloaded** immediately and does not queue another download.
- Offline transcription works only when the selected ASR model and any optional alignment/diarization models are already cached. Download missing models and Pyannote assets while online before disconnecting.

## Troubleshooting

- **`WhisperX dependencies are missing or broken`:** run `Setup.bat` again.
- **CUDA not detected:** use `Setup_GPU_CUDA128.bat`, confirm the NVIDIA driver, CUDA 12.x, cuBLAS 12 and cuDNN 9 are installed and available on PATH, then check the health card. CPU mode remains available.
- **TorchCodec / FFmpeg DLL error:** run `Download_FFmpeg_Shared.bat`. It downloads FFmpeg 7.1.1 full-build-shared from Gyan's GitHub Release, verifies the pinned SHA-256, then installs `ffmpeg.exe` and the shared DLLs. This project pins FFmpeg 7.1.1 because its PyTorch 2.8 / TorchCodec 0.7 pairing requires FFmpeg major 4-7; do not use FFmpeg 8/9 with this dependency set. For a manual import, use `Configure_FFmpeg_Shared.bat` with a compatible FFmpeg 4-7 full-shared folder. The app registers the DLL directory with `os.add_dll_directory()` before importing WhisperX/pyannote.
- **Model download status stuck at Starting:** the UI now checks the local cache first. A complete cached model is shown as **Already downloaded** immediately without creating a download job.
- **Offline HF config/download retries:** startup auto-detects Hugging Face connectivity and enables local-only mode if unreachable. Missing model files fail immediately with a cache-specific message instead of repeatedly requesting config files. Set `WHISPERX_OFFLINE_MODE=0` in `Start_WebUI.bat` to force online mode, or `1` to force offline mode.
- **Out of memory:** use a smaller model and lower the batch size; on CPU use `int8` or `Auto` precision.
- **Port 8765 is already in use:** stop the other process using it, or change the port in `Start_WebUI.bat` and update the API base URL in the README.

## Notes

- This is a local developer utility, not a public multi-user server. It has no login because it is deliberately bound to loopback only. Do not change the host to `0.0.0.0` without adding authentication and appropriate security controls.
- Setup and first-time model downloads require internet access. After downloading the ASR model and any optional alignment/diarization assets you need, transcription runs locally. In auto-detected offline mode, the app does not attempt Hugging Face network downloads.
- WhisperX is an upstream project with its own license and model dependencies. Review the respective model licenses/terms for your use case.


## Microphone recording

The Web UI can record microphone input in supported browsers using `getUserMedia()` and `MediaRecorder`. Select **Microphone**, grant browser permission, record, and stop; the resulting WebM/Opus, OGG/Opus, or MP4 audio is added as a normal upload and can be previewed before transcription. The microphone stream is stopped when the recording ends or the source tab changes. Browser microphone access requires a secure context (localhost or HTTPS); a plain HTTP page on a LAN IP may not be allowed to request microphone access.

## Upload preview and automatic low-memory fallback

The main Web UI now creates a local browser preview as soon as an audio/video file is selected. Use **Play / Pause** and the seek slider to inspect the file before uploading it for processing. The preview uses a browser object URL; it does not upload the media until Start is pressed. If the browser cannot decode the file's codec, the preview shows a notice but the file can still be sent to WhisperX.

The **Auto fallback to Small** option is enabled by default. If model loading or ASR inference raises a recognized memory-pressure error, the worker releases the failed model, runs garbage collection, clears the CUDA cache, and retries larger-than-Small requests with the official Whisper `small` model at batch size 1. It first retries on the selected device; if CUDA still runs out of memory, it retries Small on CPU with INT8. If the selected model is already `small`, the recovery path can retry Small with batch size 1 and/or on CPU/INT8. If the user selected `base` or `tiny`, the app does not upgrade to a larger model; it keeps that selected model and tries a safer batch size, precision, or CPU device. The retry occurs in the same worker process; the Web UI/API server does not restart. The selected and effective model are reported in the job result, and a warning is included in the transcript metadata. Disable the checkbox or send `auto_fallback=false` to turn this off.

There is no official WhisperX/Whisper `nano` checkpoint in the supported model list. Small is the default/balanced fallback target for larger models; requests for Tiny or Base are kept at their selected size. Fallback is limited to memory-related errors; missing model files, invalid settings, missing DLLs, and other unrelated failures remain visible as errors instead of being silently hidden.

## Calling the API from another local port (CORS)

WhisperX Studio listens on `http://127.0.0.1:8765`. Browsers treat a frontend
on another port (for example `http://localhost:3000`) as a different origin.
The API now enables CORS for `localhost` and `127.0.0.1` on local development
ports, including ports `3000` and `5173`. This applies to the v1, v2, legacy
`/api`, media, and export routes, including browser preflight requests.

Example from a frontend running on port 3000:

```js
const response = await fetch("http://127.0.0.1:8765/api/health");
const health = await response.json();
```

To permit additional trusted origins (such as a GitHub Pages site running on the same PC), set `WHISPERX_CORS_ORIGINS` before starting the server or uncomment it in `Start_WebUI.bat` (which is also used by `Start_WebUI_Offline.bat`). Separate multiple origins with commas and use the **origin only** (scheme + host + optional port, no path or trailing slash):

```bat
set "WHISPERX_CORS_ORIGINS=https://yourname.github.io"
Start_WebUI.bat
```

When an allowed origin sends `Access-Control-Request-Private-Network: true` during preflight (as Chrome/Edge do when a public HTTPS page calls `http://127.0.0.1:8765`), the server responds with `Access-Control-Allow-Private-Network: true` and updates `Vary`.

**Browser notes for HTTPS pages (e.g. GitHub Pages):**
- Chrome/Edge may show a Local Network Access permission prompt the first time the site calls `http://127.0.0.1:8765`.
- `127.0.0.1` always refers to the visitor's own PC.
- Safari often blocks `https://` → `http://127.0.0.1`; use an HTTPS tunnel (e.g. `cloudflared tunnel --url http://127.0.0.1:8765`) if you need Safari support.

CORS only controls which browser origins may read API responses; it is not
authentication. Keep the API bound to `127.0.0.1` for same-PC development.
Do not expose it to a network or add untrusted origins unless you also add
authentication and appropriate network protections.
