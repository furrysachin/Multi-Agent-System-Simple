"""Clean datasets, train one local recommendation model per travel category."""
import json
import os
from pathlib import Path
from travel_planner.dataset_engine import train_all
ROOT=Path(__file__).resolve().parents[1]
DATA_ROOT=Path(os.getenv("TRAVEL_DATA_DIR",str(ROOT/"data"))).expanduser().resolve()
results=train_all()
out=DATA_ROOT/"training_report.json"; out.parent.mkdir(parents=True,exist_ok=True)
out.write_text(json.dumps(results,indent=2,ensure_ascii=False),encoding="utf-8")
for row in results: print(f"{row['category']}: {row['status']} | rows={row.get('rows',0)} | cleaning={row.get('cleaning',{})}")
print(f"Report saved: {out}")
