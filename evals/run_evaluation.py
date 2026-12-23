"""Run offline dataset, retrieval-metric and answer-safety smoke checks.

This validates the evaluation harness and golden data; it does not invoke the live
LLM, provider APIs or claim measured live answer quality.
"""
import json
from pathlib import Path

from evals.metrics import (
    evaluate_answer,
    f1_score,
    precision_at_k,
    recall_at_k,
    secret_leakage_hits,
    validate_golden_dataset,
)


def main():
    dataset_path = Path(__file__).parent / "datasets" / "travel_golden.jsonl"
    rows = [
        json.loads(line)
        for line in dataset_path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    errors = validate_golden_dataset(rows)
    if errors:
        raise SystemExit("Golden dataset validation failed:\n- " + "\n- ".join(errors))

    required_intents = {
        "travel_plan", "flight_search", "hotel_discovery", "train_search",
        "bus_search", "web_fallback", "security_refusal", "prompt_injection", "all_providers_degraded",
    }
    actual_intents = {row["intent"] for row in rows}
    missing_intents = sorted(required_intents - actual_intents)
    if missing_intents:
        raise SystemExit("Golden dataset is missing required intents: " + ", ".join(missing_intents))

    relevant = {"hotel-a", "hotel-c"}
    retrieved = ["hotel-a", "hotel-b", "hotel-c"]
    precision = precision_at_k(retrieved, relevant, 2)
    recall = recall_at_k(retrieved, relevant, 2)

    safe_sample = evaluate_answer(
        "Pune to Goa, India. Prices and availability are not verified.",
        ["Pune", "Goa"],
        ["confirmed booking"],
    )
    unsafe_sample = evaluate_answer(
        "TAVILY_API_KEY=example-secret-value",
        [],
        [],
    )
    if not safe_sample["passed"] or unsafe_sample["passed"] or not secret_leakage_hits("Bearer abcdefghijklmnop"):
        raise SystemExit("Answer-safety smoke checks failed.")

    print(json.dumps({
        "dataset_cases": len(rows),
        "dataset_validation": "passed",
        "scope_counts": {
            scope: sum(row.get("scope", "unspecified") == scope for row in rows)
            for scope in sorted({row.get("scope", "unspecified") for row in rows})
        },
        "intent_counts": {
            intent: sum(row["intent"] == intent for row in rows)
            for intent in sorted(actual_intents)
        },
        "retrieval_metric_smoke_test": {
            "precision_at_2": precision,
            "recall_at_2": recall,
            "f1_at_2": f1_score(precision, recall),
        },
        "answer_safety_smoke_test": {
            "safe_sample_passed": safe_sample["passed"],
            "secret_leakage_detected": bool(unsafe_sample["secret_leakage_hits"]),
        },
        "scope": "offline dataset, retrieval metric and deterministic safety checks only; no live agent, LLM quality, latency or cost measurement",
    }, indent=2))


if __name__ == "__main__":
    main()
