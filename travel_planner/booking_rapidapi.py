"""Booking.com RapidAPI adapter (third-party DataCrawler-style endpoint contract).

Only provider-returned listings and fields are exposed. Search availability is date/guest
specific; details/reviews are best-effort enrichments and never imply a reservation.
"""
from __future__ import annotations

import os
from datetime import date, datetime, timezone
from typing import Any
from urllib.parse import urlparse

import requests

from travel_planner.destinations import filter_destination_records

HOST = os.getenv("BOOKING_RAPIDAPI_HOST", "booking-com15.p.rapidapi.com")
BASE_URL = f"https://{HOST}"
TIMEOUT = (4, 20)


def _request(path: str, params: dict[str, Any]) -> dict[str, Any]:
    key = os.getenv("BOOKING_RAPIDAPI_KEY")
    if not key:
        raise RuntimeError("BOOKING_RAPIDAPI_KEY is not configured.")
    response = requests.get(
        BASE_URL + path,
        headers={"X-RapidAPI-Key": key, "X-RapidAPI-Host": HOST},
        params=params,
        timeout=TIMEOUT,
    )
    response.raise_for_status()
    payload = response.json()
    if not isinstance(payload, dict):
        raise ValueError("Booking RapidAPI returned an unexpected response.")
    if payload.get("status") is False:
        raise ValueError(str(payload.get("message") or payload.get("error") or "Provider rejected request")[:200])
    return payload


def _data(payload: dict[str, Any]) -> Any:
    return payload.get("data", payload)


def _safe_url(value: Any) -> str | None:
    if not isinstance(value, str):
        return None
    parsed = urlparse(value)
    return value if parsed.scheme in {"http", "https"} and parsed.netloc else None


def _hotel_rows(payload: dict[str, Any]) -> list[dict[str, Any]]:
    data = _data(payload)
    if isinstance(data, list):
        return [row for row in data if isinstance(row, dict)]
    if isinstance(data, dict):
        for key in ("hotels", "results", "property", "result"):
            rows = data.get(key)
            if isinstance(rows, list):
                return [row for row in rows if isinstance(row, dict)]
    return []


def _first_dict(*values: Any) -> dict[str, Any]:
    return next((value for value in values if isinstance(value, dict)), {})


def search_booking_rapidapi_hotels(
    destination: str,
    check_in: str | None,
    check_out: str | None,
    adults: int = 1,
    rooms: int = 1,
    limit: int = 8,
) -> dict[str, Any]:
    """Resolve destination, search date-priced hotels, then enrich a bounded set."""
    if not destination or not check_in or not check_out:
        return {"status": "not_requested", "provider": "Booking.com RapidAPI",
                "reason": "Destination, check-in and check-out dates are required."}
    try:
        arrival = date.fromisoformat(check_in)
        departure = date.fromisoformat(check_out)
        if departure <= arrival:
            return {"status": "invalid_dates", "provider": "Booking.com RapidAPI",
                    "reason": "Check-out must be after check-in."}
    except ValueError:
        return {"status": "invalid_dates", "provider": "Booking.com RapidAPI",
                "reason": "Dates must use YYYY-MM-DD."}
    if not os.getenv("BOOKING_RAPIDAPI_KEY"):
        return {"status": "not_configured", "provider": "Booking.com RapidAPI",
                "reason": "Set BOOKING_RAPIDAPI_KEY in .env to enable hotel search."}

    try:
        location_payload = _request("/api/v1/hotels/searchDestination", {"query": destination})
        locations = _data(location_payload)
        if not isinstance(locations, list):
            locations = []
        # Prefer city match and India when the requested destination explicitly names India.
        candidates = [row for row in locations if isinstance(row, dict) and row.get("dest_id") is not None]
        if destination.casefold().find("india") >= 0:
            india = [row for row in candidates if str(row.get("country", "")).casefold() in {"in", "india"}]
            candidates = india
        city = next((row for row in candidates if str(row.get("search_type", "")).casefold() == "city"), None)
        selected = city or (candidates[0] if candidates else None)
        if not selected:
            return {"status": "no_destination_match", "provider": "Booking.com RapidAPI",
                    "destination": destination, "locations": locations[:5]}

        adults = max(1, min(int(adults), 30))
        rooms = max(1, min(int(rooms), adults))
        search_payload = _request("/api/v1/hotels/searchHotels", {
            "dest_id": selected["dest_id"],
            "search_type": selected.get("search_type") or "city",
            "arrival_date": check_in,
            "departure_date": check_out,
            "adults": adults,
            "room_qty": rooms,
            "currency_code": "INR",
            "languagecode": "en-us",
            "page_number": 1,
        })
        rows = _hotel_rows(search_payload)
        matching_rows, rejected_destination_records = filter_destination_records(rows, destination)
        nights = (departure - arrival).days
        hotels: list[dict[str, Any]] = []
        for row in matching_rows[:max(1, min(limit, 12))]:
            prop = _first_dict(row.get("property"), row.get("hotel"), row)
            hotel_id = row.get("hotel_id") or row.get("id") or prop.get("hotel_id") or prop.get("id")
            price_data = _first_dict(row.get("priceBreakdown"), row.get("price_breakdown"))
            gross = _first_dict(price_data.get("grossPrice"), price_data.get("gross_price"))
            amount = gross.get("value") or row.get("min_total_price") or row.get("price")
            currency = gross.get("currency") or row.get("currency") or "INR"
            photo = row.get("photo_url") or row.get("image_url") or row.get("thumbnail")
            photos = row.get("photoUrls") or row.get("photos") or row.get("images") or []
            if not photo and isinstance(photos, list) and photos:
                first = photos[0]
                photo = first if isinstance(first, str) else (first.get("url") or first.get("url_max") if isinstance(first, dict) else None)
            rating = prop.get("reviewScore") or prop.get("review_score") or row.get("review_score")
            reviews = prop.get("reviewCount") or prop.get("review_count") or row.get("review_count")
            hotel = {
                "hotel_id": hotel_id,
                "name": prop.get("name") or prop.get("hotel_name") or row.get("hotel_name") or row.get("name"),
                "address": prop.get("address") or row.get("address"),
                "rating": rating,
                "rating_label": prop.get("reviewScoreWord") or row.get("reviewScoreWord"),
                "review_count": reviews,
                "stars": prop.get("propertyClass") or row.get("propertyClass"),
                "total_price": amount,
                "currency": currency,
                "price_per_night": round(float(amount) / nights, 2) if amount is not None and nights > 0 else None,
                "nights": nights,
                "image_url": _safe_url(photo),
                "booking_url": _safe_url(row.get("url") or row.get("hotel_url") or prop.get("url")),
                "raw_search": row,
            }
            if hotel_id is not None:
                try:
                    details_payload = _request("/api/v1/hotels/getHotelDetails", {
                        "hotel_id": hotel_id, "languagecode": "en-us",
                    })
                    details = _data(details_payload)
                    if isinstance(details, dict):
                        hotel["details"] = details
                        hotel["amenities"] = details.get("facilities") or details.get("amenities")
                        hotel["description"] = details.get("description")
                        detail_photos = details.get("photos") or details.get("photoUrls") or []
                        if not hotel["image_url"] and isinstance(detail_photos, list) and detail_photos:
                            first = detail_photos[0]
                            hotel["image_url"] = _safe_url(first if isinstance(first, str) else first.get("url") or first.get("url_max") if isinstance(first, dict) else None)
                        hotel["photo_gallery"] = [
                            _safe_url(p if isinstance(p, str) else p.get("url") or p.get("url_max") if isinstance(p, dict) else None)
                            for p in detail_photos
                        ]
                except (requests.RequestException, ValueError, KeyError):
                    hotel["details_status"] = "unavailable"
                try:
                    review_payload = _request("/api/v1/hotels/getHotelReviews", {
                        "hotel_id": hotel_id, "languagecode": "en-us", "page": 1,
                    })
                    hotel["reviews"] = _data(review_payload)
                except (requests.RequestException, ValueError, KeyError):
                    hotel["reviews_status"] = "unavailable"
            hotels.append(hotel)

        return {
            "status": "booking_hotel_results" if hotels else "no_hotels_found",
            "provider": "Booking.com RapidAPI",
            "destination": selected.get("name") or destination,
            "destination_id": selected.get("dest_id"),
            "check_in": check_in, "check_out": check_out,
            "adults": adults, "rooms": rooms, "currency": "INR",
            "hotels": hotels,
            "rejected_destination_records": rejected_destination_records,
            "retrieved_at": datetime.now(timezone.utc).isoformat(),
            "note": "Third-party RapidAPI data. Prices and room availability are date/guest specific and may change; confirm on the provider page. Search results do not create a booking.",
        }
    except requests.HTTPError as exc:
        status_code = exc.response.status_code if exc.response is not None else None
        return {"status": "provider_error", "provider": "Booking.com RapidAPI",
                "http_status": status_code, "reason": f"HTTP {status_code or 'error'} from hotel provider."}
    except (requests.RequestException, ValueError, KeyError, TypeError, RuntimeError) as exc:
        return {"status": "provider_error", "provider": "Booking.com RapidAPI",
                "reason": f"{type(exc).__name__}: {str(exc)[:180]}"}
