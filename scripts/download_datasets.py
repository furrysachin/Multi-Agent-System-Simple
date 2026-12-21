"""Download public Kaggle datasets into data/raw/<category> using KaggleHub.

Only the one-time dataset acquisition step contacts Kaggle. The running
travel planner reads local files and never calls Kaggle or travel providers.
"""
import json
import shutil
from pathlib import Path
import kagglehub

ROOT = Path(__file__).resolve().parents[1]
manifest = json.loads((ROOT / "data" / "dataset_manifest.json").read_text(encoding="utf-8"))
failures = []
for category, config in manifest.items():
    slug = config.get("kaggle")
    if not slug:
        print(f"SKIP {category}: no public dataset configured")
        continue
    target = ROOT / "data" / "raw" / category
    target.mkdir(parents=True, exist_ok=True)
    try:
        downloaded = Path(kagglehub.dataset_download(slug))
        files = [p for p in downloaded.rglob("*") if p.is_file()]
        if not files:
            raise RuntimeError("Kaggle dataset contained no files")
        for source in files:
            destination = target / source.relative_to(downloaded)
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, destination)
        print(f"DOWNLOADED {category}: {slug} ({len(files)} files)")
    except Exception as exc:
        failures.append(category)
        print(f"FAILED {category}: {type(exc).__name__}: {exc}")
if failures:
    print("Failed categories:", ", ".join(failures))
    raise SystemExit(1)
