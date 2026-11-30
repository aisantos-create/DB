# Pose reference model

This is an experimental reference-comparison model for the three labels supplied
with the videos. It does not train a video foundation model. MediaPipe extracts
pose landmarks locally; the reference classifier compares 27 aggregated posture
features against the labeled clips.

Each video contributes exactly one feature vector. The vector contains the 10th,
50th and 90th percentile of nine quantities: inferred top-hand elbow angle,
bottom-hand elbow angle, smaller and larger elbow angles, estimated shoulder
turn, image-plane torso lean, wrist separation normalized to torso length,
upper-wrist height normalized to torso length, and elbow-angle asymmetry. The
higher wrist is a proxy for the top hand, not a guaranteed anatomical identity.

Elbow angles use image coordinates corrected for frame aspect ratio. Shoulder
turn uses the horizontal/depth direction of MediaPipe's estimated world-space
shoulder line. This is a monocular estimate, not a measured torso angle. The
rotation range displayed in the app is the difference between its 90th and 10th
percentiles. Perspective and occlusion can substantially affect these values.

Training stores the raw feature vectors and normalization parameters in
`models/classifier.json`. Prediction uses the five closest standardized feature
vectors with inverse-distance weights. Class scores are normalized neighbor
weights, **not calibrated probabilities**.

Prepared proxies are reused only when their source and derivative hashes match
the provenance manifest written after media generation. Replacing a source or
proxy invalidates that link. Cached features use the original source hash and
feature-extraction version, so an original remains the identity of its derivatives.

Validation leaves one complete clip out at a time. The standardization and
reference set are fit using only the other clips. No frames from the held-out
clip are used in its comparison. The report provides forced-choice accuracy,
a confusion matrix, and suggestion coverage/accuracy after the review gates.
Exact file hashes prevent a known clip, including a renamed byte-identical
upload and the bundled preview/proxy derivatives, from voting for itself during
app analysis. Other re-encoded or edited copies are not guaranteed to be
recognized as duplicates.

Review is required for poor pose coverage, too few valid frames, a very short
clip, disagreement between reference matches, or distance beyond the training
set's neighborhood. These checks do not establish reliability on other paddlers.
The examples appear to share a paddler and recording setup. Validation on these
clips therefore does not measure generalization to a new paddler, camera,
recording session, or on-water movement. Separate paddlers and sessions are
needed before making that claim. No hyperparameter selection is performed on
the reported held-out predictions.

The classifier assumes one dominant category per clip. Multiple simultaneous
technique issues and unrelated movements are not comprehensively modeled.

## Initial evaluation

All 30 supplied clips produced usable features (10 per category). The frozen
five-neighbor model scored **29/30 (96.7%)** in leave-one-clip-out forced-choice
validation. Per-category correct counts were 10/10 good technique, 10/10 limited
rotation, and 9/10 bending top arm. Review gates withheld a suggestion on two
clips; all 28 remaining suggestions matched the supplied labels. The incorrect
forced-choice result, `arm-1`, was flagged for review because its features were
far from the reference examples. `arm-3` was flagged because neighbors disagreed.

These numbers describe this small, apparently same-paddler/same-setting dataset.
They are not an estimate of accuracy on new paddlers or on-water footage, and
the category vote percentages must not be presented as calibrated confidence.
`models/training_report.json` contains the full confusion matrix and every
held-out prediction. `models/verification.json` records real blank-video
abstention, reference consistency, and derivative-exclusion checks.
