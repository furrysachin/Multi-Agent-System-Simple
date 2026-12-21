"""Download configured public datasets once; skip existing raw category data by default."""
import argparse
import json
import os
import shutil
from pathlib import Path
from urllib.request import urlopen

import kagglehub

ROOT = Path(__file__).resolve().parents[1]
DATA_ROOT = Path(os.getenv("TRAVEL_DATA_DIR", str(ROOT / "data"))).expanduser().resolve()
MANIFEST = ROOT / "data" / "dataset_manifest.json"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--force",
        action="store_true",
        help="Re-fetch sources even when a category already has raw files.",
    )
    args = parser.parse_args()
    manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
    failures = []

    for category, config in manifest.items():
        target = DATA_ROOT / "raw" / category
        target.mkdir(parents=True, exist_ok=True)
        existing = [path for path in target.rglob("*") if path.is_file() and path.suffix.lower() in {".csv", ".xlsx", ".parquet", ".json"}]
        if existing and not args.force:
            print(f"SKIP {category}: {len(existing)} existing raw files (use --force to refresh)")
            continue

        source_failures = []
        for file_info in config.get("github_files") or []:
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
                source_failures.append(f"{file_info.get('filename')}: {type(exc).__name__}: {exc}")
                print(f"FAILED {category} / {file_info.get('filename')}: {type(exc).__name__}: {exc}")

        slugs = [
            slug for slug in
            [config.get("kaggle"), *(config.get("additional_kaggle") or [])]
            if slug
        ]
        for slug in slugs:
            try:
                downloaded = Path(kagglehub.dataset_download(slug))
                files = [path for path in downloaded.rglob("*") if path.is_file()]
                if not files:
                    raise RuntimeError("Kaggle dataset contained no files")
                prefix = slug.replace("/", "__")
                for source in files:
                    destination = target / f"{prefix}__{source.name}"
                    shutil.copy2(source, destination)
                print(f"DOWNLOADED {category}: {slug} ({len(files)} files)")
            except Exception as exc:
                source_failures.append(f"{slug}: {type(exc).__name__}: {exc}")
                print(f"FAILED {category} / {slug}: {type(exc).__name__}: {exc}")

        usable = [
            path for path in target.rglob("*")
            if path.is_file() and path.suffix.lower() in {".csv", ".xlsx", ".parquet", ".json"}
        ]
        if not usable:
            failures.append(category)
            print(f"ERROR {category}: no usable raw dataset files were obtained")
        elif source_failures:
            print(
                f"WARNING {category}: {len(source_failures)} source(s) failed; "
                f"continuing with {len(usable)} available file(s)"
            )

    if failures:
        print("Categories without usable data:", ", ".join(failures))
        return 1
    print("Dataset acquisition complete.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
