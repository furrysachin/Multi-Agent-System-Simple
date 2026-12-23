"""Deterministic budget arithmetic and provider-quote extraction.

Only explicit numeric provider prices are converted to cost lines. Price levels,
search snippets and model-generated estimates are never treated as quotes.
"""
from collections import defaultdict
import re
from typing import Any

from travel_planner.schemas import BudgetSummary, CostLine

REQUIRED_CATEGORIES = (
    "outbound_transport", "return_transport", "stay",
    "food", "local_transport", "activities",
)
_AMOUNT_RE = re.compile(r"(?<!\d)(\d[\d,]*(?:\.\d{1,2})?)")


def _amount_and_currency(value: Any, default_currency: str = "INR") -> tuple[float, str] | None:
    if isinstance(value, bool) or value is None:
        return None
    currency = default_currency.upper()
    if isinstance(value, dict):
        currency = str(value.get("currency") or currency).upper()
        for key in ("amount", "value", "raw", "total", "fare", "price"):
            if key in value:
                parsed = _amount_and_currency(value[key], currency)
                if parsed:
                    return parsed
        return None
    if isinstance(value, (int, float)):
        return (float(value), currency) if value >= 0 else None
    if isinstance(value, str):
        raw = value.strip()
        if "₹" in raw:
            currency = "INR"
        elif "$" in raw:
            currency = "USD"
        elif "€" in raw:
            currency = "EUR"
        else:
            code = re.search(r"\b(INR|USD|EUR|GBP|JPY)\b", raw, re.I)
            if code:
                currency = code.group(1).upper()
        match = _AMOUNT_RE.search(raw)
        if match:
            try:
                return float(match.group(1).replace(",", "")), currency
            except ValueError:
                return None
    return None


def _source_url(record: dict) -> str | None:
    for key in ("book_url", "booking_url", "deep_link", "url", "link", "website"):
        value = record.get(key)
        if isinstance(value, str) and value.startswith(("https://", "http://")):
            return value
    return None


def _append_cost(
    output: list[CostLine],
    record: Any,
    *,
    category: str,
    description: str,
    price_keys: tuple[str, ...],
    scope: str,
) -> None:
    if not isinstance(record, dict):
        return
    for key in price_keys:
        if key not in record:
            continue
        default_currency = str(record.get("currency") or record.get("currency_code") or "INR")
        parsed = _amount_and_currency(record[key], default_currency)
        if not parsed:
            continue
        amount, currency = parsed
        output.append(CostLine(
            category=category,
            description=description,
            amount=amount,
            currency=currency,
            scope=scope,
            evidence="provider_quote",
            source_url=_source_url(record),
        ))
        return


def extract_provider_cost_lines(provider_context: dict[str, Any]) -> list[CostLine]:
    """Extract numeric, source-backed flight, bus, train and date-specific hotel provider prices."""
    costs: list[CostLine] = []
    # A one-way flight offer can be counted as an outbound group quote because
    # the provider request includes the requested adult count. Round-trip offers
    # are intentionally excluded: their total cannot safely be split by leg.
    flights = provider_context.get("public_flight_fares") or {}
    if flights.get("status") == "public_fare_results" and not flights.get("return_date"):
        for offer in flights.get("flights") or []:
            if not isinstance(offer, dict):
                continue
            _append_cost(
                costs, offer, category="outbound_transport",
                description=f"One-way flight offer — {offer.get('airline') or offer.get('carrier') or 'Skyscanner'}",
                price_keys=("total_price", "price", "amount"),
                scope="group",
            )

    for payload_key, category in (
        ("busplease_buses", "outbound_transport"),
        ("busplease_return_buses", "return_transport"),
    ):
        payload = provider_context.get(payload_key) or {}
        if payload.get("status") != "bus_results":
            continue
        for bus in payload.get("buses") or []:
            if not isinstance(bus, dict):
                continue
            _append_cost(
                costs, bus, category=category,
                description=f"Bus fare — {bus.get('operator') or 'BusPlease operator'}",
                price_keys=("fare_inr", "fare", "price"),
                scope="per_person",
            )

    for payload_key, category in (
        ("indian_trains", "outbound_transport"),
        ("indian_return_trains", "return_transport"),
    ):
        payload = provider_context.get(payload_key) or {}
        if payload.get("status") != "schedule_results":
            continue
        for train in payload.get("trains") or []:
            if not isinstance(train, dict):
                continue
            _append_cost(
                costs, train, category=category,
                description=f"Train fare — {train.get('name') or train.get('train_name') or 'Indian Railways'}",
                price_keys=("fare_inr", "fare", "ticket_fare", "price"),
                scope="per_person",
            )

    hotels = provider_context.get("public_hotel_offers") or {}
    if hotels.get("status") == "public_hotel_results":
        for hotel in hotels.get("hotels") or []:
            if not isinstance(hotel, dict):
                continue
            # The API request explicitly asks for total-stay pricing. Never
            # multiply nightly prices or infer missing occupancy.
            _append_cost(
                costs, hotel, category="stay",
                description=f"Hotel total — {hotel.get('name') or hotel.get('title') or 'Provider listing'}",
                price_keys=("total_price", "total", "price", "lowest_price"),
                scope="group",
            )

    booking_hotels = provider_context.get("booking_rapidapi_hotels") or {}
    if booking_hotels.get("status") == "booking_hotel_results":
        # Booking RapidAPI is queried with explicit dates, adults, room count and
        # INR. Its normalized total_price is a group total for that exact request.
        for hotel in booking_hotels.get("hotels") or []:
            if not isinstance(hotel, dict):
                continue
            _append_cost(
                costs, hotel, category="stay",
                description=f"Booking.com hotel total — {hotel.get('name') or 'Provider listing'}",
                price_keys=("total_price",),
                scope="group",
            )
    # Provider offers are alternatives, not additive expenses. Keep the
    # cheapest numeric quote per category instead of summing every option.
    best_by_category: dict[str, CostLine] = {}
    for item in costs:
        current = best_by_category.get(item.category)
        if current is None or (item.amount is not None and item.amount < (current.amount or float("inf"))):
            best_by_category[item.category] = item
    return list(best_by_category.values())


def summarize_budget(
    items: list[CostLine],
    travelers: int,
    currency: str,
    total_budget: float | None = None,
) -> BudgetSummary:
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
    missing = sorted(set(REQUIRED_CATEGORIES) - set(totals) | unknown)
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
