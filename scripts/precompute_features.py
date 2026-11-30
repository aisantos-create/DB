#!/usr/bin/env python3
"""Resume versioned feature extraction as finalized video proxies become ready."""
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from technique.engine import MODEL_VERSION, _hash, _verified_derivative, clip_info, extract_video

if __name__ == "__main__":
    import cv2

    cache = ROOT / "models" / "features"
    cache.mkdir(parents=True, exist_ok=True)
    manifest = json.loads((ROOT / "data" / "manifest.json").read_text())["clips"]
    durations = {clip["id"]: clip["duration"] for clip in manifest}
    pending = []
    for source in sorted((ROOT / "data" / "videos").glob("*.mov")):
        info = clip_info(source)
        target = cache / f"{_hash(source)}.json"
        if target.exists() and json.loads(target.read_text()).get("feature_version") == MODEL_VERSION:
            print(f"Cached {info['id']}", flush=True)
            continue
        pending.append((source, info, target))
    deadline = time.monotonic() + 900
    while pending:
        completed = False
        for source, info, target in pending[:]:
            proxy = _verified_derivative(ROOT / "data" / "proxies", info["id"], target.stem)
            if proxy is None:
                continue
            video = cv2.VideoCapture(str(proxy))
            fps = video.get(cv2.CAP_PROP_FPS)
            duration = video.get(cv2.CAP_PROP_FRAME_COUNT) / fps if fps else 0
            valid = video.isOpened() and abs(duration - durations[info["id"]]) < .6
            video.release()
            if not valid:
                continue
            start = time.monotonic()
            print(f"Extracting {info['id']}", flush=True)
            result = extract_video(proxy)
            result["extraction_source"] = "640x360_5fps_proxy"
            result["source_id"] = info["id"]
            temp = target.with_suffix(".tmp")
            temp.write_text(json.dumps(result, allow_nan=False))
            temp.replace(target)
            print(f"Ready {info['id']}: coverage={result['metrics']['coverage']:.2f}; seconds={time.monotonic()-start:.1f}", flush=True)
            pending.remove((source, info, target))
            completed = True
        if not pending:
            break
        if time.monotonic() > deadline:
            raise RuntimeError(f"Timed out waiting for finalized proxies: {[info['id'] for _,info,_ in pending]}")
        if not completed:
            print(f"Waiting for {len(pending)} finalized proxies", flush=True)
            time.sleep(2)
    print("All feature caches ready", flush=True)
