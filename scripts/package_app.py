"""Build a deployable source bundle without private training footage or uploads."""
from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED

root = Path(__file__).resolve().parents[1]
required = ["models/classifier.json", "models/training_report.json", "models/pose_landmarker_lite.task"]
for relative in required:
    if not (root / relative).is_file():
        raise SystemExit(f"Prepare {relative} before packaging the app.")
paths = [root / name for name in [
    "server.py", "README.md", "Dockerfile", ".dockerignore", "render.yaml",
    "requirements.txt", "requirements-dev.txt", "run.command", *required,
]]
for folder in ["web", "technique", "scripts", "tests"]:
    paths.extend(p for p in (root / folder).rglob("*")
                 if p.is_file() and "__pycache__" not in p.parts)
for name in ["VALIDATION.md", "analysis/app-validation.json", "models/verification.json"]:
    if (root / name).exists():
        paths.append(root / name)
destination = root / "dist" / "FORM-app.zip"
destination.parent.mkdir(exist_ok=True)
with ZipFile(destination, "w", compression=ZIP_DEFLATED, compresslevel=6) as bundle:
    for path in sorted(set(paths)):
        bundle.write(path, path.relative_to(root))
print(f"Created {destination} ({destination.stat().st_size / 1048576:.1f} MiB). Training footage and uploads excluded.")
