"""Deterministic group budget calculations; no LLM arithmetic."""
from __future__ import annotations
from decimal import Decimal, InvalidOperation
from collections import defaultdict

REQUIRED = ("outbound_transport", "return_transport", "stay", "food", "local_transport", "sightseeing")

def calculate_budget(items: list[dict], travelers: int, budget: Decimal | int | float | None,
                     currency: str = "INR") -> dict:
    if travelers < 1:
        raise ValueError("travelers must be >= 1")
    totals = defaultdict(Decimal)
    sources = defaultdict(list)
    for item in items:
        if str(item.get("currency", currency)).upper() != currency.upper():
            continue
        if not item.get("source_url") or not item.get("evidence_snippet"):
            continue
        amount = item.get("amount")
        if amount is None:
            continue
        try:
            value = Decimal(str(amount))
        except InvalidOperation:
            continue
        if value < 0:
            continue
        category = item.get("category")
        if category not in REQUIRED:
            continue
        group_value = value * travelers if item.get("scope") == "per_person" else value
        if item.get("scope") not in {"group", "per_person"}:
            continue
        totals[category] += group_value
        sources[category].append(item["source_url"])
    missing = [category for category in REQUIRED if category not in totals]
    complete = not missing
    actual = sum(totals.values(), Decimal("0")) if totals else None
    remaining = None
    if complete and budget is not None:
        remaining = Decimal(str(budget)) - actual
    return {
        "currency": currency.upper(), "travelers": travelers,
        "categories": {key: float(value) for key, value in totals.items()},
        "missing_categories": missing, "complete": complete,
        "estimated_total": float(actual) if actual is not None else None,
        "remaining_buffer": float(remaining) if remaining is not None else None,
        "budget": float(Decimal(str(budget))) if budget is not None else None,
        "sources": dict(sources),
    }
