"""Exercise the running app with real references and the upload/decoder path."""
import json
import subprocess
import time
from pathlib import Path
import httpx
import imageio_ffmpeg

ROOT = Path(__file__).resolve().parents[1]
BASE = "http://127.0.0.1:8000"


def wait(client, response):
    response.raise_for_status()
    key = response.json()["id"]
    deadline = time.monotonic() + 240
    while time.monotonic() < deadline:
        job = client.get(f"/api/jobs/{key}")
        job.raise_for_status()
        result = job.json()
        if result["status"] in {"complete", "failed"}:
            return result
        time.sleep(.5)
    raise AssertionError(f"Job {key} timed out")


def main():
    report = {"references": [], "checks": []}
    with httpx.Client(base_url=BASE, timeout=60) as client:
        data = client.get("/api/dataset").json()
        assert data["model"]["status"] == "ready", "Model is not ready"
        assert len(data["clips"]) == 30
        for key in ["good-1", "rotation-1", "arm-1"]:
            job = wait(client, client.post("/api/analyze-reference", json={"clip_id": key}))
            assert job["status"] == "complete", job
            result = job["result"]
            assert result["known_reference"]
            assert key not in [item["id"] for item in result["references"]]
            scores = result["prediction"]["scores"]
            assert not scores or abs(sum(item["score"] for item in scores) - 1) < 1e-8
            video = client.get(result["video_url"], headers={"Range": "bytes=0-15"})
            assert video.status_code == 206, (key, video.status_code)
            assert len(video.content) == 16
            report["references"].append({"id": key, "prediction": result["prediction"], "metrics": result["metrics"]})
            print(key, result["prediction"]["label"], result["prediction"]["status"], flush=True)
        report["checks"].append("All three reference categories complete; each excludes itself; video seeking serves byte ranges")
        with (ROOT / "data/videos/Good technique 7.mov").open("rb") as video:
            job = wait(client, client.post("/api/analyze", files={"file": ("renamed-upload.mov", video, "video/quicktime")}))
        assert job["status"] == "complete", job
        result = job["result"]
        assert result["known_reference"]
        assert "good-7" not in [item["id"] for item in result["references"]]
        assert client.get(result["video_url"], headers={"Range": "bytes=0-15"}).status_code == 206
        with httpx.Client(base_url=BASE) as other:
            assert other.get(result["video_url"]).status_code == 404
        report["checks"].append("Real renamed MOV upload analyzed, self-reference excluded, H264 playback generated, second browser denied access")
        print("Renamed real upload passed", flush=True)
        excerpt = ROOT / "analysis/upload-excerpt.mp4"
        subprocess.run([imageio_ffmpeg.get_ffmpeg_exe(), "-nostdin", "-v", "error", "-y",
                        "-ss", "3", "-i", str(ROOT / "data/previews/good-7.mp4"),
                        "-t", "8", "-an", "-vf", "scale=640:360,fps=24", "-c:v", "libx264",
                        "-preset", "veryfast", "-crf", "27", "-pix_fmt", "yuv420p", str(excerpt)],
                       check=True, timeout=45)
        with excerpt.open("rb") as video:
            fresh = wait(client, client.post("/api/analyze", files={"file": ("test-excerpt.mp4", video, "video/mp4")}))
        assert fresh["status"] == "complete", fresh
        assert not fresh["result"]["known_reference"]
        assert fresh["result"]["metrics"]["frames_detected"] > 0
        report["checks"].append("Newly encoded excerpt exercises uncached human-pose extraction and prediction through upload API; execution test only, not independent accuracy evidence")
        print("Uncached human-pose upload passed", flush=True)
        with (ROOT / "analysis/blank-check.mp4").open("rb") as video:
            blank = wait(client, client.post("/api/analyze", files={"file": ("blank.mp4", video, "video/mp4")}))
        assert blank["status"] == "complete", blank
        assert blank["result"]["prediction"]["category"] is None
        assert blank["result"]["prediction"]["scores"] == []
        report["checks"].append("Real blank-video upload returns Unable to assess with no class scores")
        invalid = wait(client, client.post("/api/analyze", files={"file": ("corrupt.mp4", b"invalid-video", "video/mp4")}))
        assert invalid["status"] == "failed"
        report["checks"].append("Corrupt video reports a failed job instead of a classification")
    (ROOT / "analysis/app-validation.json").write_text(json.dumps(report, indent=2))
    print("Verified live app upload, analysis, playback, and privacy paths.")


if __name__ == "__main__":
    main()
