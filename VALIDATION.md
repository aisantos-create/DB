# Verification — 29 November 2026

The local app is running at `http://127.0.0.1:8000` and uses all 30 supplied videos: 10 per category. No original video was modified or uploaded to an external service.

## Model results

A fixed standardized five-neighbor classifier correctly matched **29 of 30 labels (96.7%)** in leave-one-clip-out validation. Scaling and the reference set were refit inside each fold. No hyperparameters were selected against these results.

| Supplied label | Predicted good | Predicted limited rotation | Predicted bending top arm |
| --- | ---: | ---: | ---: |
| Good technique | 10 | 0 | 0 |
| Limited rotation | 0 | 10 | 0 |
| Bending top arm | 1 | 0 | 9 |

The review gates accepted 28 clips and flagged two. The one forced-choice error, `arm-1`, was flagged for review because its pose features were far from its remaining reference neighbors. `arm-3` was flagged because neighbors disagreed. The app retains these outcomes; it does not substitute filename labels as predictions.

These are exploratory results on the supplied recordings, which appear to share one paddler and environment. They do not establish accuracy for other athletes, recording sessions, camera positions, or on-water paddling. The model compares whole-clip pose summaries and cannot comprehensively identify multiple simultaneous faults.

Full results are in `models/training_report.json`. All 30 reference outputs were checked against their held-out predictions, with source and known derivative self-exclusion confirmed in `models/verification.json`.

## Functional checks

- Backend regression tests cover upload size/type/empty-file rejection, chunked request limits, queue limits, cross-origin requests, session-owned results and media, expiry, and the public edition's hidden reference library.
- Engine regression tests cover angle geometry, low-tracking abstention, no-pose abstention, source/derivative exclusion, and stale-derivative provenance.
- The live API analyzed all three reference categories, a renamed original MOV, and a newly encoded eight-second excerpt. The excerpt exercised uncached human-pose extraction; it is an execution test, not independent accuracy evidence.
- A real blank video returned “Unable to assess” with no class scores. A corrupt MP4 returned a failed job, not a classification.
- Browser playback supports byte-range seeking. Another browser session could not access an uploaded video's playback URL.
- All 30 previews and all 30 analysis proxies passed codec, dimensions, duration, and first/final-frame decoding checks; all thumbnails were verified.
- Desktop and 390px phone browser checks passed for playback, analysis, pose overlay, comparison modal, JSON export, library filtering, and absence of horizontal overflow or browser errors. The PWA service worker registered and cached only the app shell.

Evidence: `analysis/app-validation.json`, `analysis/previews-validation.json`, `analysis/proxies-validation.json`, and the actual-result screenshots in `analysis/ui-result-desktop.png` and `analysis/ui-result-mobile.png`.

## Remaining deployment limits

Public hosting was not deployed because the connected hosting plugins are disabled by the workspace administrator. Docker and Render configuration files are included, but Docker is not installed on this Mac, so the container and eventual HTTPS hosting have not been tested. Phone testing used browser viewport emulation, not a physical phone or app-store build. Installation on a phone requires an HTTPS host; the installed app still needs its analysis server.

`pip check` reports that the installed MediaPipe wheel's internal macOS 14 tag differs from this Mac's macOS 13.7.8. Actual imports, CPU pose inference, and end-to-end analysis succeeded. This environment warning is retained rather than hidden. The test client also emits a non-failing HTTPX deprecation warning.
