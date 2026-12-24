"""Offline hotel-agent evaluation and explicit live Tavily cassette recorder.

Offline evaluation never invents live evidence. Use --record-live to create a
fixture from the configured Tavily/FreeModel providers for one selected golden case.
"""
from __future__ import annotations

import argparse
import json
import statistics
from datetime import datetime, timezone
from pathlib import Path

from travel_planner.grounding import validate_stay_option
from travel_planner.stay_research import stay_nights

ROOT = Path(__file__).resolve().parents[1]
GOLDEN = ROOT / "evals" / "golden" / "hotel_cases.jsonl"
FIXTURES = ROOT / "evals" / "fixtures" / "hotel"


def load_cases() -> list[dict]:
    return [json.loads(line) for line in GOLDEN.read_text(encoding="utf-8").splitlines() if line.strip()]


def _context(case: dict) -> dict:
    return {
        "destination_city": case["destination"],
        "travelers": case["guests"],
        "budget_amount": case.get("budget"),
        "budget_currency": case.get("budget_currency", "INR"),
        "departure_date": case.get("checkin"),
        "checkout_date": case.get("checkout"),
        "return_date": case.get("checkout"),
        "dates": (f"{case['checkin']} to {case['checkout']}"
                  if case.get("checkin") and case.get("checkout") else "not supplied"),
        "nights": case.get("nights"),
        "research_id": "hotel-eval-" + case["case_id"],
    }


def record_live(case: dict) -> Path:
    """Run the real Stay Agent and persist source text plus provider diagnostics."""
    from backend import stay_agent

    query = (
        f"Find accommodation in {case['destination']} for {case['guests']} people "
        f"with budget INR {case.get('budget') or 'not supplied'}"
    )
    if case.get("checkin") and case.get("checkout"):
        query += f" from {case['checkin']} to {case['checkout']}"
    if case.get("preference") == "hostel":
        query += " hostel only"
    elif case.get("preference") == "family":
        query += " family accommodation"
    result = stay_agent({
        "user_query": query,
        "request_context": _context(case),
    })
    payload = result.get("accommodation_results") or {}
    diagnostics = payload.get("search_diagnostics") or []
    tavily_used = any(
        row.get("provider") == "Tavily"
        or any(str(provider.get("provider", "")).startswith("Tavily") and provider.get("result_count", 0) > 0
               for provider in row.get("provider_diagnostics", []))
        for row in diagnostics
    )
    if not tavily_used:
        raise RuntimeError("No successful Tavily search result was recorded; refusing to label this a Tavily fixture.")
    FIXTURES.mkdir(parents=True, exist_ok=True)
    output = FIXTURES / (case["case_id"] + ".json")
    cassette = {
        "fixture_kind": "live_tavily_stay_agent",
        "recorded_at": datetime.now(timezone.utc).isoformat(),
        "case": case,
        "provider": "Tavily",
        "source_pages": payload.get("source_pages", []),
        "items": payload.get("items", []),
        "rejected_items": payload.get("rejected_items", []),
        "search_diagnostics": diagnostics,
        "agent_status": (result.get("agent_statuses") or {}).get("stay_agent", {}),
    }
    output.write_text(json.dumps(cassette, ensure_ascii=False, indent=2), encoding="utf-8")
    return output


def evaluate_fixture(path: Path) -> dict:
    fixture = json.loads(path.read_text(encoding="utf-8"))
    items = fixture.get("items") or []
    source_pages = fixture.get("source_pages") or []
    rejected = fixture.get("rejected_items") or []
    grounded = []
    for item in items:
        ok, reasons = validate_stay_option(item)
        grounded.append((ok, reasons))
    displayed_price_items = [item for item in items if item.get("price_per_night") is not None]
    rating_items = [item for item in items if item.get("rating") is not None]
    all_images = [image for item in items for image in (item.get("images") or [])]
    complete = [
        bool(item.get("name") and item.get("source_url") and item.get("area")
             and (item.get("price_per_night") is not None or item.get("price_amount") is not None))
        for item in items
    ]
    math_rows = []
    for item in items:
        if item.get("price_per_night") is not None and item.get("nights") is not None:
            if item.get("total_price_basis") == "source_listed":
                math_rows.append(item.get("total_price") is not None)
            elif item.get("total_price_basis") == "calculated" and item.get("total_price") is not None:
                units = int(item.get("total_price_units") or 1)
                expected = round(float(item["price_per_night"]) * int(item["nights"]) * units, 2)
                math_rows.append(abs(float(item["total_price"]) - expected) < 0.01)
            else:
                math_rows.append(False)
    agent_status = fixture.get("agent_status") or {}
    no_evidence_correct = bool(items) or (
        agent_status.get("research_status") == "degraded/no_evidence" and not items
    )
    diagnostics = fixture.get("search_diagnostics", [])
    timeout_events = sum(1 for row in diagnostics if row.get("status") == "timeout")
    if agent_status.get("timed_out") and not timeout_events:
        timeout_events += 1
    operation_count = max(1, len(diagnostics) + int(agent_status.get("pages_fetched") or 0))
    latencies = []
    for row in diagnostics:
        if isinstance(row.get("latency_ms"), (int, float)):
            latencies.append(float(row["latency_ms"]))
        latencies.extend(
            float(provider["latency_ms"])
            for provider in row.get("provider_diagnostics", [])
            if isinstance(provider.get("latency_ms"), (int, float))
        )
    def rate(values):
        return round(100 * sum(bool(value) for value in values) / len(values), 2) if values else None
    return {
        "fixture": path.name,
        "source_pages": len(source_pages),
        "searches_used": agent_status.get("searches_used"),
        "pages_fetched": agent_status.get("pages_fetched"),
        "fetch_failures": agent_status.get("fetch_failures"),
        "tool_timeout_rate": round(100 * timeout_events / operation_count, 2),
        "grounded_price_rate": rate([
            validate_stay_option(item)[0] for item in displayed_price_items
        ]),
        "hallucinated_entity_rate": rate([not ok for ok, _ in grounded]),
        "rating_grounded_rate": rate([
            validate_stay_option(item)[0] for item in rating_items
        ]),
        "image_validity_rate": rate([
            bool(image.get("image_url") and image.get("image_credit")
                 and str(image.get("image_url")).startswith(("http://", "https://"))
                 and image.get("http_status") == 200
                 and str(image.get("content_type", "")).startswith("image/")
                 and 0 < int(image.get("size_bytes") or 0) <= 15 * 1024 * 1024)
            for image in all_images
        ]),
        "card_completeness_rate": rate(complete),
        "not_found_correctness": 100.0 if no_evidence_correct else 0.0,
        "nights_and_total_math_correctness": rate(math_rows),
        "items_grounded": sum(ok for ok, _ in grounded),
        "items_rejected": len(rejected),
        "latency_p50_ms": round(statistics.median(latencies), 1) if latencies else None,
        "latency_p95_ms": round(sorted(latencies)[min(len(latencies) - 1, int(len(latencies) * 0.95))], 1) if latencies else None,
        "grounding_errors": [reasons for ok, reasons in grounded if not ok],
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--record-live", action="store_true", help="Run one real Stay Agent case and save its source-page cassette.")
    parser.add_argument("--case", default="goa_2p_5n", help="Golden case id to record (default: goa_2p_5n).")
    parser.add_argument("--require-live-fixtures", action="store_true", help="Exit nonzero when no live Tavily cassettes exist.")
    args = parser.parse_args()

    cases = load_cases()
    if len(cases) < 25:
        print(f"FAIL: expected at least 25 golden cases, found {len(cases)}")
        return 1
    night_checks = []
    for case in cases:
        expected = case.get("expected", {}).get("night_count")
        if case.get("checkin") and case.get("checkout"):
            actual = stay_nights({"departure_date": case["checkin"], "checkout_date": case["checkout"]})
        else:
            actual = stay_nights({"nights": case.get("nights")})
        night_checks.append(actual == expected)
    if args.record_live:
        selected = next((case for case in cases if case["case_id"] == args.case), None)
        if selected is None:
            print(f"Unknown golden case: {args.case}")
            return 2
        try:
            path = record_live(selected)
            print(f"Recorded live Tavily cassette: {path.relative_to(ROOT)}")
        except Exception as exc:
            print(f"Live recording failed: {type(exc).__name__}: {exc}")
            return 2

    fixture_paths = sorted(FIXTURES.glob("*.json")) if FIXTURES.exists() else []
    metrics = [evaluate_fixture(path) for path in fixture_paths]
    report = {
        "golden_cases": len(cases),
        "night_math_correctness": rate_percent(night_checks),
        "live_tavily_fixtures": len(fixture_paths),
        "fixture_metrics": metrics,
        "targets": {
            "grounded_price_rate": 100,
            "hallucinated_entity_rate": 0,
            "rating_grounded_rate": 100,
            "image_validity_rate": 95,
            "card_completeness_rate": 90,
            "not_found_correctness": 100,
            "nights_and_total_math_correctness": 100,
        },
        "note": "Metrics are calculated only from recorded fixtures. Missing live fixtures are reported as unavailable, never fabricated.",
    }
    print(json.dumps(report, ensure_ascii=False, indent=2))
    if args.require_live_fixtures and not fixture_paths:
        return 2
    return 0 if all(night_checks) else 1


def rate_percent(values: list[bool]) -> float:
    return round(100 * sum(values) / len(values), 2) if values else 0.0


if __name__ == "__main__":
    raise SystemExit(main())
