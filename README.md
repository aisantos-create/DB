# FORM · Dragon boat technique

A local web app for reviewing **OC-style dragon boat paddling** against three labeled categories: good technique, limited rotation, and bending the top arm. Built from the 30 supplied training videos.

## Open the app

On this Mac, double-click **run.command**, or run:

```sh
.venv/bin/python server.py
```

Open **http://127.0.0.1:8000**. Choose a reference clip or upload an MP4, MOV, M4V, or WebM (maximum 200 MB and 2 minutes). Analysis runs on the Mac, with no external AI service or API key. The UI shows a suggested category or a review flag, pose tracking coverage, elbow angles, a shoulder-turn proxy, and the nearest labeled reference clips. Results can be exported as JSON.

## What the first model does

MediaPipe tracks the shoulders, elbows, wrists, and hips on up to 100 sampled frames. Nine pose signals are summarized by their 10th, 50th, and 90th percentiles. A fixed five-neighbor classifier compares those 27 features with the labeled recordings. Filename labels are used to build the training set; filenames and background pixels are not prediction features.

The three category scores are **reference-vote shares, not calibrated probabilities**. Low tracking coverage, disagreement between neighbors, or a large distance from the references triggers a review flag. A failure to detect usable poses produces “Unable to assess.” A review flag is not proof that every unfamiliar movement will be rejected.

Elbow angles are projected 2D estimates. Shoulder turn uses inferred depth from a single camera and is not a measured anatomical torso-rotation angle. The higher wrist is a top-hand proxy that can be wrong during recovery. The current model summarizes the whole clip; it does not segment individual strokes or the catch/drive/recovery phases. It assigns one of three labels even though multiple faults can occur together.

Validation leaves out an entire clip at a time and refits scaling on the remaining clips. Exact copies of a training video are excluded from their own comparison, even if renamed. Results are saved in `models/training_report.json` and shown inside the app. All supplied examples appear to share one paddler, clothing, and recording environment, so these results do **not** establish performance on unseen athletes, other camera views, or on-water footage. Add independently labeled clips from multiple paddlers and sessions, then use a separate held-out evaluation before relying on this for coaching.

## Phone and public website

The interface adapts to phone screens and includes an installable Progressive Web App. On an HTTPS deployment, use the browser's installation action or **Share → Add to Home Screen** on iPhone. The app shell can load offline; analysis requires a connection to the running server. This is a mobile web app, not an App Store or Play Store binary.

For phone testing on the same Wi-Fi, run `HOST=0.0.0.0 .venv/bin/python server.py` and open the Mac's LAN address with port 8000. Installation/offline features generally require HTTPS (localhost is the desktop development exception).

The supplied `Dockerfile` and `render.yaml` prepare a public HTTPS deployment. Hosting is **not yet published**: the connected hosting plugins are disabled by the workspace administrator. No account or paid service has been created. When hosting is enabled, deploy this folder to a Docker-capable service. Render supports [Docker-based web services](https://render.com/docs/docker) and [Blueprint configuration](https://render.com/docs/blueprint-spec).

`dist/FORM-app.zip` is the compact deployment bundle. It includes the app, trained numerical model, and pose model, but omits training videos, thumbnails, uploads, and the Mac-specific virtual environment. Run the installation steps below after unzipping it on another computer. The full reference video library remains available in the original workspace.

Production defaults omit the original reference video library. The classifier still works from its numerical pose references; this avoids publishing the training footage with the public app. Uploads are processed on the server, are visible only to the uploading browser session, and are deleted after one hour or when the server restarts. Do not run multiple server workers: jobs and session-owned upload metadata are held in one process. This is a small prototype server with a single analysis worker, a queue of three jobs, and no account/history system.

Build locally if Docker is available:

```sh
docker build -t form-technique .
docker run --rm -p 8000:8000 -e SECURE_COOKIES=0 form-technique
```

`SECURE_COOKIES=0` is for local HTTP testing only; leave it enabled behind production HTTPS. The container downloads the checksum-pinned pose model when needed and includes the trained classifier JSON. It does not need the 1.8 GB of source footage to analyze new uploads.

## Install on another computer

Use **Python 3.12** (the pinned MediaPipe version does not support Python 3.15).

```sh
python3.12 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python scripts/download_model.py
.venv/bin/python server.py
```

To retrain, place the labeled source clips in `data/videos/`, retaining their label-and-number filenames, then run:

```sh
.venv/bin/python scripts/train_model.py
```

Prepared low-resolution proxies, when present and complete, speed up extraction; training identities retain the original video hashes. Cached features are versioned and stored locally under `models/features/`. The training script refuses duplicate source content and insufficient usable clips per class.

## Verification and files

Install `requirements-dev.txt` to run the tests on a fresh machine.

```sh
.venv/bin/python -m unittest technique.test_engine
.venv/bin/python -m pytest tests
```

- `web/`: responsive app and PWA assets, without a frontend build step.
- `server.py`: upload, analysis queue, reference library, and session-scoped playback.
- `technique/engine.py`: pose feature extraction, uncertainty gates, and reference classifier.
- `models/classifier.json`: portable trained model.
- `models/training_report.json`: actual validation and per-clip results.
- `analysis/dataset_report.md`: source-video inspection notes.

On this Mac, the MediaPipe wheel's internal platform tag names macOS 14 while the host is macOS 13.7.8. `pip check` therefore reports a platform warning, despite successful runtime imports and pose inference. Do not interpret the runtime tests as a broad compatibility guarantee. The Docker deployment targets Linux and still needs testing on its eventual host.

Model source: [Google MediaPipe Pose Landmarker](https://developers.google.com/edge/mediapipe/solutions/vision/pose_landmarker). Its model is downloaded for local inference; user videos are not sent to Google.
