from __future__ import annotations

import argparse
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MODEL_DIR = ROOT / "models" / "faster-whisper"
HF_HOME = ROOT / "models" / "huggingface"
MODEL_DIR.mkdir(parents=True, exist_ok=True)
HF_HOME.mkdir(parents=True, exist_ok=True)
os.environ.setdefault("HF_HOME", str(HF_HOME))
os.environ.setdefault("HUGGINGFACE_HUB_CACHE", str(HF_HOME / "hub"))
os.environ.setdefault("TORCH_HOME", str(ROOT / "models" / "torch"))


def main() -> int:
    parser = argparse.ArgumentParser(description="Pre-download a faster-whisper model into this project folder.")
    parser.add_argument("--model", default="small", help="tiny, base, small, medium, large-v2, large-v3, turbo")
    args = parser.parse_args()
    print(f"Model: {args.model}")
    print(f"Cache : {MODEL_DIR}")
    print("Downloading model weights. This can take a while for medium/large models...")
    try:
        from faster_whisper.utils import download_model
        download_model(args.model, cache_dir=str(MODEL_DIR))
        print("\nDownload complete. The model is cached locally.")
        return 0
    except Exception as exc:
        print(f"\nERROR: {type(exc).__name__}: {exc}")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
