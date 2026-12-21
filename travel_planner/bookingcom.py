"""Booking.com date-specific read-only hotel and room-rate adapter via API.SH.

The search returns hotel identity, photos, coordinates and Booking.com links.
A bounded set of room-rate lookups then checks the exact requested dates, guest
count, availability, taxes, cancellation terms and meal plan. No booking occurs.
"""
from __future__ import annotations

import os
from datetime import datetime, timezone
from typing import Any

import requests

BASE_URL = "https://api.api.sh"
TIMEOUT = (4, 18)
USER_AGENT = os.getenv("TRAVEL_ASSISTANT_USER_AGENT", "AgenticTravelPlanner/1.0")


def _request(path: str, params: dict[str, Any]) -> dict[str, Any]:
    api_key = os.getenv("APISH_API_KEY")
    if not api_key:
        raise RuntimeError("APISH_API_KEY is not configured.")
    response = requests.get(
        f"{BASE_URL}{path}",
        params=params,
        headers={"x-api-key": api_key, "Accept": "application/json", "User-Agent": USER_AGENT},
        timeout=TIMEOUT,
    )
    response.raise_for_status()
    payload = response.json()
    if not isinstance(payload, dict):
        raise ValueError("Booking.com provider returned an unexpected response.")
    return payload


def _number(value: Any) -> float | None:
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return float(value)
    if isinstance(value, str):
        cleaned = "".join(char for char in value if char.isdigit() or char in ".,")
        cleaned = cleaned.replace(",", "")
        try:
            return float(cleaned) if cleaned else None
        except ValueError:
            return None
    if isinstance(value, dict):
        for key in ("amount", "value", "total", "price"):
            amount = _number(value.get(key))
            if amount is not None:
                return amount
    return None


def _best_room_offer(room_payload: dict[str, Any], adults: int) -> dict[str, Any] | None:
    candidates = []
    for room in room_payload.get("rooms") or []:
        if not isinstance(room, dict):
            continue
        for offer in room.get("offers") or []:
            if not isinstance(offer, dict):
                continue
            max_persons = offer.get("max_persons")
            if isinstance(max_persons, (int, float)) and max_persons < adults:
                continue
            if offer.get("can_fit_all_guests") is False:
                continue
            total_with_taxes = offer.get("total_with_taxes")
            amount = _number(total_with_taxes)
            tax_inclusive = amount is not None
            if amount is None:
                # Keep the base amount, but never label it tax-inclusive.
                amount = _number(offer.get("price"))
            if amount is None:
                continue
            candidates.append((amount, room, offer, tax_inclusive))
    if not candidates:
        return None
    amount, room, offer, tax_inclusive = min(candidates, key=lambda row: row[0])
    return {
        "room_name": room.get("name") or room.get("room_name"),
        "room_id": room.get("room_id"),
        "price": amount,
        "currency": offer.get("currency") or room_payload.get("currency") or "INR",
        "price_text": offer.get("price_text"),
        "price_per_night_text": offer.get("price_per_night_text"),
        "total_with_taxes": offer.get("total_with_taxes"),
        "excluded_charges": offer.get("excluded_charges") or [],
        "included_charges": offer.get("included_charges") or [],
        "tax_inclusive": tax_inclusive,
        "cancellation_type": offer.get("cancellation_type"),
        "free_cancellation": offer.get("free_cancellation"),
        "meal_plan": offer.get("meal_plan"),
        "max_persons": offer.get("max_persons"),
        "block_id": offer.get("block_id"),
        "has_inventory": room.get("has_inventory"),
    }


def search_bookingcom_hotels(
    destination: str,
    checkin: str | None,
    checkout: str | None,
    adults: int = 2,
    rooms: int = 1,
    currency: str = "INR",
    limit: int = 12,
    room_rate_limit: int = 4,
    latitude: float | None = None,
    longitude: float | None = None,
    radius: float = 15,
) -> dict[str, Any]:
    """Search hotels and verify exact-date room rates for a bounded shortlist."""
    if not (destination and checkin and checkout):
        return {"status": "not_requested", "provider": "Booking.com via API.SH"}
    if not os.getenv("APISH_API_KEY"):
        return {"status": "not_configured", "provider": "Booking.com via API.SH"}
    try:
        search_params: dict[str, Any] = {
            "adults": max(1, min(int(adults), 20)),
            "rooms": max(1, min(int(rooms), 10)),
            "currency": currency.upper(),
            "sort": "price",
            "limit": max(1, min(int(limit), 25)),
            "fresh": 1,
            "raw": 0,
        }
        if latitude is not None and longitude is not None:
            search_params.update({"latitude": float(latitude), "longitude": float(longitude), "radius": max(1, min(float(radius), 100))})
        else:
            search_params["q"] = destination
        search = _request("/booking/v1/search", search_params)
        hotels = [dict(hotel) for hotel in (search.get("hotels") or []) if isinstance(hotel, dict)]
        calls = [{"endpoint": "/booking/v1/search", "credits_used": search.get("credits_used"), "cached": search.get("cached")}]
        enriched = 0
        for hotel in hotels[:max(0, min(room_rate_limit, 6))]:
            hotel_url = hotel.get("url")
            if not isinstance(hotel_url, str) or not hotel_url.startswith("https://www.booking.com/"):
                hotel["room_rate_status"] = "no_booking_url"
                continue
            try:
                rates = _request("/booking/v1/hotel-rooms", {
                    "url": hotel_url,
                    "checkin": checkin,
                    "checkout": checkout,
                    "adults": max(1, min(int(adults), 20)),
                    "rooms": max(1, min(int(rooms), 10)),
                    "currency": currency.upper(),
                    "fresh": 1,
                    "raw": 0,
                })
                calls.append({
                    "endpoint": "/booking/v1/hotel-rooms",
                    "hotel": hotel.get("name"),
                    "credits_used": rates.get("credits_used"),
                    "cached": rates.get("cached"),
                })
                hotel["stay"] = rates.get("stay")
                hotel["room_rates"] = rates.get("rooms") or []
                hotel["best_room_offer"] = _best_room_offer(rates, adults) if rates.get("available") is True else None
                hotel["room_rate_status"] = "sold_out" if rates.get("available") is False else (
                    "available" if hotel["best_room_offer"] else "rate_not_confirmed"
                )
                hotel["room_rate_retrieved_at"] = rates.get("fetched_at") or rates.get("retrieved_at")
                if hotel["best_room_offer"]:
                    enriched += 1
            except (requests.RequestException, ValueError, TypeError) as exc:
                hotel["room_rate_status"] = "provider_error"
                hotel["room_rate_error"] = str(exc)[:160]
        credit_values = [call["credits_used"] for call in calls if isinstance(call.get("credits_used"), (int, float))]
        return {
            "status": "hotel_results" if hotels else "no_hotels_found",
            "provider": "Booking.com via API.SH",
            "destination": destination,
            "check_in": checkin,
            "check_out": checkout,
            "adults": adults,
            "rooms_requested": rooms,
            "currency": currency.upper(),
            "hotels": hotels,
            "count": search.get("count") or len(hotels),
            "total_results": search.get("total_results"),
            "cached": search.get("cached"),
            "source_fetched_at": search.get("fetched_at"),
            "retrieved_at": datetime.now(timezone.utc).isoformat(),
            "api_calls": len(calls),
            "credits_used": sum(credit_values) if credit_values else None,
            "calls": calls,
            "room_rates_enriched": enriched,
            "note": "Booking.com room availability and rates were queried for the exact dates, guests and rooms. Only offers with a returned total are priced; availability and rates can change. No booking or payment is performed.",
        }
    except (requests.RequestException, ValueError, TypeError, RuntimeError) as exc:
        return {
            "status": "provider_error",
            "provider": "Booking.com via API.SH",
            "destination": destination,
            "check_in": checkin,
            "check_out": checkout,
            "reason": str(exc)[:240],
        }



def search_bookingcom_attractions(destination: str, limit: int = 20) -> dict[str, Any]:
    """Return public Booking.com tour/ticket listings, photos and listed prices."""
    if not destination:
        return {"status": "not_requested", "provider": "Booking.com via API.SH"}
    if not os.getenv("APISH_API_KEY"):
        return {"status": "not_configured", "provider": "Booking.com via API.SH"}
    try:
        data = _request("/booking/v1/attractions", {
            "q": destination,
            "sort": "lowest_price",
            "limit": max(1, min(int(limit), 50)),
            "fresh": 1,
            "raw": 0,
        })
        places = []
        for item in data.get("items") or []:
            if not isinstance(item, dict):
                continue
            name = item.get("name")
            if not isinstance(name, str) or not name.strip():
                continue
            url = item.get("url")
            image = item.get("image")
            places.append({
                "name": name.strip(),
                "description": item.get("short_description") or item.get("description"),
                "url": url if isinstance(url, str) and url.startswith("https://") else None,
                "city": item.get("city") or destination,
                "rating": item.get("rating"),
                "reviews": item.get("review_count"),
                "price": _number(item.get("price")),
                "currency": item.get("currency"),
                "duration": item.get("duration"),
                "free_cancellation": item.get("free_cancellation"),
                "image_url": image if isinstance(image, str) and image.startswith(("https://", "http://")) else None,
                "labels": item.get("labels") or [],
                "offer_count": item.get("offer_count"),
                "source": "Booking.com via API.SH",
            })
        return {
            "status": "place_results" if places else "no_places_found",
            "provider": "Booking.com via API.SH",
            "destination": destination,
            "places": places,
            "total": data.get("total"),
            "cached": data.get("cached"),
            "credits_used": data.get("credits_used"),
            "source_fetched_at": data.get("fetched_at"),
            "note": "Ticket and tour prices are public listing prices, not date/slot-specific availability or a booking confirmation. Check the provider page for the selected date.",
        }
    except (requests.RequestException, ValueError, TypeError, RuntimeError) as exc:
        return {
            "status": "provider_error",
            "provider": "Booking.com via API.SH",
            "destination": destination,
            "reason": str(exc)[:240],
        }
