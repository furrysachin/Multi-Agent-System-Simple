"""Download public Kaggle datasets into data/raw/<category> using KaggleHub.

Only the one-time dataset acquisition step contacts Kaggle. The running
travel planner reads local files and never calls Kaggle or travel providers.
"""
import json
import shutil
import os
from pathlib import Path
from urllib.request import urlopen
import kagglehub

ROOT = Path(__file__).resolve().parents[1]
DATA_ROOT = Path(os.getenv("TRAVEL_DATA_DIR", str(ROOT / "data"))).expanduser().resolve()
manifest = json.loads((ROOT / "data" / "dataset_manifest.json").read_text(encoding="utf-8"))
failures = []
for category, config in manifest.items():
    github_files = config.get("github_files") or []
    target = DATA_ROOT / "raw" / category
    target.mkdir(parents=True, exist_ok=True)
    for file_info in github_files:
        try:
            url = file_info["url"]
            filename = file_info["filename"]
            with urlopen(url, timeout=60) as response:
                payload = response.read()
            if not payload:
                raise RuntimeError("Downloaded dataset file was empty")
            (target / filename).write_bytes(payload)
            print(f"DOWNLOADED {category}: {filename} ({len(payload)} bytes)")
        except Exception as exc:
            failures.append(category)
            print(f"FAILED {category} / {file_info.get('filename')}: {type(exc).__name__}: {exc}")
    slugs = [config.get("kaggle"), *(config.get("additional_kaggle") or [])]
    slugs = [slug for slug in slugs if slug]
    if not slugs:
        if not github_files:
            print(f"SKIP {category}: no public dataset configured")
        continue
    target = DATA_ROOT / "raw" / category
    target.mkdir(parents=True, exist_ok=True)
    category_failed = False
    for slug in slugs:
        try:
            downloaded = Path(kagglehub.dataset_download(slug))
            files = [p for p in downloaded.rglob("*") if p.is_file()]
            if not files:
                raise RuntimeError("Kaggle dataset contained no files")
            prefix = slug.replace("/", "__")
            for source in files:
                destination = target / f"{prefix}__{source.name}"
                shutil.copy2(source, destination)
            print(f"DOWNLOADED {category}: {slug} ({len(files)} files)")
        except Exception as exc:
            category_failed = True
            print(f"FAILED {category} / {slug}: {type(exc).__name__}: {exc}")
    if category_failed:
        failures.append(category)
if failures:
    print("Failed categories:", ", ".join(failures))
    raise SystemExit(1)
