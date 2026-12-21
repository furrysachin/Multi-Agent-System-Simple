"""Deterministic budget arithmetic. Never ask an LLM to do money calculations."""
from collections import defaultdict
import re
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


def summarize_budget(items: list[CostLine], travelers: int, currency: str, total_budget: float | None = None) -> BudgetSummary:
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



def _provider_amount(value):
    """Parse a provider-returned amount; never infer a missing currency."""
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return float(value)
    if isinstance(value, str):
        match = re.search(r"\d[\d,]*(?:\.\d{1,2})?", value)
        if match:
            try:
                return float(match.group(0).replace(",", ""))
            except ValueError:
                return None
    if isinstance(value, dict):
        return _provider_amount(value.get("amount") or value.get("value") or value.get("total"))
    return None


def reconcile_provider_costs(
    provider_context: dict,
    travelers: int,
    currency: str,
    total_budget: float | None = None,
) -> BudgetSummary:
    """Calculate only sourced date-matched hotel totals and provider-listed per-seat bus fares.

    Food, local transport and activities remain missing until comparable numeric
    provider data exists. A partial subtotal is not a complete trip budget.
    """
    items: list[CostLine] = []
    booking_payload = provider_context.get("bookingcom_hotels") or {}
    if booking_payload.get("status") == "hotel_results":
        priced_booking = []
        for hotel in booking_payload.get("hotels") or []:
            if not isinstance(hotel, dict) or hotel.get("room_rate_status") != "available":
                continue
            offer = hotel.get("best_room_offer") or {}
            if offer.get("tax_inclusive") is not True:
                continue
            amount = _provider_amount(offer.get("price"))
            if amount is None:
                continue
            url = hotel.get("url")
            priced_booking.append((amount, hotel, url if isinstance(url, str) and url.startswith("https://") else None))
        if priced_booking:
            amount, hotel, source_url = min(priced_booking, key=lambda row: row[0])
            offer = hotel.get("best_room_offer") or {}
            items.append(CostLine(
                category="stay",
                description=f"{hotel.get('name') or 'Booking.com hotel'}; {booking_payload.get('check_in')} to {booking_payload.get('check_out')}; {offer.get('room_name') or 'room'}; tax-inclusive exact-date room rate",
                amount=amount,
                currency=str(offer.get("currency") or booking_payload.get("currency") or "INR").upper(),
                scope="group",
                evidence="provider_quote",
                source_url=source_url,
            ))

    hotels_payload = provider_context.get("public_hotel_offers") or {}
    if not any(item.category == "stay" for item in items) and hotels_payload.get("status") == "public_hotel_results":
        priced = []
        for hotel in hotels_payload.get("hotels") or []:
            if not isinstance(hotel, dict):
                continue
            amount = _provider_amount(hotel.get("price_with_taxes") or hotel.get("total_price"))
            if amount is None and hotel.get("price_type") == "total":
                amount = _provider_amount(hotel.get("price"))
            if amount is None:
                continue
            offers = hotel.get("offers") or []
            source_url = next((
                offer.get("url") for offer in offers
                if isinstance(offer, dict) and isinstance(offer.get("url"), str)
                and offer.get("url").startswith("https://")
            ), None) if isinstance(offers, list) else None
            priced.append((amount, hotel, source_url))
        if priced:
            amount, hotel, source_url = min(priced, key=lambda row: row[0])
            items.append(CostLine(
                category="stay",
                description=f"{hotel.get('name') or 'Provider hotel'}; {hotels_payload.get('check_in')} to {hotels_payload.get('check_out')}; tax-inclusive total where returned",
                amount=amount,
                currency=str(hotels_payload.get("currency") or "INR").upper(),
                scope="group",
                evidence="provider_quote",
                source_url=source_url,
            ))

    for key, category, label in (
        ("busplease_buses", "outbound_transport", "Outbound BusPlease fare"),
        ("busplease_return_buses", "return_transport", "Return BusPlease fare"),
    ):
        payload = provider_context.get(key) or {}
        if payload.get("status") != "bus_results":
            continue
        fares = []
        for bus in payload.get("buses") or []:
            if not isinstance(bus, dict):
                continue
            amount = _provider_amount(bus.get("fare_inr") or bus.get("fare") or bus.get("price_per_seat"))
            if amount is None:
                continue
            url = bus.get("book_url") or bus.get("booking_url") or payload.get("search_url")
            fares.append((amount, bus, url if isinstance(url, str) and url.startswith("https://") else None))
        if fares:
            amount, bus, source_url = min(fares, key=lambda row: row[0])
            items.append(CostLine(
                category=category,
                description=f"{label}: {bus.get('operator') or bus.get('name') or 'provider bus'}; lowest listed fare per seat",
                amount=amount,
                currency="INR",
                scope="per_person",
                evidence="provider_quote",
                source_url=source_url,
            ))
    return summarize_budget(items, travelers=travelers, currency=currency, total_budget=total_budget)
