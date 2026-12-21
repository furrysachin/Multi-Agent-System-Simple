"""Clean datasets, train one local recommendation model per travel category."""
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from travel_planner.dataset_engine import train_all  # noqa: E402

DATA_ROOT = Path(os.getenv("TRAVEL_DATA_DIR", str(ROOT / "data"))).expanduser().resolve()
results = train_all()
out = DATA_ROOT / "training_report.json"
out.parent.mkdir(parents=True, exist_ok=True)
out.write_text(json.dumps(results, indent=2, ensure_ascii=False), encoding="utf-8")

for row in results:
    print(
        f"{row['category']}: {row['status']} | "
        f"rows={row.get('rows', 0)} | cleaning={row.get('cleaning', {})} | "
        f"price_model={row.get('price_model_evaluation')}"
    )
print(f"Report saved: {out}")
failed = [row for row in results if row.get("status") in {"error", "no_dataset"}]
if failed:
    print("Training failed for:", ", ".join(row["category"] for row in failed))
    raise SystemExit(1)
