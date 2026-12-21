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
    flight_results: dict | None = None,
    return_date: str | None = None,
    return_required: bool = True,
) -> BudgetSummary:
    """Reconcile one selected transport plan plus exact-date accommodation costs."""
    items: list[CostLine] = []
    flight_payload = flight_results if isinstance(flight_results, dict) else {}
    bus_out_payload = provider_context.get("busplease_buses") or {}
    bus_return_payload = provider_context.get("busplease_return_buses") or {}
    train_out_payload = provider_context.get("indian_trains") or {}
    train_return_payload = provider_context.get("indian_return_trains") or {}
    return_required = bool(
        return_required or return_date or flight_payload.get("return_date")
        or bus_return_payload.get("status") == "bus_results"
        or train_return_payload.get("status") == "schedule_results"
    )

    round_trip_candidates: list[tuple[float, CostLine]] = []
    leg_candidates: dict[str, list[tuple[float, CostLine]]] = {
        "outbound_transport": [], "return_transport": [],
    }

    # Skyscanner itinerary prices apply to the requested adult count and include
    # both legs for a return search; never add separate per-leg amounts to it.
    if (
        flight_payload.get("status") == "public_fare_results"
        and flight_payload.get("adults") == travelers
        and flight_payload.get("requested_adults", travelers) == travelers
    ):
        itineraries = flight_payload.get("flights") or flight_payload.get("itineraries") or []
        for itinerary in itineraries:
            if not isinstance(itinerary, dict):
                continue
            legs = itinerary.get("legs") or []
            is_round_trip = bool(return_required)
            if is_round_trip and len(legs) < 2:
                continue
            amount = _provider_amount(itinerary.get("price"))
            offers = itinerary.get("offers") or []
            if amount is None:
                offer_prices = [
                    _provider_amount(offer.get("price")) for offer in offers
                    if isinstance(offer, dict)
                ]
                offer_prices = [value for value in offer_prices if value is not None]
                amount = min(offer_prices) if offer_prices else None
            if amount is None:
                continue
            source_url = next((
                offer.get("url") for offer in offers
                if isinstance(offer, dict)
                and _provider_amount(offer.get("price")) == amount
                and isinstance(offer.get("url"), str)
                and offer.get("url").startswith("https://")
            ), None)
            line = CostLine(
                category="round_trip_transport" if is_round_trip else "outbound_transport",
                description=(
                    f"Skyscanner {flight_payload.get('origin')} to {flight_payload.get('destination')}; "
                    f"{flight_payload.get('departure_date')}"
                    + (f" to {flight_payload.get('return_date')}" if is_round_trip else "")
                    + "; provider itinerary total for requested adult count"
                ),
                amount=amount,
                currency=str(flight_payload.get("currency") or currency).upper(),
                scope="group",
                evidence="provider_quote",
                source_url=source_url,
            )
            if is_round_trip:
                round_trip_candidates.append((amount, line))
            else:
                leg_candidates["outbound_transport"].append((amount, line))

    def cheapest_bus(payload: dict) -> tuple[float, dict, str | None] | None:
        if payload.get("status") != "bus_results":
            return None
        fares = []
        for bus in payload.get("buses") or []:
            if not isinstance(bus, dict):
                continue
            amount = _provider_amount(bus.get("fare_inr") or bus.get("fare") or bus.get("price_per_seat"))
            if amount is None:
                continue
            url = bus.get("book_url") or bus.get("booking_url") or payload.get("search_url")
            fares.append((amount, bus, url if isinstance(url, str) and url.startswith("https://") else None))
        return min(fares, key=lambda row: row[0]) if fares else None

    bus_out = cheapest_bus(bus_out_payload)
    bus_return = cheapest_bus(bus_return_payload) if return_required else None
    if bus_out:
        amount, bus, url = bus_out
        leg_candidates["outbound_transport"].append((amount * travelers, CostLine(
            category="outbound_transport",
            description=f"BusPlease {bus.get('operator') or bus.get('name') or 'bus'}; lowest listed fare per seat",
            amount=amount, currency="INR", scope="per_person",
            evidence="provider_quote", source_url=url,
        )))
    if bus_return:
        amount, bus, url = bus_return
        leg_candidates["return_transport"].append((amount * travelers, CostLine(
            category="return_transport",
            description=f"BusPlease {bus.get('operator') or bus.get('name') or 'bus'}; lowest listed fare per seat",
            amount=amount, currency="INR", scope="per_person",
            evidence="provider_quote", source_url=url,
        )))
    if bus_out and bus_return:
        out_amount, out_bus, out_url = bus_out
        ret_amount, ret_bus, ret_url = bus_return
        round_trip_candidates.append(((out_amount + ret_amount) * travelers, CostLine(
            category="round_trip_transport",
            description=(
                f"BusPlease round trip; {out_bus.get('operator') or out_bus.get('name') or 'outbound bus'} "
                f"outbound INR {out_amount:,.0f} per person + "
                f"{ret_bus.get('operator') or ret_bus.get('name') or 'return bus'} "
                f"return INR {ret_amount:,.0f} per person"
            ),
            amount=(out_amount + ret_amount) * travelers,
            currency="INR", scope="group", evidence="provider_quote",
            source_url=out_url or ret_url,
        )))

    def cheapest_train(payload: dict) -> tuple[float, dict, str] | None:
        if payload.get("status") != "schedule_results":
            return None
        fares = []
        for train in payload.get("trains") or []:
            if not isinstance(train, dict) or train.get("runs_on_date") is False:
                continue
            for class_name, fare in (train.get("fares") or {}).items():
                if not isinstance(fare, dict):
                    continue
                amount = _provider_amount(fare.get("adult"))
                if amount is not None:
                    fares.append((amount, train, str(class_name)))
        return min(fares, key=lambda row: row[0]) if fares else None

    train_out = cheapest_train(train_out_payload)
    train_return = cheapest_train(train_return_payload) if return_required else None
    if train_out:
        amount, train, class_name = train_out
        leg_candidates["outbound_transport"].append((amount * travelers, CostLine(
            category="outbound_transport",
            description=f"Indian Railways {train.get('name') or train.get('number')}; {class_name} indicative adult fare",
            amount=amount, currency="INR", scope="per_person", evidence="provider_quote",
        )))
    if train_return:
        amount, train, class_name = train_return
        leg_candidates["return_transport"].append((amount * travelers, CostLine(
            category="return_transport",
            description=f"Indian Railways {train.get('name') or train.get('number')}; {class_name} indicative adult fare",
            amount=amount, currency="INR", scope="per_person", evidence="provider_quote",
        )))
    if train_out and train_return:
        out_amount, out_train, out_class = train_out
        ret_amount, ret_train, ret_class = train_return
        round_trip_candidates.append(((out_amount + ret_amount) * travelers, CostLine(
            category="round_trip_transport",
            description=(
                f"Indian Railways round trip; {out_train.get('name') or out_train.get('number')} "
                f"{out_class} outbound INR {out_amount:,.0f} per adult + "
                f"{ret_train.get('name') or ret_train.get('number')} "
                f"{ret_class} return INR {ret_amount:,.0f} per adult"
            ),
            amount=(out_amount + ret_amount) * travelers,
            currency="INR", scope="group", evidence="provider_quote",
        )))

    if round_trip_candidates:
        _, selected_transport = min(round_trip_candidates, key=lambda row: row[0])
        items.append(selected_transport)
    else:
        for category in ("outbound_transport", "return_transport"):
            if category == "return_transport" and not return_required:
                continue
            candidates = leg_candidates[category]
            if candidates:
                _, selected_leg = min(candidates, key=lambda row: row[0])
                items.append(selected_leg)

    # Exact-date hotel prices are group totals; base totals stay in the subtotal,
    # while unknown taxes prevent a false remaining-budget calculation.
    booking_payload = provider_context.get("bookingcom_hotels") or {}
    if booking_payload.get("status") == "hotel_results":
        priced_booking = []
        for hotel in booking_payload.get("hotels") or []:
            if not isinstance(hotel, dict) or hotel.get("room_rate_status") != "available":
                continue
            offer = hotel.get("best_room_offer") or {}
            amount = _provider_amount(offer.get("price"))
            if amount is None:
                continue
            url = hotel.get("url")
            priced_booking.append((
                amount, hotel,
                url if isinstance(url, str) and url.startswith("https://") else None,
                offer.get("tax_inclusive") is True,
            ))
        if priced_booking:
            tax_inclusive_offers = [row for row in priced_booking if row[3]]
            # Prefer a tax-inclusive exact-date total whenever one exists.
            # Use a pre-tax total only when no inclusive quote was returned.
            candidates = tax_inclusive_offers or priced_booking
            amount, hotel, source_url, _ = min(candidates, key=lambda row: row[0])
            offer = hotel.get("best_room_offer") or {}
            tax_inclusive = offer.get("tax_inclusive") is True
            currency_code = str(offer.get("currency") or booking_payload.get("currency") or "INR").upper()
            items.append(CostLine(
                category="stay",
                description=(
                    f"{hotel.get('name') or 'Booking.com hotel'}; {booking_payload.get('check_in')} to "
                    f"{booking_payload.get('check_out')}; {offer.get('room_name') or 'room'}; "
                    + ("tax-inclusive exact-date total stay rate" if tax_inclusive else "exact-date total stay price before taxes/fees")
                ),
                amount=amount, currency=currency_code, scope="group",
                evidence="provider_quote", source_url=source_url,
            ))
            if not tax_inclusive:
                items.append(CostLine(
                    category="taxes_and_fees",
                    description="Additional hotel taxes and fees are not included in the selected base total",
                    amount=None, currency=currency_code, scope="unknown",
                    evidence="unknown", source_url=source_url,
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
            hotel_currency = str(hotels_payload.get("currency") or "INR").upper()
            tax_inclusive = hotel.get("price_with_taxes") is not None
            items.append(CostLine(
                category="stay",
                description=(
                    f"{hotel.get('name') or 'Provider hotel'}; {hotels_payload.get('check_in')} to "
                    f"{hotels_payload.get('check_out')}; "
                    + ("tax-inclusive provider total stay price" if tax_inclusive else "provider total stay price before taxes/fees")
                ),
                amount=amount, currency=hotel_currency,
                scope="group", evidence="provider_quote", source_url=source_url,
            ))
            if not tax_inclusive:
                items.append(CostLine(
                    category="taxes_and_fees",
                    description="Additional hotel taxes and fees are outside the returned base total",
                    amount=None, currency=hotel_currency, scope="unknown",
                    evidence="unknown", source_url=source_url,
                ))

    return summarize_budget(
        items, travelers=travelers, currency=currency, total_budget=total_budget,
        return_required=return_required,
    )
