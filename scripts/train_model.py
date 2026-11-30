#!/usr/bin/env python3
"""Build pose references and evaluate with clip-level leave-one-out."""
import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from technique.engine import train_model

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--videos", type=Path, default=ROOT / "data" / "videos")
    parser.add_argument("--models", type=Path, default=ROOT / "models")
    args = parser.parse_args()
    report = train_model(args.videos, args.models, progress=lambda percent, message: print(f"{percent:3d}% {message}", flush=True))
    print(json.dumps({"training_clips": report["training_clips"], "validation": report["validation"]}, indent=2))
