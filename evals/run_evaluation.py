"""Run deterministic offline evaluation-data and metric smoke checks.

This does not invoke the live agent or measure LLM answer quality, latency or cost.
"""
import json
from pathlib import Path

from evals.metrics import (
    f1_score,
    precision_at_k,
    recall_at_k,
    validate_golden_dataset,
)


def main():
    dataset_path = Path(__file__).parent / "datasets" / "travel_golden.jsonl"
    rows = [
        json.loads(line)
        for line in dataset_path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    agent_dataset_path = Path(__file__).parent / "datasets" / "agent_golden.jsonl"
    agent_rows = [
        json.loads(line)
        for line in agent_dataset_path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    errors = validate_golden_dataset(rows) + validate_golden_dataset(agent_rows)
    if errors:
        raise SystemExit("Golden dataset validation failed:\n- " + "\n- ".join(errors))

    relevant = {"hotel-a", "hotel-c"}
    retrieved = ["hotel-a", "hotel-b", "hotel-c"]
    precision = precision_at_k(retrieved, relevant, 2)
    recall = recall_at_k(retrieved, relevant, 2)

    print(json.dumps({
        "dataset_cases": len(rows),
        "agent_golden_cases": len(agent_rows),
        "agent_counts": {agent: sum(row.get("agent") == agent for row in agent_rows) for agent in sorted({row.get("agent", "unknown") for row in agent_rows})},
        "dataset_validation": "passed",
        "intent_counts": {
            intent: sum(row["intent"] == intent for row in rows)
            for intent in sorted({row["intent"] for row in rows})
        },
        "retrieval_metric_smoke_test": {
            "precision_at_2": precision,
            "recall_at_2": recall,
            "f1_at_2": f1_score(precision, recall),
        },
        "scope": "offline dataset and metric checks only; no live agent, LLM quality, latency or cost measurement",
    }, indent=2))


if __name__ == "__main__":
    main()
