"""Transparent trip-budget calculations; unavailable source prices remain None."""
from __future__ import annotations

from math import isfinite


def _price(value: float | int | None, label: str) -> float | None:
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{label} must be a number or None")
    amount = float(value)
    if not isfinite(amount) or amount < 0:
        raise ValueError(f"{label} must be finite and non-negative")
    return amount


def calculate_budget(
    *,
    days: int,
    travelers: int,
    rooms: int,
    outbound_fare: float | None,
    return_fare: float | None,
    room_night_price: float | None,
    food_per_person_day: int = 900,
    local_per_day: int = 800,
    sightseeing_per_person_day: int = 300,
    buffer_percent: int = 10,
) -> dict:
    """Fares are per-person; hotel rate is per room per night."""
    if isinstance(days, bool) or not isinstance(days, int) or not 1 <= days <= 14:
        raise ValueError("days must be between 1 and 14")
    if isinstance(travelers, bool) or not isinstance(travelers, int) or not 1 <= travelers <= 6:
        raise ValueError("travelers must be between 1 and 6")
    if isinstance(rooms, bool) or not isinstance(rooms, int) or not 1 <= rooms <= 4:
        raise ValueError("rooms must be between 1 and 4")
    if isinstance(buffer_percent, bool) or not isinstance(buffer_percent, int) or not 0 <= buffer_percent <= 100:
        raise ValueError("buffer_percent must be between 0 and 100")

    outbound = _price(outbound_fare, "outbound_fare")
    returning = _price(return_fare, "return_fare")
    room_rate = _price(room_night_price, "room_night_price")
    nights = max(days - 1, 0)
    items = {
        "Jaane ka ticket": None if outbound is None else outbound * travelers,
        "Wapsi ka ticket": None if returning is None else returning * travelers,
        f"Hotel ({nights} raat)": 0 if nights == 0 else (
            None if room_rate is None else room_rate * nights * rooms
        ),
        "Food": food_per_person_day * days * travelers,
        "Local": local_per_day * days,
        "Ghoomna": sightseeing_per_person_day * days * travelers,
    }
    missing = [name for name, amount in items.items() if amount is None]
    known_subtotal = sum(amount for amount in items.values() if amount is not None)
    buffer = round(known_subtotal * buffer_percent / 100)
    return {
        "items": items,
        "buffer": buffer,
        "buffer_percent": buffer_percent,
        "known_subtotal": known_subtotal,
        "known_total": known_subtotal + buffer,
        "complete": not missing,
        "missing": missing,
        "nights": nights,
        "rooms": rooms,
        "travelers": travelers,
    }
