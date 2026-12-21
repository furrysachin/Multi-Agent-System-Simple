"""Deterministic budget arithmetic. Never ask an LLM to do money calculations."""
from collections import defaultdict
from travel_planner.schemas import BudgetSummary, CostLine

REQUIRED_CATEGORIES = ("outbound_transport", "return_transport", "stay", "food", "local_transport", "activities")
_ENVELOPE_WEIGHTS = (
    ("Transport (round trip)", 0.28),
    ("Accommodation", 0.32),
    ("Food", 0.18),
    ("Local transport", 0.12),
    ("Activities", 0.06),
    ("Emergency buffer", 0.04),
)


def planning_envelopes(total_budget: float, currency: str = "INR") -> dict[str, float]:
    """Split a group budget into adjustable planning targets, never provider quotes."""
    if total_budget <= 0:
        raise ValueError("total_budget must be positive")
    if not currency or not currency.strip():
        raise ValueError("currency is required")
    remaining = round(float(total_budget), 2)
    result = {}
    for index, (label, weight) in enumerate(_ENVELOPE_WEIGHTS):
        amount = remaining if index == len(_ENVELOPE_WEIGHTS) - 1 else round(float(total_budget) * weight, 2)
        result[label] = amount
        remaining = round(remaining - amount, 2)
    return result


def summarize_budget(items: list[CostLine], travelers: int, currency: str, total_budget: float | None = None,
                    return_required: bool = True) -> BudgetSummary:
    if travelers < 1:
        raise ValueError("travelers must be at least one")
    totals: dict[str, float] = defaultdict(float)
    unknown: set[str] = set()
    for item in items:
        if item.currency.upper() != currency.upper():
            unknown.add(item.category)
            continue
        if item.amount is None or item.amount < 0 or item.scope == "unknown":
            unknown.add(item.category)
            continue
        group_amount = item.amount * travelers if item.scope == "per_person" else item.amount
        totals[item.category] += group_amount
    known_total = sum(totals.values())
    covered = set(totals)
    if "round_trip_transport" in covered:
        covered.update({"outbound_transport", "return_transport"})
    required = set(REQUIRED_CATEGORIES)
    if not return_required:
        required.discard("return_transport")
    missing = sorted(required - covered | unknown)
    complete = not missing
    remaining = round(total_budget - known_total, 2) if total_budget is not None and complete else None
    return BudgetSummary(
        currency=currency.upper(),
        group_total=round(known_total, 2) if totals else None,
        per_person=round(known_total / travelers, 2) if totals else None,
        remaining=remaining,
        complete=complete,
        missing_categories=missing,
        items=items,
    )


