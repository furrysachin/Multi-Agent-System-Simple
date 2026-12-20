"""Deterministic budget arithmetic and conservative provider-cost extraction.

Only explicit numeric quote fields are accepted. Alternative offers are reduced to
the cheapest displayed option per category so alternatives are never summed together.
"""
from collections import defaultdict
from typing import Any
import math

from travel_planner.schemas import BudgetSummary, CostLine

CURRENCY_SYMBOLS = {"₹": "INR", "$": "USD", "€": "EUR", "¥": "JPY"}


def normalize_currency(value: Any) -> str:
    raw = str(value or "INR").strip().upper()
    return CURRENCY_SYMBOLS.get(raw, raw)


REQUIRED_CATEGORIES = (
    "outbound_transport", "return_transport", "stay", "food",
    "local_transport", "activities",
)


def _positive_number(value: Any) -> float | None:
    if isinstance(value, bool):
        return None
    try:
        amount = float(value)
    except (TypeError, ValueError):
        return None
    return amount if amount >= 0 and math.isfinite(amount) else None


def _best_bus_line(payload: dict, category: str) -> CostLine | None:
    if not isinstance(payload, dict) or payload.get("status") != "bus_results":
        return None
    candidates = []
    for bus in payload.get("buses") or []:
        if not isinstance(bus, dict):
            continue
        amount = _positive_number(bus.get("fare_inr"))
        if amount is None:
            continue
        candidates.append((amount, bus))
    if not candidates:
        return None
    amount, bus = min(candidates, key=lambda item: item[0])
    route = " → ".join(
        str(value) for value in (payload.get("origin"), payload.get("destination")) if value
    ) or "Bus route"
    return CostLine(
        category=category,
        description=f"Lowest listed BusPlease fare for {route} ({bus.get('operator') or 'operator not supplied'}); per traveller",
        amount=amount,
        currency="INR",
        scope="per_person",
        evidence="provider_quote",
        source_url=bus.get("book_url") if isinstance(bus.get("book_url"), str) else payload.get("search_url"),
        provider="BusPlease",
        retrieved_at=payload.get("retrieved_at"),
    )


def _best_hotel_line(payload: dict) -> CostLine | None:
    """Use only explicitly total-stay amounts; never reinterpret nightly rates as trip totals."""
    if not isinstance(payload, dict) or payload.get("status") != "public_hotel_results":
        return None
    candidates = []
    for hotel in payload.get("hotels") or []:
        if not isinstance(hotel, dict):
            continue
        raw = hotel.get("total_price", hotel.get("total_amount"))
        currency = "INR"
        if isinstance(raw, dict):
            currency = str(raw.get("currency") or payload.get("currency") or "INR").upper()
            raw = raw.get("amount", raw.get("value"))
        amount = _positive_number(raw)
        if amount is not None:
            candidates.append((amount, currency, hotel))
    if not candidates:
        return None
    amount, currency, hotel = min(candidates, key=lambda item: item[0])
    name = hotel.get("name") or hotel.get("hotel_name") or "Hotel option"
    url = hotel.get("booking_url") or hotel.get("url")
    return CostLine(
        category="stay",
        description=f"Lowest explicitly returned total-stay offer: {name}",
        amount=amount,
        currency=currency,
        scope="group",
        evidence="provider_quote",
        source_url=url if isinstance(url, str) else None,
        provider="API.SH Skyscanner Hotels",
        retrieved_at=payload.get("retrieved_at"),
    )


def _best_public_flight_line(payload: dict) -> CostLine | None:
    """Retain the lowest displayed flight itinerary without guessing fare scope."""
    if not isinstance(payload, dict) or payload.get("status") != "public_fare_results":
        return None
    candidates = []
    for itinerary in payload.get("flights") or []:
        if not isinstance(itinerary, dict):
            continue
        amount = _positive_number(itinerary.get("price"))
        if amount is None:
            continue
        offers = itinerary.get("offers") or []
        source_url = next(
            (offer.get("url") for offer in offers
             if isinstance(offer, dict) and isinstance(offer.get("url"), str)),
            None,
        ) if isinstance(offers, list) else None
        candidates.append((amount, itinerary, source_url))
    if not candidates:
        return None
    amount, itinerary, source_url = min(candidates, key=lambda item: item[0])
    return CostLine(
        category="round_trip_transport" if payload.get("return_date") else "outbound_transport",
        description=(
            "Lowest displayed Skyscanner itinerary; returned price scope is not "
            "assumed to be per-person or group total"
        ),
        amount=amount,
        currency=str(payload.get("currency") or "INR").upper(),
        scope="unknown",
        evidence="provider_quote",
        source_url=source_url,
        provider="API.SH Skyscanner Flights",
        retrieved_at=payload.get("retrieved_at"),
    )


def extract_provider_cost_lines(provider_context: dict[str, Any] | None) -> list[CostLine]:
    """Extract conservative, non-duplicated costs from supported structured provider fields."""
    context = provider_context if isinstance(provider_context, dict) else {}
    lines: list[CostLine] = []
    for key, category in (
        ("busplease_buses", "outbound_transport"),
        ("busplease_return_buses", "return_transport"),
    ):
        line = _best_bus_line(context.get(key), category)
        if line:
            lines.append(line)
    flight_line = _best_public_flight_line(context.get("public_flight_fares"))
    if flight_line:
        lines.append(flight_line)
    hotel_line = _best_hotel_line(context.get("public_hotel_offers"))
    if hotel_line:
        lines.append(hotel_line)
    return lines


def summarize_budget(
    items: list[CostLine],
    travelers: int,
    currency: str,
    total_budget: float | None = None,
) -> BudgetSummary:
    if travelers < 1:
        raise ValueError("travelers must be at least one")
    currency = normalize_currency(currency)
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
    missing = sorted((set(REQUIRED_CATEGORIES) - set(totals)) | unknown)
    complete = not missing
    remaining = round(total_budget - known_total, 2) if total_budget is not None and complete else None
    return BudgetSummary(
        currency=normalize_currency(currency),
        group_total=round(known_total, 2) if totals else None,
        per_person=round(known_total / travelers, 2) if totals else None,
        remaining=remaining,
        complete=complete,
        missing_categories=missing,
        items=items,
    )
