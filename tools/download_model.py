from __future__ import annotations

import argparse
import os
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MODEL_DIR = ROOT / "models" / "faster-whisper"
HF_HOME = ROOT / "models" / "huggingface"
MODEL_DIR.mkdir(parents=True, exist_ok=True)
HF_HOME.mkdir(parents=True, exist_ok=True)
os.environ.setdefault("HF_HOME", str(HF_HOME))
os.environ.setdefault("HUGGINGFACE_HUB_CACHE", str(HF_HOME / "hub"))
os.environ.setdefault("TORCH_HOME", str(ROOT / "models" / "torch"))
os.environ.setdefault("HF_HUB_CACHE", str(HF_HOME / "hub"))
os.environ.setdefault("HF_HUB_ETAG_TIMEOUT", "2")
os.environ.setdefault("HF_HUB_DOWNLOAD_TIMEOUT", "10")


def model_snapshot(model: str) -> Path | None:
    repo = f"models--Systran--faster-whisper-{model}"
    roots = [MODEL_DIR, Path(os.environ.get("HF_HUB_CACHE", HF_HOME / "hub")), HF_HOME / "hub"]
    for root in roots:
        snapshots = root / repo / "snapshots"
        if snapshots.is_dir():
            for candidate in sorted(snapshots.iterdir(), key=lambda p: p.stat().st_mtime if p.exists() else 0, reverse=True):
                if (candidate / "model.bin").is_file() and (candidate / "config.json").is_file() and any((candidate / n).is_file() for n in ("tokenizer.json", "vocabulary.txt", "vocabulary.json")):
                    return candidate
        for candidate in (root / model, root / f"faster-whisper-{model}"):
            if (candidate / "model.bin").is_file() and (candidate / "config.json").is_file() and any((candidate / n).is_file() for n in ("tokenizer.json", "vocabulary.txt", "vocabulary.json")):
                return candidate
    return None


def main() -> int:
    parser = argparse.ArgumentParser(description="Pre-download a faster-whisper model into this project folder.")
    parser.add_argument("--model", default="small", help="tiny, base, small, medium, large-v2, large-v3, turbo")
    args = parser.parse_args()
    print(f"Model: {args.model}")
    print(f"Cache : {MODEL_DIR}")
    cached = model_snapshot(args.model)
    if cached:
        print(f"\nModel already downloaded and ready: {cached}")
        return 0
    offline_setting = os.environ.get("WHISPERX_OFFLINE_MODE", "auto").strip().lower()
    offline = offline_setting in {"1", "true", "yes", "on", "offline"} or os.environ.get("HF_HUB_OFFLINE") == "1"
    if offline_setting not in {"0", "false", "no", "off", "online"} and not offline:
        try:
            request = urllib.request.Request("https://huggingface.co", headers={"User-Agent": "WhisperX-Studio/1.0"})
            with urllib.request.urlopen(request, timeout=1.5) as response:
                offline = int(getattr(response, "status", 200)) >= 500
        except Exception:
            offline = True
    if offline:
        os.environ["HF_HUB_OFFLINE"] = "1"
        os.environ["TRANSFORMERS_OFFLINE"] = "1"
        os.environ["HF_DATASETS_OFFLINE"] = "1"
        print("\nOffline mode: model is not cached. Connect to the internet and download it first.")
        return 2
    print("Downloading model weights. This can take a while for medium/large models...")
    try:
        from faster_whisper.utils import download_model
        download_model(args.model, cache_dir=str(MODEL_DIR))
        cached = model_snapshot(args.model)
        if not cached:
            raise RuntimeError("Download finished but the expected model files were not found in the local cache.")
        print(f"\nDownload complete. Model is cached at: {cached}")
        return 0
    except Exception as exc:
        print(f"\nERROR: {type(exc).__name__}: {exc}")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
