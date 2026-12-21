"""Clean datasets, train one local recommendation model per travel category."""
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from travel_planner.dataset_engine import RAW, CATEGORIES, train_all  # noqa: E402
from travel_planner.phase1_reports import write_phase1_reports  # noqa: E402

DATA_ROOT = Path(os.getenv("TRAVEL_DATA_DIR", str(ROOT / "data"))).expanduser().resolve()
for category in CATEGORIES:
    category_dir = RAW / category
    files = [path for path in category_dir.rglob("*") if path.is_file()] if category_dir.exists() else []
    extensions = sorted({path.suffix.lower() or "<no-extension>" for path in files})
    print(
        f"RAW_PREFLIGHT {category}: exists={category_dir.exists()} "
        f"files={len(files)} extensions={extensions}"
    )
results = train_all()
out = DATA_ROOT / "training_report.json"
out.parent.mkdir(parents=True, exist_ok=True)
out.write_text(json.dumps(results, indent=2, ensure_ascii=False, default=str), encoding="utf-8")
report_paths = write_phase1_reports(results, DATA_ROOT / "reports" / "phase1")

for row in results:
    if row.get("status") == "error":
        print(
            f"TRAINING_ERROR {row.get('category')}: "
            f"{row.get('error_type', 'UnknownError')}: {row.get('error', 'No details')}"
        )
    clean = row.get("cleaning") or {}
    source_audit = clean.get("source_audit") or {}
    print(
        f"{row['category']}: {row['status']} | "
        f"input_rows={clean.get('input_rows', 0)} | output_rows={row.get('rows', 0)} | "
        f"duplicates_removed={clean.get('duplicates_removed', 0)} | "
        f"missing_prices={clean.get('missing_prices', 0)} | "
        f"raw_source_files={source_audit.get('source_file_count', 0)} | "
        f"price_model_status={row.get('price_model_status', 'NOT_REPORTED')} | "
        f"test_metrics={row.get('price_model_evaluation')}"
    )
print(f"Report saved: {out}")
for report_name, report_path in report_paths.items():
    print(f"Phase 1 report saved: {report_name} -> {report_path}")
failed = [row for row in results if row.get("status") in {"error", "no_dataset"}]
if failed:
    print("Training failed for:", ", ".join(row["category"] for row in failed))
    raise SystemExit(1)
