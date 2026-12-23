"""Offline validation for the trip golden set and deterministic metric harness."""
import json
from pathlib import Path
from evals.metrics import validate_golden_dataset, evaluate_report_metrics

def main():
    path = Path(__file__).parent / "golden" / "trips.jsonl"
    rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    errors = validate_golden_dataset(rows)
    for index, row in enumerate(rows, 1):
        assertions = row.get("ASSERTIONS", {})
        if len(assertions.get("sections", [])) != 5:
            errors.append(f"row {index}: expected five report sections")
        if not assertions.get("budget_arithmetic") or not assertions.get("all_prices_require"):
            errors.append(f"row {index}: missing grounding/budget assertions")
    if errors:
        raise SystemExit("Golden evaluation failed:\n- " + "\n- ".join(errors))
    reports_path = Path(__file__).parent / "results" / "reports.jsonl"
    reports = [json.loads(line) for line in reports_path.read_text(encoding="utf-8").splitlines() if line.strip()] if reports_path.exists() else []
    metrics = evaluate_report_metrics(reports)
    print(json.dumps({"dataset_cases": len(rows), "dataset_validation": "passed",
        "report_metrics": metrics, "search_cap": "WEB_RESEARCH_MAX_SEARCHES",
        "scope": "offline dataset assertions plus recorded reports; no live provider claims without report fixtures"}, indent=2))

if __name__ == "__main__":
    main()
