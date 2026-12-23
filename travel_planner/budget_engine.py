"""Deterministic group budget calculations; no LLM arithmetic."""
from __future__ import annotations
from decimal import Decimal, InvalidOperation
from collections import defaultdict

REQUIRED = ("outbound_transport", "return_transport", "stay", "food", "local_transport", "sightseeing")

def calculate_budget(items: list[dict], travelers: int, budget: Decimal | int | float | None,
                     currency: str = "INR", nights: int | None = None) -> dict:
    if travelers < 1:
        raise ValueError("travelers must be >= 1")
    options = defaultdict(list)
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
        scope = item.get("scope")
        if scope == "per_person":
            group_value = value * travelers
        elif scope in {"group", "total"}:
            group_value = value
        elif scope == "per_night" and nights is not None and nights > 0:
            group_value = value * nights
        else:
            continue
        options[category].append((group_value, item.get("source_url")))
    totals = {}
    sources = {}
    for category, rows in options.items():
        cheapest_amount, cheapest_source = min(rows, key=lambda row: row[0])
        totals[category] = cheapest_amount
        sources[category] = [cheapest_source]
    missing = [category for category in REQUIRED if category not in totals]
    complete = not missing
    actual = sum(totals.values(), Decimal("0")) if totals else None
    remaining = None
    if complete and budget is not None:
        remaining = Decimal(str(budget)) - actual
    return {
        "currency": currency.upper(), "travelers": travelers, "nights": nights,
        "categories": {key: float(value) for key, value in totals.items()},
        "missing_categories": missing, "complete": complete,
        "estimated_total": float(actual) if actual is not None else None,
        "remaining_buffer": float(remaining) if remaining is not None else None,
        "over_budget": bool(remaining is not None and remaining < 0),
        "budget": float(Decimal(str(budget))) if budget is not None else None,
        "sources": sources,
    }


def extract_sourced_cost_items(*payloads: object) -> list[dict]:
    """Find only explicitly structured, source-attributed cost rows in nested provider data."""
    found: list[dict] = []
    seen: set[tuple] = set()
    stack = list(payloads)
    required = {"category", "amount", "scope", "source_url", "evidence_snippet"}
    while stack:
        value = stack.pop()
        if isinstance(value, dict):
            if required.issubset(value) and value.get("category") in REQUIRED:
                row = {
                    "category": value.get("category"),
                    "amount": value.get("amount"),
                    "scope": value.get("scope"),
                    "currency": value.get("currency", "INR"),
                    "source_url": value.get("source_url"),
                    "evidence_snippet": value.get("evidence_snippet"),
                }
                identity = tuple(str(row.get(key)) for key in (
                    "category", "amount", "scope", "currency", "source_url", "evidence_snippet"
                ))
                if identity not in seen:
                    seen.add(identity)
                    found.append(row)
                continue
            stack.extend(
                child for key, child in value.items()
                if key not in {"rejected_items", "search_diagnostics", "diagnostics", "extraction_errors"}
            )
        elif isinstance(value, (list, tuple)):
            stack.extend(value)
    return found
