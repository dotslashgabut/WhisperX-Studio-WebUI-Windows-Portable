from __future__ import annotations

import asyncio
import gc
import json
import mimetypes
import os
import re
import shutil
import threading
import urllib.request
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from xml.etree import ElementTree as ET

from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, PlainTextResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles

ROOT = Path(__file__).resolve().parent
STATIC_DIR = ROOT / "static"
UPLOAD_DIR = ROOT / "uploads"
OUTPUT_DIR = ROOT / "outputs"
MODEL_DIR = ROOT / "models"
ASR_MODEL_DIR = MODEL_DIR / "faster-whisper"
HF_HOME = MODEL_DIR / "huggingface"

for folder in (UPLOAD_DIR, OUTPUT_DIR, MODEL_DIR, ASR_MODEL_DIR, HF_HOME):
    folder.mkdir(parents=True, exist_ok=True)

# Keep all model/cache writes inside this portable project folder.
# Ignore a legacy TRANSFORMERS_CACHE inherited from the Windows environment.
os.environ.pop("TRANSFORMERS_CACHE", None)
os.environ.setdefault("HF_HOME", str(HF_HOME))
os.environ.setdefault("HF_HUB_CACHE", str(HF_HOME / "hub"))
os.environ.setdefault("HUGGINGFACE_HUB_CACHE", str(HF_HOME / "hub"))
# Transformers uses HF_HOME / HF_HUB_CACHE; TRANSFORMERS_CACHE is deprecated.
os.environ.setdefault("TORCH_HOME", str(MODEL_DIR / "torch"))
os.environ.setdefault("XDG_CACHE_HOME", str(ROOT / "cache"))
os.environ.setdefault("HF_HUB_DISABLE_TELEMETRY", "1")
# Bound network timeouts even in online mode; in offline mode the Hub client
# is switched to local-files-only before WhisperX/Transformers are imported.
os.environ.setdefault("HF_HUB_ETAG_TIMEOUT", "2")
os.environ.setdefault("HF_HUB_DOWNLOAD_TIMEOUT", "10")


def _probe_huggingface(timeout: float = 1.5) -> bool:
    """Quick startup probe. A failure means treat this process as offline by default."""
    try:
        request = urllib.request.Request(
            "https://huggingface.co", headers={"User-Agent": "WhisperX-Studio/1.0"}
        )
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return 200 <= int(getattr(response, "status", 200)) < 500
    except Exception:
        return False


_OFFLINE_SETTING = os.environ.get("WHISPERX_OFFLINE_MODE", "auto").strip().lower()
if _OFFLINE_SETTING in {"1", "true", "yes", "on", "offline"}:
    OFFLINE_MODE = True
    OFFLINE_MODE_REASON = "Offline mode explicitly enabled"
elif _OFFLINE_SETTING in {"0", "false", "no", "off", "online"}:
    OFFLINE_MODE = False
    OFFLINE_MODE_REASON = "Online mode explicitly enabled"
else:
    # Respect a user's explicit Hugging Face offline setting; otherwise probe once.
    _explicit_hf_offline = os.environ.get("HF_HUB_OFFLINE", "").strip().lower() in {"1", "true", "yes"}
    OFFLINE_MODE = _explicit_hf_offline or not _probe_huggingface()
    OFFLINE_MODE_REASON = (
        "HF_HUB_OFFLINE was already enabled" if _explicit_hf_offline
        else "Hugging Face is unreachable at startup; using cached files only" if OFFLINE_MODE
        else "Hugging Face is reachable"
    )

if OFFLINE_MODE:
    os.environ["HF_HUB_OFFLINE"] = "1"
    os.environ["TRANSFORMERS_OFFLINE"] = "1"
    os.environ["HF_DATASETS_OFFLINE"] = "1"
elif _OFFLINE_SETTING in {"0", "false", "no", "off", "online"}:
    os.environ["HF_HUB_OFFLINE"] = "0"
    os.environ["TRANSFORMERS_OFFLINE"] = "0"
    os.environ["HF_DATASETS_OFFLINE"] = "0"


def _model_repo_cache_name(model_name: str) -> str:
    return f"models--Systran--faster-whisper-{model_name}"


def _is_complete_faster_whisper_snapshot(folder: Path) -> bool:
    """Recognize a usable CTranslate2 faster-whisper model snapshot."""
    if not folder.is_dir():
        return False
    core_ok = (folder / "model.bin").is_file() and (folder / "config.json").is_file()
    tokenizer_ok = any((folder / name).is_file() for name in ("tokenizer.json", "vocabulary.txt", "vocabulary.json"))
    return core_ok and tokenizer_ok


def find_cached_model(model_name: str) -> Path | None:
    """Find complete model files in both project-local and Hugging Face cache layouts."""
    roots = [
        ASR_MODEL_DIR,
        Path(os.environ.get("HF_HUB_CACHE", HF_HOME / "hub")),
        HF_HOME / "hub",
    ]
    seen: set[str] = set()
    for root in roots:
        try:
            root = root.resolve()
        except Exception:
            continue
        if str(root) in seen or not root.exists():
            continue
        seen.add(str(root))
        # Optional direct-folder layouts used by manual/local model imports.
        for direct in (root / model_name, root / f"faster-whisper-{model_name}"):
            if _is_complete_faster_whisper_snapshot(direct):
                return direct
        repo_cache = root / _model_repo_cache_name(model_name)
        snapshots = repo_cache / "snapshots"
        if snapshots.is_dir():
            try:
                candidates = sorted(
                    (entry for entry in snapshots.iterdir() if entry.is_dir()),
                    key=lambda entry: entry.stat().st_mtime,
                    reverse=True,
                )
            except OSError:
                candidates = []
            for candidate in candidates:
                if _is_complete_faster_whisper_snapshot(candidate):
                    return candidate
    return None


def model_cache_status(model_name: str) -> dict[str, Any]:
    cached_path = find_cached_model(model_name)
    return {
        "downloaded": cached_path is not None,
        "path": str(cached_path) if cached_path else None,
        "offline_mode": OFFLINE_MODE,
    }

# TorchCodec on Windows searches FFmpeg shared DLLs through the Windows DLL loader.
# Keep the add_dll_directory handle alive for the full process lifetime.
_DLL_DIRECTORY_HANDLES: list[Any] = []
FFMPEG_BIN = ROOT / "tools" / "ffmpeg" / "bin"
if os.name == "nt" and FFMPEG_BIN.exists():
    os.environ["PATH"] = str(FFMPEG_BIN) + os.pathsep + os.environ.get("PATH", "")
    try:
        _DLL_DIRECTORY_HANDLES.append(os.add_dll_directory(str(FFMPEG_BIN)))
    except (AttributeError, OSError):
        pass

app = FastAPI(
    title="WhisperX Local API",
    description="Local transcription and English translation API and browser interface backed by WhisperX. Includes synchronous OpenAI-style v1 routes, asynchronous WhisperX v2 jobs, and legacy /api routes.",
    version="1.5.1",
)

# Allow a frontend served from another local development port (for example
# http://localhost:3000) to call this API at http://127.0.0.1:8765.
# The regex is deliberately limited to localhost/127.0.0.1; do not use '*'
# together with credentials for a local service. Additional trusted origins
# (for example a LAN-hosted frontend) can be added via
# WHISPERX_CORS_ORIGINS="https://app.example.test,http://192.168.1.20:3000".
def _cors_origins_from_environment() -> list[str]:
    raw = os.environ.get("WHISPERX_CORS_ORIGINS", "").strip()
    if raw:
        return [origin.strip().rstrip("/") for origin in raw.split(",") if origin.strip()]
    return [
        "http://localhost:3000",
        "http://127.0.0.1:3000",
        "http://localhost:5173",
        "http://127.0.0.1:5173",
    ]


app.add_middleware(
    CORSMiddleware,
    allow_origins=_cors_origins_from_environment(),
    # Permit any port on loopback for local dev servers while rejecting
    # arbitrary remote origins unless explicitly listed above.
    allow_origin_regex=r"^https?://(localhost|127\.0\.0\.1)(:\d+)?$",
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=[
        "Content-Disposition", "Content-Length", "Accept-Ranges",
        "Content-Range", "X-Request-ID",
    ],
    max_age=600,
)


# Added after CORSMiddleware so it wraps outside it and decorates OPTIONS preflight responses.
@app.middleware("http")
async def _allow_private_network(request: Request, call_next):
    response = await call_next(request)
    if (
        request.headers.get("access-control-request-private-network") == "true"
        and response.headers.get("access-control-allow-origin")
    ):
        response.headers["Access-Control-Allow-Private-Network"] = "true"
        vary = response.headers.get("Vary", "")
        if "Access-Control-Request-Private-Network" not in vary:
            response.headers["Vary"] = (
                f"{vary}, Access-Control-Request-Private-Network"
                if vary
                else "Access-Control-Request-Private-Network"
            )
    return response

app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")

JOBS: dict[str, dict[str, Any]] = {}
JOBS_LOCK = threading.Lock()
JOB_CANCEL_EVENTS: dict[str, threading.Event] = {}
JOB_FUTURES: dict[str, Any] = {}
JOB_UPLOAD_PATHS: dict[str, Path] = {}
# WhisperX models are memory-heavy. Serialize inference/model downloads by default.
EXECUTOR = ThreadPoolExecutor(max_workers=1, thread_name_prefix="whisperx")


class JobAborted(Exception):
    """Raised at safe checkpoints when a user requests job cancellation."""


def job_abort_requested(job_id: str) -> bool:
    with JOBS_LOCK:
        cancel_event = JOB_CANCEL_EVENTS.get(job_id)
    return bool(cancel_event is not None and cancel_event.is_set())


def check_job_abort(job_id: str) -> None:
    if job_abort_requested(job_id):
        raise JobAborted("The user requested cancellation.")


def cleanup_job_tracking(job_id: str) -> None:
    with JOBS_LOCK:
        JOB_CANCEL_EVENTS.pop(job_id, None)
        JOB_FUTURES.pop(job_id, None)
        JOB_UPLOAD_PATHS.pop(job_id, None)

ALLOWED_EXTENSIONS = {
    ".wav", ".mp3", ".m4a", ".aac", ".flac", ".ogg", ".opus", ".wma",
    ".mp4", ".mkv", ".mov", ".webm", ".avi", ".mpeg", ".mpg",
}
SUPPORTED_MODELS = ["tiny", "base", "small", "medium", "large-v2", "large-v3", "turbo"]


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def set_job(job_id: str, **updates: Any) -> None:
    with JOBS_LOCK:
        if job_id in JOBS:
            # Do not let a late progress update overwrite an abort request.
            current_status = JOBS[job_id].get("status")
            requested_status = updates.get("status")
            if current_status == "cancelling" and requested_status not in {"cancelled", "failed"}:
                return
            JOBS[job_id].update(updates)
            JOBS[job_id]["updated_at"] = utc_now()


def clean_error(exc: BaseException, secret: str | None = None) -> str:
    message = f"{type(exc).__name__}: {exc}"
    if secret:
        message = message.replace(secret, "[redacted token]")
    return message[:3000]


_MEMORY_ERROR_MARKERS = (
    "out of memory",
    "not enough memory",
    "failed to allocate",
    "cannot allocate memory",
    "can't allocate memory",
    "bad allocation",
    "bad_alloc",
    "std::bad_alloc",
    "cublas_status_alloc_failed",
    "cuda error: memory allocation",
    "cuda malloc",
    "memory allocation failed",
    "allocator ran out",
)


def is_memory_pressure_error(exc: BaseException) -> bool:
    """Return True only for errors that plausibly improve with a smaller model."""
    if isinstance(exc, MemoryError):
        return True
    message = str(exc).lower()
    return any(marker in message for marker in _MEMORY_ERROR_MARKERS)


def clear_inference_memory(torch_module: Any) -> None:
    """Release Python model references and ask CUDA to release cached blocks."""
    gc.collect()
    try:
        if torch_module is not None and torch_module.cuda.is_available():
            torch_module.cuda.empty_cache()
            try:
                torch_module.cuda.ipc_collect()
            except Exception:
                pass
    except Exception:
        # Cleanup is best-effort; never hide the original inference error.
        pass


def is_memory_pressure_error_text(message: str) -> bool:
    lower = str(message).lower()
    return any(marker in lower for marker in _MEMORY_ERROR_MARKERS)


def ctranslate2_cuda_ready() -> tuple[bool, str | None]:
    """Check CTranslate2's CUDA runtime as well as Torch's CUDA runtime."""
    try:
        import ctranslate2
        supported = ctranslate2.get_supported_compute_types("cuda")
        if not supported:
            return False, "CTranslate2 reported no CUDA compute types."
        return True, None
    except Exception as exc:
        return False, clean_error(exc)


def ts(value: float) -> str:
    value = max(0.0, float(value or 0.0))
    total_ms = int(round(value * 1000))
    hours, total_ms = divmod(total_ms, 3_600_000)
    minutes, total_ms = divmod(total_ms, 60_000)
    seconds, millis = divmod(total_ms, 1000)
    return f"{hours:02d}:{minutes:02d}:{seconds:02d},{millis:03d}"


def format_srt(segments: list[dict[str, Any]]) -> str:
    rows: list[str] = []
    for index, segment in enumerate(segments, start=1):
        text = str(segment.get("text", "")).strip()
        speaker = segment.get("speaker") or segment.get("speaker_id")
        if speaker:
            text = f"{speaker}: {text}"
        rows.append(
            f"{index}\n{ts(segment.get('start', 0))} --> {ts(segment.get('end', 0))}\n{text}\n"
        )
    return "\n".join(rows)


def format_vtt(segments: list[dict[str, Any]]) -> str:
    rows = ["WEBVTT", ""]
    for segment in segments:
        start = ts(segment.get("start", 0)).replace(",", ".")
        end = ts(segment.get("end", 0)).replace(",", ".")
        text = str(segment.get("text", "")).strip()
        speaker = segment.get("speaker") or segment.get("speaker_id")
        if speaker:
            text = f"{speaker}: {text}"
        rows.extend([f"{start} --> {end}", text, ""])
    return "\n".join(rows)


def _seconds(value: Any, fallback: float = 0.0) -> float:
    try:
        number = float(value)
        if number == number and number not in (float("inf"), float("-inf")):
            return max(0.0, number)
    except (TypeError, ValueError):
        pass
    return max(0.0, fallback)


def _lrc_time(value: Any) -> str:
    """LRC timestamps use [minutes:seconds.centiseconds]."""
    centiseconds = int(round(_seconds(value) * 100))
    minutes, remainder = divmod(centiseconds, 6000)
    seconds, fraction = divmod(remainder, 100)
    return f"{minutes:02d}:{seconds:02d}.{fraction:02d}"


def _ttml_time(value: Any) -> str:
    """TTML media clock time in HH:MM:SS.mmm format."""
    milliseconds = int(round(_seconds(value) * 1000))
    hours, milliseconds = divmod(milliseconds, 3_600_000)
    minutes, milliseconds = divmod(milliseconds, 60_000)
    seconds, milliseconds = divmod(milliseconds, 1000)
    return f"{hours:02d}:{minutes:02d}:{seconds:02d}.{milliseconds:03d}"


def _segment_speaker(segment: dict[str, Any]) -> str | None:
    value = segment.get("speaker") or segment.get("speaker_id")
    return str(value).strip() if value else None


def _word_text(word: dict[str, Any]) -> str:
    return str(word.get("word") or word.get("text") or "")


def format_lrc(segments: list[dict[str, Any]]) -> str:
    """Create line-synced LRC using WhisperX segment start times."""
    rows: list[str] = []
    for segment in segments:
        text = str(segment.get("text", "")).strip()
        if not text:
            continue
        speaker = _segment_speaker(segment)
        if speaker:
            text = f"{speaker}: {text}"
        rows.append(f"[{_lrc_time(segment.get('start', 0))}]{text}")
    return "\n".join(rows) + ("\n" if rows else "")


def format_elrc(segments: list[dict[str, Any]]) -> str:
    """Create enhanced LRC with per-word timestamps when alignment is available.

    Unaligned/missing word times fall back to the containing segment start. The
    output remains valid line-synced lyric text even when alignment was skipped.
    """
    rows: list[str] = []
    for segment in segments:
        line_text = str(segment.get("text", "")).strip()
        if not line_text:
            continue
        line_start = _lrc_time(segment.get("start", 0))
        speaker = _segment_speaker(segment)
        prefix = f"{speaker}: " if speaker else ""
        words = segment.get("words") or []
        timed_words: list[str] = []
        for word in words:
            if not isinstance(word, dict):
                continue
            value = _word_text(word)
            if not value:
                continue
            word_time = _lrc_time(_seconds(word.get("start"), _seconds(segment.get("start", 0))))
            timed_words.append(f"<{word_time}>{value}")
        lyric_text = "".join(timed_words) if timed_words else line_text
        rows.append(f"[{line_start}]{prefix}{lyric_text}")
    return "\n".join(rows) + ("\n" if rows else "")


def format_ttml(segments: list[dict[str, Any]], language: str = "und") -> str:
    """Create TTML with timed paragraph cues and word spans when available."""
    tt_ns = "http://www.w3.org/ns/ttml"
    ttp_ns = "http://www.w3.org/ns/ttml#parameter"
    tts_ns = "http://www.w3.org/ns/ttml#styling"
    ET.register_namespace("", tt_ns)
    ET.register_namespace("ttp", ttp_ns)
    ET.register_namespace("tts", tts_ns)
    xml_ns = "http://www.w3.org/XML/1998/namespace"

    root = ET.Element(
        f"{{{tt_ns}}}tt",
        {
            f"{{{xml_ns}}}lang": language or "und",
            f"{{{ttp_ns}}}timeBase": "media",
        },
    )
    head = ET.SubElement(root, f"{{{tt_ns}}}head")
    styling = ET.SubElement(head, f"{{{tt_ns}}}styling")
    ET.SubElement(
        styling,
        f"{{{tt_ns}}}style",
        {
            f"{{{xml_ns}}}id": "defaultStyle",
            f"{{{tts_ns}}}fontFamily": "sansSerif",
            f"{{{tts_ns}}}fontSize": "100%",
        },
    )
    body = ET.SubElement(root, f"{{{tt_ns}}}body")
    div = ET.SubElement(body, f"{{{tt_ns}}}div")

    for segment in segments:
        text = str(segment.get("text", "")).strip()
        if not text:
            continue
        start = _seconds(segment.get("start", 0))
        end = max(start, _seconds(segment.get("end", start), start))
        paragraph = ET.SubElement(
            div,
            f"{{{tt_ns}}}p",
            {
                "begin": _ttml_time(start),
                "end": _ttml_time(end),
                f"{{{xml_ns}}}space": "preserve",
                "style": "defaultStyle",
            },
        )
        speaker = _segment_speaker(segment)
        words = segment.get("words") or []
        valid_words = [w for w in words if isinstance(w, dict) and _word_text(w)]
        if speaker and valid_words:
            speaker_span = ET.SubElement(paragraph, f"{{{tt_ns}}}span")
            speaker_span.text = f"{speaker}: "

        if valid_words:
            for word in valid_words:
                value = _word_text(word)
                word_start = word.get("start")
                word_end = word.get("end")
                attrs: dict[str, str] = {}
                if word_start is not None:
                    attrs["begin"] = _ttml_time(word_start)
                if word_end is not None:
                    attrs["end"] = _ttml_time(word_end)
                span = ET.SubElement(paragraph, f"{{{tt_ns}}}span", attrs)
                span.text = value
        else:
            paragraph.text = (f"{speaker}: " if speaker else "") + text

    xml_body = ET.tostring(root, encoding="unicode", xml_declaration=False)
    return '<?xml version="1.0" encoding="UTF-8"?>\n' + xml_body + "\n"


def output_files(job_id: str, payload: dict[str, Any]) -> dict[str, str]:
    folder = OUTPUT_DIR / job_id
    folder.mkdir(parents=True, exist_ok=True)
    segments = payload.get("segments", [])
    (folder / "transcript.txt").write_text(
        "\n".join(str(s.get("text", "")).strip() for s in segments), encoding="utf-8"
    )
    (folder / "transcript.srt").write_text(format_srt(segments), encoding="utf-8-sig")
    (folder / "transcript.vtt").write_text(format_vtt(segments), encoding="utf-8")
    (folder / "transcript.json").write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, default=str), encoding="utf-8"
    )
    (folder / "lyrics.lrc").write_text(format_lrc(segments), encoding="utf-8-sig")
    (folder / "lyrics.elrc").write_text(format_elrc(segments), encoding="utf-8-sig")
    (folder / "lyrics.ttml").write_text(
        format_ttml(segments, str(payload.get("output_language") or payload.get("language") or "und")), encoding="utf-8"
    )
    return {
        name: f"/api/jobs/{job_id}/files/{name}"
        for name in ("txt", "srt", "vtt", "json", "lrc", "elrc", "ttml")
    }


def run_transcription(
    job_id: str,
    audio_path: Path,
    model_name: str,
    device_choice: str,
    compute_choice: str,
    language: str | None,
    batch_size: int,
    do_align: bool,
    do_diarize: bool,
    hf_token: str | None,
    min_speakers: int | None,
    max_speakers: int | None,
    task: str = "transcribe",
    auto_fallback: bool = True,
) -> None:
    try:
        check_job_abort(job_id)
        set_job(job_id, status="running", progress=4, message="Preparing local inference…")

        import torch
        import whisperx
        check_job_abort(job_id)

        cuda_ok = bool(torch.cuda.is_available())
        cuda_error = None
        if cuda_ok:
            cuda_ok, cuda_error = ctranslate2_cuda_ready()

        if device_choice == "cuda":
            if not cuda_ok:
                raise RuntimeError(
                    "CUDA was selected, but the WhisperX runtime is not CUDA-ready. "
                    "Check the NVIDIA driver, CUDA 12, cuBLAS, and cuDNN 9 DLLs. "
                    + (cuda_error or "PyTorch could not detect a CUDA GPU.")
                )
            device = "cuda"
        elif device_choice == "cpu":
            device = "cpu"
        else:
            device = "cuda" if cuda_ok else "cpu"

        if compute_choice == "auto":
            compute_type = "float16" if device == "cuda" else "int8"
        else:
            compute_type = compute_choice

        requested_model = model_name
        effective_batch_size = max(1, min(int(batch_size), 64))
        fallback_used = False
        fallback_reason: str | None = None

        action_label = "translating speech into English" if task == "translate" else "running speech recognition"
        set_job(job_id, progress=8, message=f"Reading audio and {action_label}…")
        audio = whisperx.load_audio(str(audio_path))
        check_job_abort(job_id)
        duration = float(len(audio)) / 16000.0

        def run_asr_once(model_to_load: str, device_to_use: str, compute_to_use: str, batch_to_use: int, progress: int) -> dict[str, Any]:
            loaded_model = None
            set_job(
                job_id,
                progress=progress,
                message=f"Loading {model_to_load} on {device_to_use.upper()} ({compute_to_use})…",
                model=model_to_load,
                device=device_to_use,
            )
            try:
                check_job_abort(job_id)
                cached_model_path = find_cached_model(model_to_load)
                if OFFLINE_MODE and not cached_model_path:
                    raise RuntimeError(
                        f"Offline mode is active and the '{model_to_load}' model is not fully cached. "
                        "Connect to the internet and download this model first, or select a model already present in the local cache. "
                        "To force online mode at startup, set WHISPERX_OFFLINE_MODE=0 in Start_WebUI.bat."
                    )
                # Pass the local snapshot path directly when available. This avoids
                # even a metadata request to Hugging Face when the model is cached.
                model_reference = str(cached_model_path) if cached_model_path else model_to_load
                loaded_model = whisperx.load_model(
                    model_reference,
                    device_to_use,
                    compute_type=compute_to_use,
                    download_root=str(ASR_MODEL_DIR),
                    task=task,
                    local_files_only=OFFLINE_MODE,
                )
                check_job_abort(job_id)
                set_job(job_id, progress=min(progress + 12, 38), message=f"Running {action_label} with {model_to_load}…")
                result = loaded_model.transcribe(
                    audio,
                    batch_size=batch_to_use,
                    language=language,
                    task=task,
                )
                check_job_abort(job_id)
                return result
            finally:
                # A failed load/inference may leave a partially-created model.
                loaded_model = None
                clear_inference_memory(torch)

        try:
            asr_result = run_asr_once(model_name, device, compute_type, effective_batch_size, 12)
        except Exception as primary_exc:
            if not auto_fallback or not is_memory_pressure_error(primary_exc):
                raise

            fallback_reason = clean_error(primary_exc)
            # Drop the traceback before collecting memory: it can retain frames
            # from native model initialization and inference.
            try:
                primary_exc.__traceback__ = None
            except Exception:
                pass
            del primary_exc
            clear_inference_memory(torch)

            # Small is the default/balanced recovery target. Never move a user
            # who explicitly selected Tiny or Base up to a larger model: for
            # those requests, retry the same model with a safer batch/precision.
            model_rank = {"tiny": 0, "base": 1, "small": 2, "medium": 3, "turbo": 4, "large-v2": 5, "large-v3": 5}
            fallback_model = "small" if model_rank.get(requested_model, 2) > model_rank["small"] else requested_model
            fallback_cuda_compute = (
                compute_type
                if compute_type in {"int8", "int8_float16"}
                else ("float16" if device == "cuda" else "int8")
            )

            fallback_candidates: list[tuple[str, str, str]] = []
            # First try the fallback model on the selected device with batch=1.
            # This is especially useful when the original OOM was caused by
            # batch size rather than model loading.
            first_candidate = (fallback_model, device, fallback_cuda_compute)
            if first_candidate != (model_name, device, compute_type) or effective_batch_size > 1:
                fallback_candidates.append(first_candidate)

            # If CUDA still cannot fit the fallback model, retry it on CPU/INT8.
            if device == "cuda":
                fallback_candidates.append((fallback_model, "cpu", "int8"))
            # For a custom CPU precision, try INT8 as a lower-memory alternative.
            elif compute_type != "int8":
                fallback_candidates.append((fallback_model, "cpu", "int8"))

            # Avoid duplicate retries when the requested configuration already
            # is the smallest/default CPU INT8 configuration.
            fallback_candidates = list(dict.fromkeys(fallback_candidates))

            if not fallback_candidates:
                raise RuntimeError(
                    f"The '{requested_model}' model already uses the Small-or-smaller fallback policy "
                    "and still ran out of memory. Close other memory-heavy applications or use a machine "
                    "with more available RAM/VRAM."
                ) from None

            asr_result = None
            retry_errors: list[str] = []
            for retry_index, (fallback_model, fallback_device, fallback_compute) in enumerate(fallback_candidates):
                check_job_abort(job_id)
                fallback_used = True
                fallback_batch = 1
                fallback_message = (
                    f"{requested_model} ran out of memory. Releasing resources and retrying with "
                    f"{fallback_model.title()} on {fallback_device.upper()} (batch size 1)…"
                )
                set_job(
                    job_id,
                    progress=14 + retry_index * 5,
                    message=fallback_message,
                    requested_model=requested_model,
                    fallback_used=True,
                    device=fallback_device,
                    model=fallback_model,
                )
                try:
                    asr_result = run_asr_once(
                        fallback_model,
                        fallback_device,
                        fallback_compute,
                        fallback_batch,
                        19 + retry_index * 5,
                    )
                    model_name = fallback_model
                    device = fallback_device
                    compute_type = fallback_compute
                    effective_batch_size = fallback_batch
                    break
                except Exception as retry_exc:
                    retry_message = clean_error(retry_exc)
                    try:
                        retry_exc.__traceback__ = None
                    except Exception:
                        pass
                    del retry_exc
                    clear_inference_memory(torch)
                    retry_errors.append(f"{fallback_device.upper()}: {retry_message}")
                    # CPU retry is only useful for another memory-related CUDA
                    # failure. Do not mask unrelated missing-DLL/model errors.
                    if not is_memory_pressure_error_text(retry_message):
                        break

            if asr_result is None:
                detail = "; ".join(retry_errors) or "No fallback model could be attempted."
                raise RuntimeError(
                    f"The requested model '{requested_model}' hit a memory limit. Automatic Small fallback/retry failed: {detail}"
                ) from None

        detected_language = asr_result.get("language") or language or "unknown"
        segments = asr_result.get("segments", [])
        warnings: list[str] = []
        if fallback_used:
            warnings.append(
                f"The requested model '{requested_model}' exceeded available memory. The job recovered using "
                f"{model_name.title()} on {device.upper()} with batch size 1. The app stayed running."
            )

        if task == "translate":
            if do_align:
                warnings.append(
                    "Word-level alignment was skipped in Translate mode. WhisperX translates the speech into English, "
                    "so English words cannot be phonetically aligned to the original-language audio. "
                    "Playback and exports use segment-level timestamps instead."
                )
            set_job(job_id, progress=58, message="Translation ready; keeping segment-level timestamps…")
        elif do_align:
            check_job_abort(job_id)
            set_job(job_id, progress=58, message=f"Aligning words for language: {detected_language}…")
            try:
                align_model, metadata = whisperx.load_align_model(
                    language_code=detected_language,
                    device=device,
                )
                aligned = whisperx.align(
                    segments,
                    align_model,
                    metadata,
                    audio,
                    device,
                    return_char_alignments=False,
                )
                segments = aligned.get("segments", segments)
                check_job_abort(job_id)
                del align_model
                gc.collect()
                if device == "cuda":
                    torch.cuda.empty_cache()
            except Exception as exc:
                warnings.append(f"Word alignment was skipped: {clean_error(exc)}")
                set_job(job_id, message="Alignment unavailable for this language/model; keeping transcription…")

        if do_diarize:
            check_job_abort(job_id)
            set_job(job_id, progress=76, message="Detecting speakers…")
            if not hf_token:
                warnings.append("Speaker diarization was requested but no Hugging Face token was supplied.")
            else:
                try:
                    from whisperx.diarize import DiarizationPipeline

                    diarize_model = DiarizationPipeline(token=hf_token, device=device)
                    diarize_segments = diarize_model(
                        audio,
                        min_speakers=min_speakers,
                        max_speakers=max_speakers,
                    )
                    diarized = whisperx.assign_word_speakers(diarize_segments, {"segments": segments})
                    segments = diarized.get("segments", segments)
                    check_job_abort(job_id)
                    del diarize_model
                    gc.collect()
                    if device == "cuda":
                        torch.cuda.empty_cache()
                except Exception as exc:
                    warnings.append(
                        "Speaker diarization failed. Check the Hugging Face token and model access: "
                        + clean_error(exc, hf_token)
                    )

        payload = {
            "job_id": job_id,
            "source_file": audio_path.name,
            "model": model_name,
            "requested_model": requested_model,
            "fallback_used": fallback_used,
            "fallback_reason": fallback_reason,
            "device": device,
            "compute_type": compute_type,
            "task": task,
            "language": detected_language,
            "source_language": detected_language,
            "output_language": "en" if task == "translate" else detected_language,
            "duration": round(duration, 3),
            "segments": segments,
            "warnings": warnings,
            "completed_at": utc_now(),
        }
        check_job_abort(job_id)
        files = output_files(job_id, payload)
        check_job_abort(job_id)
        # Keep a playback copy with each completed job. The temporary upload is
        # removed in finally, but this copy is served locally for preview/scrubbing.
        job_output_dir = OUTPUT_DIR / job_id
        media_path = job_output_dir / f"source{audio_path.suffix.lower()}"
        shutil.copy2(audio_path, media_path)
        check_job_abort(job_id)
        set_job(
            job_id,
            status="completed",
            progress=100,
            message="Translation complete." if task == "translate" else "Transcription complete.",
            requested_model=requested_model,
            model=model_name,
            fallback_used=fallback_used,
            result={
                "job_id": job_id,
                "source_file": audio_path.name,
                "model": model_name,
                "requested_model": requested_model,
                "fallback_used": fallback_used,
                "fallback_reason": fallback_reason,
                "device": device,
                "compute_type": compute_type,
                "task": task,
                "language": detected_language,
                "source_language": detected_language,
                "output_language": "en" if task == "translate" else detected_language,
                "duration": round(duration, 3),
                "segments": segments,
                "warnings": warnings,
                "files": files,
                "media_url": f"/api/jobs/{job_id}/media",
            },
        )
    except JobAborted:
        shutil.rmtree(OUTPUT_DIR / job_id, ignore_errors=True)
        set_job(job_id, status="cancelled", message="Transcription aborted. Temporary files were removed.")
    except Exception as exc:
        if job_abort_requested(job_id):
            shutil.rmtree(OUTPUT_DIR / job_id, ignore_errors=True)
            set_job(job_id, status="cancelled", message="Transcription aborted. Temporary files were removed.")
        else:
            set_job(job_id, status="failed", progress=100, message="Transcription failed.", error=clean_error(exc, hf_token))
    finally:
        try:
            audio_path.unlink(missing_ok=True)
        except Exception:
            pass
        cleanup_job_tracking(job_id)


def run_model_download(job_id: str, model_name: str) -> None:
    try:
        check_job_abort(job_id)
        cached_path = find_cached_model(model_name)
        if cached_path:
            set_job(
                job_id, status="completed", progress=100,
                message=f"Model {model_name} is already downloaded and ready.",
                result={"model": model_name, "already_cached": True, "cache_path": str(cached_path)},
            )
            return
        if OFFLINE_MODE:
            raise RuntimeError(
                f"Offline mode is active and model '{model_name}' is not present in the local cache. "
                "Reconnect to download it, or choose a model already cached locally."
            )
        set_job(job_id, status="running", progress=12, message=f"Downloading model: {model_name}…")
        from faster_whisper.utils import download_model

        # The downloader itself is synchronous; cancellation is observed
        # immediately after the active download call returns.
        check_job_abort(job_id)
        downloaded_path = download_model(model_name, cache_dir=str(ASR_MODEL_DIR))
        check_job_abort(job_id)
        cached_path = find_cached_model(model_name)
        ready_path = cached_path or (Path(downloaded_path) if downloaded_path else None)
        set_job(
            job_id, status="completed", progress=100,
            message=f"Model {model_name} is ready.",
            result={"model": model_name, "already_cached": False, "cache_path": str(ready_path) if ready_path else None},
        )
    except JobAborted:
        set_job(job_id, status="cancelled", message="Model download aborted. Any completed cache files were retained.")
    except Exception as exc:
        if job_abort_requested(job_id):
            set_job(job_id, status="cancelled", message="Model download aborted. Any completed cache files were retained.")
        else:
            set_job(job_id, status="failed", progress=100, message="Model download failed.", error=clean_error(exc))
    finally:
        cleanup_job_tracking(job_id)


@app.get("/", response_class=HTMLResponse)
async def index() -> str:
    return (STATIC_DIR / "index.html").read_text(encoding="utf-8")


@app.get("/api/health")
async def health() -> dict[str, Any]:
    info: dict[str, Any] = {
        "status": "ok",
        "app": "WhisperX Local API",
        "python": os.sys.version.split()[0],
        "whisperx_installed": False,
        "torch_installed": False,
        "cuda_available": False,
        "cuda_device": None,
        "cuda_error": None,
        "model_cache": str(ASR_MODEL_DIR),
        "offline_mode": OFFLINE_MODE,
        "offline_mode_reason": OFFLINE_MODE_REASON,
    }
    try:
        import torch
        info["torch_installed"] = True
        info["torch_version"] = torch.__version__
        torch_cuda = bool(torch.cuda.is_available())
        if torch_cuda:
            ct2_cuda, ct2_error = ctranslate2_cuda_ready()
            info["cuda_available"] = ct2_cuda
            info["cuda_error"] = ct2_error
            if ct2_cuda:
                info["cuda_device"] = torch.cuda.get_device_name(0)
        else:
            info["cuda_available"] = False
    except Exception as exc:
        info["torch_error"] = clean_error(exc)
    try:
        import whisperx
        info["whisperx_installed"] = True
        info["whisperx_version"] = getattr(whisperx, "__version__", "installed")
    except Exception as exc:
        info["whisperx_error"] = clean_error(exc)
    return info


@app.get("/api/models")
async def models() -> dict[str, Any]:
    cache = {name: model_cache_status(name) for name in SUPPORTED_MODELS}
    return {
        "models": SUPPORTED_MODELS,
        "cache_dir": str(ASR_MODEL_DIR),
        "offline_mode": OFFLINE_MODE,
        "offline_mode_reason": OFFLINE_MODE_REASON,
        "cache": cache,
    }


@app.post("/api/models/download")
async def download_model(model: str = Form(...)) -> dict[str, Any]:
    if model not in SUPPORTED_MODELS:
        raise HTTPException(status_code=400, detail="Unsupported model name.")
    cached_path = find_cached_model(model)
    if cached_path:
        return {
            "job_id": None,
            "status": "completed",
            "already_cached": True,
            "message": f"Model {model} is already downloaded and ready.",
            "model": model,
            "cache_path": str(cached_path),
            "progress": 100,
        }
    if OFFLINE_MODE:
        raise HTTPException(
            status_code=409,
            detail=(
                f"Offline mode is active and model '{model}' is not present in the local cache. "
                "Reconnect and download it first, or select an already-downloaded model."
            ),
        )
    job_id = uuid.uuid4().hex[:12]
    with JOBS_LOCK:
        JOBS[job_id] = {
            "job_id": job_id,
            "kind": "model_download",
            "status": "queued",
            "progress": 0,
            "message": "Waiting for the model downloader…",
            "created_at": utc_now(),
            "updated_at": utc_now(),
        }
        JOB_CANCEL_EVENTS[job_id] = threading.Event()
    with JOBS_LOCK:
        future = EXECUTOR.submit(run_model_download, job_id, model)
        JOB_FUTURES[job_id] = future
    return {"job_id": job_id, "status": "queued"}


async def enqueue_transcription_job(
    audio: UploadFile,
    model: str = "small",
    device: str = "auto",
    compute_type: str = "auto",
    language: str = "auto",
    batch_size: int = 4,
    align: bool = True,
    diarize: bool = False,
    hf_token: str = "",
    min_speakers: int = 0,
    max_speakers: int = 0,
    task: str = "transcribe",
    auto_fallback: bool = True,
) -> tuple[str, Any]:
    """Validate, persist and enqueue a WhisperX transcription/translation job."""
    suffix = Path(audio.filename or "audio.wav").suffix.lower()
    if suffix not in ALLOWED_EXTENSIONS:
        raise HTTPException(status_code=400, detail=f"Unsupported file type: {suffix or 'no extension'}")
    if model == "whisper-1":
        # Local WhisperX model alias for clients that send the OpenAI model name.
        model = "small"
    if model not in SUPPORTED_MODELS:
        raise HTTPException(status_code=400, detail=f"Unsupported model name: {model}")
    if device not in {"auto", "cpu", "cuda"}:
        raise HTTPException(status_code=400, detail="Device must be auto, cpu, or cuda.")
    if compute_type not in {"auto", "int8", "float16", "float32"}:
        raise HTTPException(status_code=400, detail="Unsupported compute type.")
    if task not in {"transcribe", "translate"}:
        raise HTTPException(status_code=400, detail="Task must be transcribe or translate.")
    if language == "auto" or not language:
        language = None
    elif not re.fullmatch(r"[a-zA-Z][a-zA-Z0-9_-]{1,14}", language):
        raise HTTPException(status_code=400, detail="Language must be a language code, for example id or en.")
    if diarize and not hf_token.strip():
        raise HTTPException(status_code=400, detail="Enter a Hugging Face read token to enable diarization.")

    # Translate output is English while the audio remains in its source language.
    # Forced alignment against the original speech would produce incorrect word timings.
    effective_align = bool(align)

    job_id = uuid.uuid4().hex[:12]
    safe_name = re.sub(r"[^a-zA-Z0-9._-]+", "_", Path(audio.filename or "audio").name)
    audio_path = UPLOAD_DIR / f"{job_id}_{safe_name}"
    try:
        with audio_path.open("wb") as destination:
            while chunk := await audio.read(1024 * 1024):
                destination.write(chunk)
    except Exception:
        audio_path.unlink(missing_ok=True)
        raise
    finally:
        await audio.close()

    job_kind = "translation" if task == "translate" else "transcription"
    with JOBS_LOCK:
        JOBS[job_id] = {
            "job_id": job_id,
            "kind": job_kind,
            "task": task,
            "source_file": safe_name,
            "requested_model": model,
            "auto_fallback": bool(auto_fallback),
            "status": "queued",
            "progress": 0,
            "message": "File uploaded. Waiting for the inference worker…",
            "created_at": utc_now(),
            "updated_at": utc_now(),
        }
        JOB_CANCEL_EVENTS[job_id] = threading.Event()
        JOB_UPLOAD_PATHS[job_id] = audio_path
        future = EXECUTOR.submit(
            run_transcription,
            job_id,
            audio_path,
            model,
            device,
            compute_type,
            language,
            batch_size,
            effective_align,
            diarize,
            hf_token.strip() or None,
            min_speakers if min_speakers > 0 else None,
            max_speakers if max_speakers > 0 else None,
            task,
            auto_fallback,
        )
        JOB_FUTURES[job_id] = future
    return job_id, future


@app.post("/api/jobs")
async def create_job(
    audio: UploadFile = File(...),
    model: str = Form("small"),
    device: str = Form("auto"),
    compute_type: str = Form("auto"),
    language: str = Form("auto"),
    batch_size: int = Form(4),
    align: bool = Form(True),
    diarize: bool = Form(False),
    hf_token: str = Form(""),
    min_speakers: int = Form(0),
    max_speakers: int = Form(0),
    task: str = Form("transcribe"),
    auto_fallback: bool = Form(True),
) -> dict[str, str]:
    job_id, _ = await enqueue_transcription_job(
        audio, model, device, compute_type, language, batch_size, align,
        diarize, hf_token, min_speakers, max_speakers, task, auto_fallback,
    )
    return {"job_id": job_id, "status": "queued", "task": task}


@app.post("/v2/audio/transcriptions", status_code=202)
async def v2_create_transcription(
    file: UploadFile | None = File(None),
    audio: UploadFile | None = File(None),
    model: str = Form("small"),
    device: str = Form("auto"),
    compute_type: str = Form("auto"),
    language: str = Form("auto"),
    batch_size: int = Form(4),
    align: bool = Form(True),
    diarize: bool = Form(False),
    hf_token: str = Form(""),
    min_speakers: int = Form(0),
    max_speakers: int = Form(0),
    task: str = Form("transcribe"),
    auto_fallback: bool = Form(True),
) -> dict[str, Any]:
    upload = file or audio
    if upload is None:
        raise HTTPException(status_code=422, detail="Upload a media file using the 'file' field.")
    job_id, _ = await enqueue_transcription_job(
        upload, model, device, compute_type, language, batch_size, align,
        diarize, hf_token, min_speakers, max_speakers, task, auto_fallback,
    )
    return {
        "id": job_id,
        "job_id": job_id,
        "object": "audio.transcription.job",
        "task": task,
        "requested_model": model,
        "auto_fallback": bool(auto_fallback),
        "status": "queued",
        "status_url": f"/v2/audio/transcriptions/{job_id}",
        "abort_url": f"/v2/audio/transcriptions/{job_id}/abort",
    }


async def _openai_transcription_response(
    upload: UploadFile,
    *,
    model: str,
    language: str,
    response_format: str,
    timestamp_granularities: list[str] | None,
    task: str,
    device: str,
    compute_type: str,
    batch_size: int,
    diarize: bool,
    hf_token: str,
    min_speakers: int,
    max_speakers: int,
    auto_fallback: bool = True,
):
    allowed_formats = {"json", "text", "srt", "vtt", "verbose_json"}
    if response_format not in allowed_formats:
        raise HTTPException(status_code=400, detail="response_format must be json, text, srt, vtt, or verbose_json.")
    granularities = timestamp_granularities or []
    if any(value not in {"word", "segment"} for value in granularities):
        raise HTTPException(status_code=400, detail="timestamp_granularities supports word and segment.")
    if granularities and response_format != "verbose_json":
        raise HTTPException(status_code=400, detail="timestamp_granularities requires response_format=verbose_json.")

    want_words = "word" in granularities and task == "transcribe"
    job_id, future = await enqueue_transcription_job(
        upload,
        model=model,
        device=device,
        compute_type=compute_type,
        language=language,
        batch_size=batch_size,
        align=want_words,
        diarize=diarize,
        hf_token=hf_token,
        min_speakers=min_speakers,
        max_speakers=max_speakers,
        task=task,
        auto_fallback=auto_fallback,
    )
    # OpenAI-compatible v1 is synchronous. v2 is available for progress and abort.
    await asyncio.wrap_future(future)
    with JOBS_LOCK:
        job = dict(JOBS.get(job_id, {}))
    if not job:
        raise HTTPException(status_code=500, detail="The transcription job disappeared before completion.")
    if job.get("status") != "completed":
        detail = job.get("error") or job.get("message") or "Transcription failed."
        raise HTTPException(status_code=500, detail=detail)

    result = job.get("result") or {}
    segments = result.get("segments") or []
    text_value = "\n".join(str(segment.get("text", "")).strip() for segment in segments).strip()
    if response_format == "text":
        return PlainTextResponse(text_value)
    if response_format == "srt":
        return PlainTextResponse(format_srt(segments), media_type="application/x-subrip; charset=utf-8")
    if response_format == "vtt":
        return PlainTextResponse(format_vtt(segments), media_type="text/vtt; charset=utf-8")
    if response_format == "json":
        return JSONResponse({"text": text_value})

    api_segments: list[dict[str, Any]] = []
    words: list[dict[str, Any]] = []
    for index, segment in enumerate(segments):
        api_segment = {
            "id": index,
            "start": _seconds(segment.get("start")),
            "end": _seconds(segment.get("end")),
            "text": str(segment.get("text", "")),
        }
        speaker = segment.get("speaker") or segment.get("speaker_id")
        if speaker:
            api_segment["speaker_id"] = str(speaker)
        api_segments.append(api_segment)
        if want_words:
            for word in segment.get("words") or []:
                if not isinstance(word, dict):
                    continue
                word_text = _word_text(word)
                if not word_text or word.get("start") is None or word.get("end") is None:
                    continue
                words.append({
                    "word": word_text,
                    "start": _seconds(word.get("start")),
                    "end": _seconds(word.get("end")),
                })

    body: dict[str, Any] = {
        "task": task,
        "language": result.get("output_language") or ("en" if task == "translate" else result.get("language")),
        "source_language": result.get("source_language") or result.get("language"),
        "duration": result.get("duration", 0),
        "text": text_value,
        "segments": api_segments,
        "model": result.get("model", model),
        "requested_model": result.get("requested_model", model),
        "fallback_used": bool(result.get("fallback_used", False)),
        "device": result.get("device", device),
        "warnings": result.get("warnings", []),
        # Additive local-client fields; standard OpenAI SDKs ignore unknown keys.
        "job_id": job_id,
        "source_file": result.get("source_file"),
        "media_url": result.get("media_url"),
        "files": result.get("files", {}),
    }
    if "segment" in granularities:
        body["timestamp_granularities"] = ["segment"]
    if "word" in granularities:
        body["words"] = words
        if task == "translate":
            body["warnings"].append("Word timestamps are not available for Translate mode; only segment timestamps are returned.")
    return JSONResponse(body)


@app.post("/v1/audio/transcriptions")
async def v1_audio_transcriptions(
    file: UploadFile = File(...),
    model: str = Form("whisper-1"),
    language: str = Form("auto"),
    response_format: str = Form("json"),
    timestamp_granularities: list[str] | None = Form(None, alias="timestamp_granularities[]"),
    task: str = Form("transcribe"),
    device: str = Form("auto"),
    compute_type: str = Form("auto"),
    batch_size: int = Form(4),
    diarize: bool = Form(False),
    hf_token: str = Form(""),
    min_speakers: int = Form(0),
    max_speakers: int = Form(0),
    auto_fallback: bool = Form(True),
):
    return await _openai_transcription_response(
        file, model=model, language=language, response_format=response_format,
        timestamp_granularities=timestamp_granularities, task=task,
        device=device, compute_type=compute_type, batch_size=batch_size,
        diarize=diarize, hf_token=hf_token, min_speakers=min_speakers,
        max_speakers=max_speakers, auto_fallback=auto_fallback,
    )


@app.post("/v1/audio/translations")
async def v1_audio_translations(
    file: UploadFile = File(...),
    model: str = Form("whisper-1"),
    response_format: str = Form("json"),
    language: str = Form("auto"),
    device: str = Form("auto"),
    compute_type: str = Form("auto"),
    batch_size: int = Form(4),
    diarize: bool = Form(False),
    hf_token: str = Form(""),
    min_speakers: int = Form(0),
    max_speakers: int = Form(0),
    auto_fallback: bool = Form(True),
):
    return await _openai_transcription_response(
        file, model=model, language=language, response_format=response_format,
        timestamp_granularities=None, task="translate", device=device,
        compute_type=compute_type, batch_size=batch_size, diarize=diarize,
        hf_token=hf_token, min_speakers=min_speakers, max_speakers=max_speakers,
        auto_fallback=auto_fallback,
    )


@app.get("/v2/audio/transcriptions/{job_id}")
async def v2_get_transcription(job_id: str) -> dict[str, Any]:
    return await get_job(job_id)


@app.post("/v2/audio/transcriptions/{job_id}/abort")
async def v2_abort_transcription(job_id: str) -> dict[str, Any]:
    return await abort_job(job_id)


@app.get("/v2/audio/transcriptions/{job_id}/content")
async def v2_transcription_content(job_id: str) -> dict[str, Any]:
    with JOBS_LOCK:
        job = JOBS.get(job_id)
        if job is None:
            raise HTTPException(status_code=404, detail="Job not found.")
        if job.get("status") != "completed":
            raise HTTPException(status_code=409, detail="Transcription is not complete yet.")
        return dict(job.get("result") or {})


@app.get("/v2/audio/transcriptions/{job_id}/exports/{file_type}")
async def v2_transcription_export(job_id: str, file_type: str) -> FileResponse:
    return await get_job_file(job_id, file_type)


@app.get("/v2/audio/transcriptions/{job_id}/media")
async def v2_transcription_media(job_id: str, request: Request):
    return await get_job_media(job_id, request)


@app.post("/api/jobs/{job_id}/abort")
async def abort_job(job_id: str) -> dict[str, Any]:
    """Request cancellation of a queued or running transcription/model job.

    A queued future can be cancelled immediately. A running native WhisperX,
    Pyannote, or Hugging Face operation cannot be safely force-killed in-process;
    it stops at the next safe checkpoint and then releases its resources.
    """
    upload_path: Path | None = None
    with JOBS_LOCK:
        job = JOBS.get(job_id)
        if job is None:
            raise HTTPException(status_code=404, detail="Job not found.")
        if job.get("status") in {"completed", "failed", "cancelled"}:
            return dict(job)

        cancel_event = JOB_CANCEL_EVENTS.get(job_id)
        if cancel_event is not None:
            cancel_event.set()
        future = JOB_FUTURES.get(job_id)
        if future is not None and future.cancel():
            job.update(
                status="cancelled",
                message="Job aborted before processing started.",
                updated_at=utc_now(),
            )
            upload_path = JOB_UPLOAD_PATHS.get(job_id)
            JOB_CANCEL_EVENTS.pop(job_id, None)
            JOB_FUTURES.pop(job_id, None)
            JOB_UPLOAD_PATHS.pop(job_id, None)
        else:
            job.update(
                status="cancelling",
                message="Abort requested. Waiting for the current operation to reach a safe stop point…",
                updated_at=utc_now(),
            )
        response = dict(job)

    if upload_path is not None:
        try:
            upload_path.unlink(missing_ok=True)
        except OSError:
            pass
    return response


@app.get("/api/jobs")
async def list_jobs() -> dict[str, Any]:
    with JOBS_LOCK:
        rows = sorted(JOBS.values(), key=lambda item: item.get("created_at", ""), reverse=True)
        public_rows = [
            {k: v for k, v in row.items() if k not in {"result", "error"}}
            for row in rows[:30]
        ]
    return {"jobs": public_rows}


@app.get("/api/jobs/{job_id}")
async def get_job(job_id: str) -> dict[str, Any]:
    with JOBS_LOCK:
        row = JOBS.get(job_id)
        if not row:
            raise HTTPException(status_code=404, detail="Job not found.")
        return dict(row)


@app.get("/api/jobs/{job_id}/files/{file_type}")
async def get_job_file(job_id: str, file_type: str) -> FileResponse:
    mapping = {
        "txt": ("transcript.txt", "text/plain; charset=utf-8"),
        "srt": ("transcript.srt", "application/x-subrip; charset=utf-8"),
        "vtt": ("transcript.vtt", "text/vtt; charset=utf-8"),
        "json": ("transcript.json", "application/json; charset=utf-8"),
        "lrc": ("lyrics.lrc", "text/plain; charset=utf-8"),
        "elrc": ("lyrics.elrc", "text/plain; charset=utf-8"),
        "ttml": ("lyrics.ttml", "application/ttml+xml; charset=utf-8"),
    }
    if file_type not in mapping:
        raise HTTPException(status_code=404, detail="Unsupported export format.")
    filename, media_type = mapping[file_type]
    path = OUTPUT_DIR / job_id / filename
    if not path.exists():
        raise HTTPException(status_code=404, detail="Export file is not ready.")
    return FileResponse(path, filename=filename, media_type=media_type)



def _file_chunks(path: Path, start: int, end: int, chunk_size: int = 1024 * 1024):
    """Yield a byte range without loading a potentially large recording into RAM."""
    with path.open("rb") as handle:
        handle.seek(start)
        remaining = end - start + 1
        while remaining > 0:
            chunk = handle.read(min(chunk_size, remaining))
            if not chunk:
                break
            remaining -= len(chunk)
            yield chunk


@app.get("/api/jobs/{job_id}/media")
async def get_job_media(job_id: str, request: Request):
    """Serve the retained source recording with HTTP Range support for media seeking."""
    if not re.fullmatch(r"[a-f0-9]{12}", job_id):
        raise HTTPException(status_code=404, detail="Job not found.")
    folder = OUTPUT_DIR / job_id
    candidates = list(folder.glob("source.*")) if folder.is_dir() else []
    if not candidates:
        raise HTTPException(status_code=404, detail="Playback media is not available for this job.")
    path = candidates[0]
    size = path.stat().st_size
    media_type = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
    base_headers = {
        "Accept-Ranges": "bytes",
        "Cache-Control": "no-store",
        "Content-Disposition": f'inline; filename="{path.name}"',
    }
    range_header = request.headers.get("range")
    if not range_header:
        return StreamingResponse(
            _file_chunks(path, 0, max(0, size - 1)),
            media_type=media_type,
            headers={**base_headers, "Content-Length": str(size)},
        )

    match = re.fullmatch(r"bytes=(\d*)-(\d*)", range_header.strip())
    if not match or size <= 0:
        return StreamingResponse(iter(()), status_code=416, headers={"Content-Range": f"bytes */{size}"})
    first, last = match.groups()
    if first:
        start = int(first)
        end = int(last) if last else size - 1
    else:
        suffix_length = int(last or 0)
        if suffix_length <= 0:
            return StreamingResponse(iter(()), status_code=416, headers={"Content-Range": f"bytes */{size}"})
        start = max(0, size - suffix_length)
        end = size - 1
    if start >= size or start < 0 or end < start:
        return StreamingResponse(iter(()), status_code=416, headers={"Content-Range": f"bytes */{size}"})
    end = min(end, size - 1)
    headers = {
        **base_headers,
        "Content-Range": f"bytes {start}-{end}/{size}",
        "Content-Length": str(end - start + 1),
    }
    return StreamingResponse(
        _file_chunks(path, start, end),
        status_code=206,
        media_type=media_type,
        headers=headers,
    )

@app.get("/api/openapi-info")
async def api_info() -> dict[str, str]:
    return {
        "base_url": "http://127.0.0.1:8765",
        "openai_compatible_transcriptions": "http://127.0.0.1:8765/v1/audio/transcriptions",
        "openai_compatible_translations": "http://127.0.0.1:8765/v1/audio/translations",
        "whisperx_v2_jobs": "http://127.0.0.1:8765/v2/audio/transcriptions",
        "legacy_jobs": "http://127.0.0.1:8765/api/jobs",
        "docs": "http://127.0.0.1:8765/docs",
        "health": "http://127.0.0.1:8765/api/health",
        "note": "v1 is synchronous/OpenAI-compatible; v2 is asynchronous with progress and abort. Legacy /api/jobs remains available. This API is bound to loopback only.",
    }
