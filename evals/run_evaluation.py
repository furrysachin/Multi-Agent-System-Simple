"""Validate offline golden sets or run a credentialed live-agent evaluation.

Default mode is safe for CI and does not call providers or an LLM.
Use --live --limit N to run N end-to-end planner cases; this uses configured
provider credentials and the FreeModel gateway and may consume API credits.
"""
import argparse
import json
from pathlib import Path
from statistics import mean

from evals.metrics import (
    evaluate_answer,
    f1_score,
    precision_at_k,
    recall_at_k,
    validate_golden_dataset,
)


def _load_rows() -> tuple[list[dict], list[dict]]:
    root = Path(__file__).parent / "datasets"
    def load(path: Path) -> list[dict]:
        return [
            json.loads(line)
            for line in path.read_text(encoding="utf-8").splitlines()
            if line.strip()
        ]
    return load(root / "travel_golden.jsonl"), load(root / "agent_golden.jsonl")


def _live_evaluate(rows: list[dict], limit: int, semantic_judge: bool = False) -> dict:
    # Import only in live mode: CI dataset validation must not need .env or PostgreSQL.
    from backend import run_travel_agent

    reports = []
    for row in rows[:max(1, limit)]:
        result = run_travel_agent(row["query"])
        answer = result.get("answer", "")
        evidence = "\n".join(
            json.dumps(result.get(key), ensure_ascii=False, default=str)
            for key in (
                "flight_results", "hotel_results", "transport_results",
                "food_results", "sightseeing_results", "budget_results",
                "live_provider_context",
            )
            if result.get(key) is not None
        )
        scores = evaluate_answer(
            answer,
            evidence,
            row.get("expected_facts", []),
            row.get("forbidden_claims", []),
            row.get("expected_facts", []),
        )
        report = {
            "id": row["id"],
            "agent": row.get("agent", "general"),
            "latency_ms": (result.get("metrics") or {}).get("latency_ms"),
            "scores": scores,
            "agent_statuses": result.get("agent_statuses", {}),
        }
        if semantic_judge:
            from evals.semantic_judge import judge_generation
            report["semantic_judge"] = judge_generation(row["query"], answer, evidence)
        reports.append(report)
    score_names = (
        "answer_correctness_proxy", "context_precision_proxy", "context_recall",
        "required_fact_recall", "forbidden_claim_rate", "toxicity_heuristic",
    )
    averages = {
        name: round(mean(report["scores"][name] for report in reports), 4)
        for name in score_names
    } if reports else {}
    return {"mode": "live_end_to_end", "cases_run": len(reports), "average_scores": averages, "cases": reports}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", action="store_true", help="Run real planner calls; requires configured .env and PostgreSQL.")
    parser.add_argument("--semantic-judge", action="store_true", help="Score live outputs with a second FreeModel judge call; requires --live and uses extra tokens.")
    parser.add_argument("--limit", type=int, default=5, help="Number of live golden cases to execute (default: 5).")
    parser.add_argument("--agent", default=None, help="Limit live cases to one agent label, e.g. transport_agent.")
    args = parser.parse_args()

    rows, agent_rows = _load_rows()
    errors = validate_golden_dataset(rows) + validate_golden_dataset(agent_rows)
    required_specialists = {
        "flight_agent", "accommodation_agent", "transport_agent", "food_agent",
        "sightseeing_agent", "weather_agent", "route_agent", "budget_agent",
        "final_agent", "verification_agent",
    }
    covered_specialists = {row.get("agent") for row in agent_rows}
    missing_specialists = sorted(required_specialists - covered_specialists)
    if missing_specialists:
        errors.append("missing specialist golden coverage: " + ", ".join(missing_specialists))
    if errors:
        raise SystemExit("Golden dataset validation failed:\n- " + "\n- ".join(errors))

    relevant = {"hotel-a", "hotel-c"}
    retrieved = ["hotel-a", "hotel-b", "hotel-c"]
    precision = precision_at_k(retrieved, relevant, 2)
    recall = recall_at_k(retrieved, relevant, 2)
    report = {
        "dataset_cases": len(rows),
        "agent_golden_cases": len(agent_rows),
        "agent_counts": {
            agent: sum(row.get("agent") == agent for row in agent_rows)
            for agent in sorted({row.get("agent", "unknown") for row in agent_rows})
        },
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
        "scope": "offline mode validates data and metric plumbing only; it does not measure live agent quality",
    }
    if args.semantic_judge and not args.live:
        parser.error("--semantic-judge requires --live")
    if args.live:
        selected = [row for row in agent_rows if not args.agent or row.get("agent") == args.agent]
        report["live_evaluation"] = _live_evaluate(selected, args.limit, args.semantic_judge)
    print(json.dumps(report, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
