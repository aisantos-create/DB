from pathlib import Path
import time

from fastapi.testclient import TestClient
import pytest

import server


class PendingExecutor:
    def submit(self, *args, **kwargs):
        pass

    def shutdown(self, **kwargs):
        pass


@pytest.fixture
def clients(monkeypatch, tmp_path):
    monkeypatch.setattr(server, "UPLOADS", tmp_path / "uploads")
    monkeypatch.setattr(server, "executor", PendingExecutor())
    monkeypatch.setattr(server, "model_report", lambda: {"status": "ready", "training_clips": 30})
    server.jobs.clear()
    with TestClient(server.app) as first:
        second = TestClient(server.app)
        # Initialize different session cookies before creating any jobs.
        first.get("/api/health")
        second.get("/api/health")
        yield first, second
        second.close()
    server.jobs.clear()


def test_upload_is_scoped_to_browser_and_filename_is_not_trusted(clients):
    first, second = clients
    response = first.post("/api/analyze", files={"file": ("../../escape.mp4", b"test-video", "video/mp4")})
    assert response.status_code == 202
    key = response.json()["id"]
    assert (server.UPLOADS / key / "source.mp4").read_bytes() == b"test-video"
    assert first.get(f"/api/jobs/{key}").status_code == 200
    assert "owner" not in first.get(f"/api/jobs/{key}").json()
    assert second.get(f"/api/jobs/{key}").status_code == 404
    assert second.get(f"/uploads/{key}/source.mp4").status_code == 404
    assert first.get(f"/uploads/{key}/source.mp4").status_code == 200


def test_limits_and_empty_files_leave_no_reserved_jobs(clients, monkeypatch):
    first, _ = clients
    assert first.post("/api/analyze", files={"file": ("bad.txt", b"x")}).status_code == 415
    assert first.post("/api/analyze", files={"file": ("empty.mov", b"")}).status_code == 400
    monkeypatch.setattr(server, "MAX_BYTES", 8)
    assert first.post("/api/analyze", files={"file": ("large.mp4", b"123456789")}).status_code == 413
    assert not server.jobs
    assert not list(server.UPLOADS.iterdir())


def test_busy_visitor_cannot_fill_queue(clients):
    first, second = clients
    assert first.post("/api/analyze", files={"file": ("one.mov", b"video")}).status_code == 202
    assert first.post("/api/analyze", files={"file": ("two.mov", b"video")}).status_code == 429
    assert second.post("/api/analyze", files={"file": ("two.mov", b"video")}).status_code == 202


def test_cross_origin_upload_rejected(clients):
    first, _ = clients
    response = first.post("/api/analyze", headers={"Origin": "https://unrelated.example"},
                          files={"file": ("test.mov", b"video")})
    assert response.status_code == 403
    assert not server.jobs


def test_chunked_upload_body_is_limited_before_parsing(clients, monkeypatch):
    first, _ = clients
    monkeypatch.setattr(server, "MAX_BYTES", 1)
    body = b'--boundary\r\nContent-Disposition: form-data; name="file"; filename="large.mp4"\r\nContent-Type: video/mp4\r\n\r\n' + b'x' * (1024 * 1024 + 200) + b'\r\n--boundary--\r\n'
    response = first.post("/api/analyze", content=iter([body]),
                          headers={"Content-Type": "multipart/form-data; boundary=boundary"})
    assert response.status_code == 413
    assert not server.jobs


def test_completed_uploads_expire(clients):
    first, _ = clients
    key = first.post("/api/analyze", files={"file": ("test.mov", b"video")}).json()["id"]
    server.jobs[key].update(status="complete", updated=time.time() - server.JOB_TTL - 1)
    server.clean_expired()
    assert first.get(f"/api/jobs/{key}").status_code == 404
    assert not (server.UPLOADS / key).exists()


def test_public_edition_omits_private_reference_videos(clients, monkeypatch):
    first, _ = clients
    monkeypatch.setattr(server, "INCLUDE_LIBRARY", False)
    assert first.get("/api/dataset").json()["clips"] == []
    assert first.get("/media/thumbnails/good-1.jpg").status_code == 404
    assert first.post("/api/analyze-reference", json={"clip_id": "good-1"}).status_code == 404
