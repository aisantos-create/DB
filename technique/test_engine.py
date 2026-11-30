"""Regression checks for geometry, rejection, and reference-leakage prevention."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from technique import engine


class EngineTests(unittest.TestCase):
    def test_stale_proxy_is_not_reused_for_replaced_source(self):
        with tempfile.TemporaryDirectory() as folder:
            base = Path(folder)
            proxy = base / "good-1.mp4"
            proxy.write_bytes(b"original proxy")
            (base / ".complete").touch()
            (base / "source-hashes.json").write_text(json.dumps({"good-1": {"source_sha256": "old-source", "derivative_sha256": engine._hash(proxy)}}))
            self.assertEqual(engine._verified_derivative(base, "good-1", "old-source"), proxy)
            self.assertIsNone(engine._verified_derivative(base, "good-1", "new-source"))
            proxy.write_bytes(b"overwritten proxy")
            self.assertIsNone(engine._verified_derivative(base, "good-1", "old-source"))

    def test_elbow_geometry(self):
        self.assertAlmostEqual(engine._angle([0, 0], [1, 0], [2, 0]), 180)
        self.assertAlmostEqual(engine._angle([0, 0], [1, 0], [1, 1]), 90)

    def test_inadequate_tracking_requires_review(self):
        status, _ = engine._decision(
            {"scores": {"good": 1}, "margin": 1, "out_of_distribution": False},
            {"coverage": .2, "frames_detected": 10, "duration": 10},
        )
        self.assertEqual(status, "review")

    def test_identical_reference_is_excluded_even_when_renamed(self):
        with tempfile.TemporaryDirectory() as folder:
            base = Path(folder)
            video = base / "renamed.mov"
            video.write_bytes(b"same footage")
            digest = engine._hash(video)
            samples = []
            for i, category in enumerate(["good", "rotation", "arm", "good", "rotation", "arm"]):
                samples.append({"id": str(i), "name": str(i), "label": engine.LABELS[category], "category": category, "sha256": digest if i == 0 else str(i), "features": [i] * len(engine.FEATURE_NAMES)})
            artifact = {"model_version": engine.MODEL_VERSION, **engine._fit(samples)}
            (base / "classifier.json").write_text(json.dumps(artifact))
            (base / "features").mkdir()
            extracted = {"feature_version": engine.MODEL_VERSION, "features": [0] * len(engine.FEATURE_NAMES), "metrics": {"coverage": 1, "frames_detected": 100, "duration": 20}, "timeline": []}
            (base / "features" / f"{digest}.json").write_text(json.dumps(extracted))
            with patch.object(engine, "_predict", wraps=engine._predict) as predict:
                result = engine.analyze(video, base)
            self.assertTrue(result["known_reference"])
            used_samples = predict.call_args[0][1]["samples"]
            self.assertEqual(len(used_samples), 5)
            self.assertNotIn(digest, [sample["sha256"] for sample in used_samples])
            self.assertNotIn("0", [ref["id"] for ref in result["references"]])

    def test_no_pose_returns_no_category(self):
        with tempfile.TemporaryDirectory() as folder:
            base = Path(folder)
            video = base / "empty.mov"
            video.write_bytes(b"not a reference")
            (base / "classifier.json").write_text(json.dumps({"model_version": engine.MODEL_VERSION, "samples": []}))
            with patch.object(engine, "extract_video", return_value={"features": None, "metrics": {"coverage": 0}, "timeline": []}):
                result = engine.analyze(video, base)
            self.assertIsNone(result["prediction"]["category"])
            self.assertEqual(result["prediction"]["status"], "review")
            self.assertEqual(result["prediction"]["scores"], [])

    def test_known_derivative_is_excluded_with_its_source(self):
        with tempfile.TemporaryDirectory() as folder:
            base = Path(folder)
            video = base / "downloaded-preview.mp4"
            video.write_bytes(b"known converted footage")
            alias = engine._hash(video)
            samples = []
            for i, category in enumerate(["good", "rotation", "arm", "good", "rotation", "arm"]):
                samples.append({"id": str(i), "name": str(i), "label": engine.LABELS[category], "category": category, "sha256": str(i), "sha256_aliases": [alias] if i == 0 else [], "features": [i] * len(engine.FEATURE_NAMES)})
            (base / "classifier.json").write_text(json.dumps({"model_version": engine.MODEL_VERSION, **engine._fit(samples)}))
            (base / "features").mkdir()
            extracted = {"feature_version": engine.MODEL_VERSION, "features": [0] * len(engine.FEATURE_NAMES), "metrics": {"coverage": 1, "frames_detected": 100, "duration": 20}, "timeline": []}
            (base / "features" / "0.json").write_text(json.dumps(extracted))
            with patch.object(engine, "_predict", wraps=engine._predict) as predict:
                result = engine.analyze(video, base)
            self.assertTrue(result["known_reference"])
            self.assertNotIn("0", [sample["id"] for sample in predict.call_args[0][1]["samples"]])


    def test_low_coverage_abstains_even_with_features(self):
        with tempfile.TemporaryDirectory() as folder:
            base = Path(folder)
            video = base / "poor-view.mov"
            video.write_bytes(b"poorly tracked")
            (base / "classifier.json").write_text(json.dumps({"model_version": engine.MODEL_VERSION, "samples": []}))
            extracted = {"features": [100] * len(engine.FEATURE_NAMES), "metrics": {"coverage": .2, "frames_detected": 20, "duration": 20}, "timeline": []}
            with patch.object(engine, "extract_video", return_value=extracted):
                result = engine.analyze(video, base)
            self.assertIsNone(result["prediction"]["category"])
            self.assertEqual(result["prediction"]["scores"], [])


if __name__ == "__main__":
    unittest.main()
