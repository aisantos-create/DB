"""Pose descriptors and a deliberately small, inspectable reference classifier.

No pixels, backgrounds, filenames, or frame-level train/test overlap are used as
classification features. This remains a same-dataset prototype, not a validated
biomechanical assessment or a test of performance on new paddlers.
"""
from __future__ import annotations

import hashlib
import json
import math
import os
import re
from pathlib import Path
from typing import Callable

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
MODEL_VERSION = 1
LABELS = {"good": "Good technique", "rotation": "Limited rotation", "arm": "Bending top arm"}
CATEGORIES = list(LABELS)
LIMITATIONS = [
    "Experimental comparison with a small labeled reference set, not a validated coaching diagnosis.",
    "Performance on new paddlers, cameras, boats, or recording sessions has not been measured.",
    "Shoulder turn is a monocular pose estimate; it is not a measured anatomical torso-rotation angle.",
    "The higher wrist is used as a top-hand proxy. Occlusion and recovery can make that proxy inaccurate.",
    "The model suggests at most one category per clip, even though limited rotation and arm bending can occur together.",
]
SERIES = ["top_elbow", "bottom_elbow", "elbow_low", "elbow_high", "rotation", "torso_lean", "wrist_span", "wrist_height", "elbow_asymmetry"]
FEATURE_NAMES = [f"{name}_{stat}" for name in SERIES for stat in ("p10", "median", "p90")]
Progress = Callable[[int, str], None]


def _emit(progress: Progress | None, percent: int, message: str):
    if progress:
        progress(int(percent), message)


def _hash(path: Path) -> str:
    value = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            value.update(chunk)
    return value.hexdigest()


def _matches_sample(digest: str, sample: dict) -> bool:
    return digest == sample["sha256"] or digest in sample.get("sha256_aliases", [])


def _verified_derivative(folder: Path, clip_id: str, source_hash: str) -> Path | None:
    manifest = folder / "source-hashes.json"
    path = folder / f"{clip_id}.mp4"
    if not (folder / ".complete").exists() or not manifest.exists() or not path.is_file():
        return None
    entry = json.loads(manifest.read_text()).get(clip_id, {})
    if entry.get("source_sha256") != source_hash:
        return None
    return path if _hash(path) == entry.get("derivative_sha256") else None


def clip_info(path: str | Path) -> dict:
    path = Path(path)
    low = path.stem.lower()
    category = "good" if low.startswith("good technique") else "rotation" if low.startswith("limited rotation") else "arm" if low.startswith("bending top arm") else None
    if category is None:
        raise ValueError(f"Unknown training label in filename: {path.name}")
    match = re.search(r"(\d+)$", low)
    if not match:
        raise ValueError(f"Missing clip number: {path.name}")
    return {"id": f"{category}-{int(match.group(1))}", "name": path.stem, "filename": path.name, "category": category, "label": LABELS[category]}


def _angle(a, b, c) -> float:
    ba, bc = np.asarray(a) - np.asarray(b), np.asarray(c) - np.asarray(b)
    norm = np.linalg.norm(ba) * np.linalg.norm(bc)
    if norm < 1e-8:
        return float("nan")
    return float(np.degrees(np.arccos(np.clip(np.dot(ba, bc) / norm, -1, 1))))


def _stats(values) -> list[float]:
    return [float(x) for x in np.percentile(values, [10, 50, 90])]


def extract_video(path: str | Path, progress: Progress | None = None, model_dir: str | Path | None = None) -> dict:
    """Sample up to 100 frames, retaining only sufficiently visible upper bodies."""
    _emit(progress, 3, "Loading local pose model")
    cache_dir = ROOT / ".cache" / "matplotlib"
    cache_dir.mkdir(parents=True, exist_ok=True)
    os.environ.setdefault("MPLCONFIGDIR", str(cache_dir))
    import cv2
    import mediapipe as mp
    from mediapipe.tasks import python
    from mediapipe.tasks.python import vision

    path = Path(path)
    model_dir = Path(model_dir or ROOT / "models")
    model_path = model_dir / "pose_landmarker_lite.task"
    if not model_path.exists():
        raise ValueError("Pose model is missing. Run the setup script first.")
    capture = cv2.VideoCapture(str(path))
    if not capture.isOpened():
        raise ValueError("This file could not be decoded as video. Try an MP4 or MOV file.")
    fps = float(capture.get(cv2.CAP_PROP_FPS))
    frame_count = int(capture.get(cv2.CAP_PROP_FRAME_COUNT))
    if not math.isfinite(fps) or fps <= 0 or frame_count < 1:
        capture.release()
        raise ValueError("The video has no readable frames or duration.")
    duration = frame_count / fps
    if duration > 120:
        capture.release()
        raise ValueError("Please trim the video to 2 minutes or less before analysis.")
    target_count = min(100, frame_count, max(1, int(duration * 5)))
    indices = np.unique(np.linspace(0, max(0, frame_count - 2), target_count).astype(int))
    options = vision.PoseLandmarkerOptions(
        base_options=python.BaseOptions(model_asset_path=str(model_path), delegate=python.BaseOptions.Delegate.CPU),
        running_mode=vision.RunningMode.VIDEO,
        num_poses=1,
        min_pose_detection_confidence=0.45,
        min_pose_presence_confidence=0.45,
        min_tracking_confidence=0.45,
    )
    timeline, sampled, detected = [], 0, 0
    series = {key: [] for key in SERIES}
    last_index = -1
    try:
        with vision.PoseLandmarker.create_from_options(options) as landmarker:
            for requested in indices:
                # Seeking once per sample prevents materializing full-resolution frames.
                capture.set(cv2.CAP_PROP_POS_FRAMES, int(requested))
                ok, frame = capture.read()
                if not ok:
                    continue
                height, width = frame.shape[:2]
                scale = min(1.0, 640 / max(height, width))
                if scale < 1:
                    frame = cv2.resize(frame, (round(width * scale), round(height * scale)))
                height, width = frame.shape[:2]
                timestamp = max(last_index + 1, round(int(requested) * 1000 / fps))
                last_index = timestamp
                rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
                result = landmarker.detect_for_video(mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb), timestamp)
                sampled += 1
                t = round(int(requested) / fps, 3)
                point = {"time": t, "left_elbow": None, "right_elbow": None, "rotation": None}
                if result.pose_landmarks and result.pose_world_landmarks:
                    pose, world = result.pose_landmarks[0], result.pose_world_landmarks[0]
                    visible = lambda j: min(float(pose[j].visibility), float(pose[j].presence))
                    upper_ok = min(visible(j) for j in [11, 12, 13, 14, 15, 16]) >= .40
                    hips_ok = min(visible(j) for j in [23, 24]) >= .20
                    if upper_ok and hips_ok:
                        xy = lambda j: np.array([pose[j].x * width, pose[j].y * height])
                        left = _angle(xy(11), xy(13), xy(15))
                        right = _angle(xy(12), xy(14), xy(16))
                        shoulders = (xy(11) + xy(12)) / 2
                        hips = (xy(23) + xy(24)) / 2
                        torso = float(np.linalg.norm(shoulders - hips))
                        delta = np.array([world[12].x - world[11].x, world[12].z - world[11].z])
                        turn = float(np.degrees(np.arctan2(abs(delta[1]), abs(delta[0]) + 1e-8)))
                        if torso > max(width, height) * .025 and np.isfinite([left, right, turn]).all():
                            detected += 1
                            top_left = pose[15].y < pose[16].y
                            values = {
                                "top_elbow": left if top_left else right,
                                "bottom_elbow": right if top_left else left,
                                "elbow_low": min(left, right), "elbow_high": max(left, right),
                                "rotation": turn,
                                "torso_lean": float(np.degrees(np.arctan2(abs(shoulders[0] - hips[0]), abs(shoulders[1] - hips[1]) + 1e-8))),
                                "wrist_span": float(np.linalg.norm(xy(15) - xy(16)) / torso),
                                "wrist_height": float((shoulders[1] - min(xy(15)[1], xy(16)[1])) / torso),
                                "elbow_asymmetry": abs(left - right),
                            }
                            for key, value in values.items():
                                series[key].append(value)
                            point.update(left_elbow=round(left, 2), right_elbow=round(right, 2), rotation=round(turn, 2))
                            point["pose"] = [[round(p.x, 5), round(p.y, 5), round(p.visibility, 3)] for p in pose]
                timeline.append(point)
                _emit(progress, 5 + round(sampled / len(indices) * 80), f"Tracking posture · {sampled}/{len(indices)} frames")
    finally:
        capture.release()
    features = [v for key in SERIES for v in _stats(series[key])] if detected >= 8 else None
    valid_left = [p["left_elbow"] for p in timeline if p["left_elbow"] is not None]
    valid_right = [p["right_elbow"] for p in timeline if p["right_elbow"] is not None]
    turns = series["rotation"]
    metrics = {
        "coverage": detected / sampled if sampled else 0,
        "frames_analyzed": sampled, "frames_detected": detected, "duration": round(duration, 3),
        "elbow_left_median": float(np.median(valid_left)) if valid_left else None,
        "elbow_right_median": float(np.median(valid_right)) if valid_right else None,
        "rotation_range": float(np.percentile(turns, 90) - np.percentile(turns, 10)) if turns else None,
    }
    return {"feature_version": MODEL_VERSION, "features": features, "metrics": metrics, "timeline": timeline}


def _fit(samples: list[dict]) -> dict:
    matrix = np.array([item["features"] for item in samples], dtype=float)
    mean = matrix.mean(axis=0)
    scale = matrix.std(axis=0)
    scale[scale < 1e-6] = 1.0
    normalized = (matrix - mean) / scale
    pairwise = np.linalg.norm(normalized[:, None] - normalized[None, :], axis=2) / math.sqrt(matrix.shape[1])
    np.fill_diagonal(pairwise, np.inf)
    nearest = pairwise.min(axis=1)
    threshold = max(1.0, float(np.percentile(nearest, 95)) * 1.5) if len(samples) > 1 else 2.0
    return {"mean": mean.tolist(), "scale": scale.tolist(), "ood_threshold": threshold, "samples": samples}


def _predict(features: list[float], fitted: dict) -> dict:
    vector = np.array(features, dtype=float)
    matrix = np.array([item["features"] for item in fitted["samples"]], dtype=float)
    distances = np.linalg.norm((matrix - vector) / np.array(fitted["scale"]), axis=1) / math.sqrt(len(vector))
    order = np.argsort(distances)
    neighbors = order[:min(5, len(order))]
    scores = {key: 0.0 for key in CATEGORIES}
    for index in neighbors:
        scores[fitted["samples"][index]["category"]] += 1 / max(float(distances[index]), .05)
    total = sum(scores.values())
    scores = {key: value / total for key, value in scores.items()}
    ranked = sorted(scores, key=scores.get, reverse=True)
    nearest = float(distances[order[0]])
    refs = []
    for index in order[:3]:
        sample = fitted["samples"][index]
        refs.append({key: sample[key] for key in ["id", "name", "label", "category"]} | {"distance": round(float(distances[index]), 4)})
    return {"category": ranked[0], "scores": scores, "margin": scores[ranked[0]] - scores[ranked[1]], "nearest_distance": nearest, "references": refs, "out_of_distribution": nearest > fitted["ood_threshold"]}


def _decision(prediction: dict, metrics: dict) -> tuple[str, str]:
    if metrics["frames_detected"] < 15 or metrics["coverage"] < .50:
        return "review", "Too little reliable upper-body tracking. Use a clearer view of both arms and the torso."
    if metrics["duration"] < 2:
        return "review", "The clip is too short to assess a repeated stroke. Record at least two complete strokes."
    if prediction["out_of_distribution"]:
        return "review", "This movement is unlike the reference clips. A coach should review it before accepting a category."
    if max(prediction["scores"].values()) < .55 or prediction["margin"] < .15:
        return "review", "The reference matches disagree. Compare the examples and review the clip."
    return "suggestion", "Closest pose-pattern match among the labeled examples. Confirm with the reference clips."


def train_model(video_dir: str | Path, model_dir: str | Path, progress: Progress | None = None) -> dict:
    video_dir, model_dir = Path(video_dir), Path(model_dir)
    model_dir.mkdir(parents=True, exist_ok=True)
    cache_dir = model_dir / "features"
    cache_dir.mkdir(exist_ok=True)
    videos = sorted([p for p in video_dir.iterdir() if p.suffix.lower() in {".mov", ".mp4", ".m4v"}])
    if not videos:
        raise ValueError("No training videos found.")
    samples, rejected = [], []
    for index, path in enumerate(videos):
        info = clip_info(path)
        digest = _hash(path)
        cache_path = cache_dir / f"{digest}.json"
        extracted = json.loads(cache_path.read_text()) if cache_path.exists() else None
        if not extracted or extracted.get("feature_version") != MODEL_VERSION:
            _emit(progress, round(index / len(videos) * 90), f"Extracting {info['name']}")
            proxy_dir = video_dir.parent / "proxies"
            proxy_path = _verified_derivative(proxy_dir, info["id"], digest)
            analysis_path = proxy_path or path
            extracted = extract_video(analysis_path, model_dir=model_dir)
            cache_path.write_text(json.dumps(extracted, allow_nan=False))
        if extracted["features"] is None or extracted["metrics"]["coverage"] < .35:
            rejected.append(info | {"metrics": extracted["metrics"], "reason": "Insufficient reliable upper-body tracking."})
            continue
        aliases = []
        # Known derivatives of a reference must not vote for their own source.
        for derivative_kind in ("proxies", "previews"):
            derivative_dir = video_dir.parent / derivative_kind
            derivative = _verified_derivative(derivative_dir, info["id"], digest)
            if derivative:
                aliases.append(_hash(derivative))
        samples.append(info | {"sha256": digest, "sha256_aliases": aliases, "features": extracted["features"], "metrics": extracted["metrics"]})
        _emit(progress, round((index + 1) / len(videos) * 90), f"Prepared {info['name']}")
    counts = {key: sum(s["category"] == key for s in samples) for key in CATEGORIES}
    if min(counts.values()) < 3:
        raise ValueError(f"Not enough reliably tracked clips per category to train: {counts}")
    if len({s["sha256"] for s in samples}) != len(samples):
        raise ValueError("Duplicate video content found in training clips. Remove duplicates before validation.")
    confusion = [[0] * len(CATEGORIES) for _ in CATEGORIES]
    rows = []
    for index, sample in enumerate(samples):
        fitted = _fit(samples[:index] + samples[index + 1:])
        prediction = _predict(sample["features"], fitted)
        actual, guessed = CATEGORIES.index(sample["category"]), CATEGORIES.index(prediction["category"])
        confusion[actual][guessed] += 1
        status, reason = _decision(prediction, sample["metrics"])
        rows.append({"id": sample["id"], "actual": sample["category"], "predicted": prediction["category"], "correct": actual == guessed, "status": status, "reason": reason, "scores": prediction["scores"]})
    accepted = [row for row in rows if row["status"] == "suggestion"]
    accuracy = sum(row["correct"] for row in rows) / len(rows)
    recalls = [confusion[i][i] / sum(confusion[i]) for i in range(len(CATEGORIES))]
    validation = {
        "method": "Leave-one-clip-out; scaling and neighbor reference set refit within every fold. No frames from the held-out clip are used for its prediction.",
        "accuracy": accuracy, "balanced_accuracy": float(np.mean(recalls)),
        "confusion_matrix": confusion, "labels": [LABELS[key] for key in CATEGORIES],
        "categories": CATEGORIES, "evaluated_clips": len(rows),
        "suggestion_coverage": len(accepted) / len(rows),
        "suggestion_accuracy": sum(row["correct"] for row in accepted) / len(accepted) if accepted else None,
        "scope": "Exploratory performance on these clips only. Paddler/session independence is unknown.",
        "predictions": rows,
    }
    report = {"status": "ready", "model_version": MODEL_VERSION, "training_clips": len(samples), "total_clips": len(videos), "counts": counts, "validation": validation, "limitations": LIMITATIONS, "rejected_clips": rejected, "clips": [{k: v for k, v in s.items() if k not in {"features", "sha256", "sha256_aliases"}} for s in samples]}
    fitted = _fit(samples)
    artifact = {"model_version": MODEL_VERSION, "algorithm": "standardized_knn", "neighbors": 5, "feature_names": FEATURE_NAMES, "labels": LABELS, **fitted}
    (model_dir / "classifier.json").write_text(json.dumps(artifact, indent=2, allow_nan=False))
    (model_dir / "training_report.json").write_text(json.dumps(report, indent=2, allow_nan=False))
    _emit(progress, 100, "Reference model and clip-level validation ready")
    return report


def analyze(path: str | Path, model_dir: str | Path | None = None, progress: Progress | None = None) -> dict:
    path, model_dir = Path(path), Path(model_dir or ROOT / "models")
    artifact_path = model_dir / "classifier.json"
    if not artifact_path.exists():
        raise ValueError("The reference model is not ready. Run training first.")
    artifact = json.loads(artifact_path.read_text())
    if artifact.get("model_version") != MODEL_VERSION:
        raise ValueError("The reference model version is incompatible. Retrain it.")
    _emit(progress, 2, "Reading video")
    digest = _hash(path)
    matched_sample = next((sample for sample in artifact["samples"] if _matches_sample(digest, sample)), None)
    known = matched_sample is not None
    cache_digest = matched_sample["sha256"] if known else digest
    cache_path = model_dir / "features" / f"{cache_digest}.json"
    extracted = json.loads(cache_path.read_text()) if known and cache_path.exists() else None
    if not extracted or extracted.get("feature_version") != MODEL_VERSION:
        extracted = extract_video(path, progress, model_dir)
    metrics, timeline = extracted["metrics"], extracted["timeline"]
    insufficient = (extracted["features"] is None or metrics["frames_detected"] < 15 or metrics["coverage"] < .50 or metrics["duration"] < 2)
    if insufficient:
        reason = "Not enough clear upper-body poses were found. Keep both shoulders, elbows, wrists and hips in frame."
        if metrics.get("duration", 0) < 2:
            reason = "The clip is too short to assess a repeated stroke. Record at least two complete strokes."
        return {"prediction": {"label": "Unable to assess", "category": None, "status": "review", "reason": reason, "scores": []}, "metrics": metrics, "timeline": timeline, "references": [], "known_reference": known, "limitations": LIMITATIONS}
    _emit(progress, 90, "Comparing pose patterns")
    # Prevent a bundled clip from voting for itself, including renamed byte-identical uploads.
    samples = [sample for sample in artifact["samples"] if not _matches_sample(digest, sample)]
    fitted = _fit(samples) if known else artifact
    prediction = _predict(extracted["features"], fitted)
    status, reason = _decision(prediction, metrics)
    category = prediction["category"]
    if known:
        reason += " This reference clip was excluded from its own comparison."
    return {
        "prediction": {"label": LABELS[category], "category": category, "status": status, "reason": reason, "scores": [{"label": LABELS[key], "category": key, "score": prediction["scores"][key]} for key in CATEGORIES]},
        "metrics": metrics, "timeline": timeline, "references": prediction["references"],
        "known_reference": known, "limitations": LIMITATIONS,
        "analysis_details": {"algorithm": "Standardized 5-nearest-neighbor pose comparison", "scores_are_probabilities": False, "nearest_distance": prediction["nearest_distance"], "ood_threshold": fitted["ood_threshold"], "excluded_exact_reference": known},
    }
