"""Download the pinned MediaPipe pose model, verifying its checksum."""
from hashlib import sha256
from pathlib import Path
from urllib.request import urlopen

URL = "https://storage.googleapis.com/mediapipe-models/pose_landmarker/pose_landmarker_lite/float16/1/pose_landmarker_lite.task"
SHA256 = "59929e1d1ee95287735ddd833b19cf4ac46d29bc7afddbbf6753c459690d574a"
target = Path(__file__).resolve().parents[1] / "models" / "pose_landmarker_lite.task"

if target.exists() and sha256(target.read_bytes()).hexdigest() == SHA256:
    print("Pose model is ready.")
else:
    with urlopen(URL, timeout=120) as response:
        data = response.read()
    if sha256(data).hexdigest() != SHA256:
        raise RuntimeError("Pose model checksum did not match. The download was not saved.")
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(data)
    print("Downloaded and verified pose model.")
