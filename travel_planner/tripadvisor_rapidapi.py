"""Tripadvisor Travel Scraper RapidAPI adapter.

Hotel listing discovery is city-based; details are fetched only for a bounded
number of returned Tripadvisor entity IDs. This adapter never books rooms.
"""
from __future__ import annotations

import os
from datetime import date, datetime, timezone
from typing import Any
from urllib.parse import urlparse

import requests

from travel_planner.destinations import filter_destination_records

DEFAULT_HOST = "tripadvisor-scraper.p.rapidapi.com"
TIMEOUT = (4, 20)


def _request(path: str, params: dict[str, Any]) -> dict[str, Any]:
    key = os.getenv("TRIPADVISOR_RAPIDAPI_KEY")
    if not key:
        raise RuntimeError("TRIPADVISOR_RAPIDAPI_KEY is not configured.")
    host = os.getenv("TRIPADVISOR_RAPIDAPI_HOST", DEFAULT_HOST).strip()
    response = requests.get(
        f"https://{host}{path}",
        headers={
            "Accept": "application/json",
            "X-RapidAPI-Key": key,
            "X-RapidAPI-Host": host,
            "x-rapidapi-ua": os.getenv("TRIPADVISOR_RAPIDAPI_UA", "RapidAPI-Playground"),
        },
        params=params,
        timeout=TIMEOUT,
    )
    response.raise_for_status()
    payload = response.json()
    if not isinstance(payload, dict):
        raise ValueError("Tripadvisor RapidAPI returned an unexpected response.")
    if payload.get("status") is False:
        raise ValueError(str(payload.get("message") or payload.get("error") or "Provider rejected request")[:200])
    return payload


def _safe_url(value: Any) -> str | None:
    if not isinstance(value, str):
        return None
    parsed = urlparse(value)
    return value if parsed.scheme in {"http", "https"} and parsed.netloc else None


def _rows(payload: dict[str, Any]) -> list[dict[str, Any]]:
    rows = payload.get("results")
    if isinstance(rows, list):
        return [row for row in rows if isinstance(row, dict)]
    data = payload.get("data")
    if isinstance(data, dict) and isinstance(data.get("results"), list):
        return [row for row in data["results"] if isinstance(row, dict)]
    if isinstance(data, list):
        return [row for row in data if isinstance(row, dict)]
    return []


def _normalize_hotel(row: dict[str, Any]) -> dict[str, Any]:
    coords = row.get("coordinates") if isinstance(row.get("coordinates"), dict) else {}
    price_range = row.get("price_range") if isinstance(row.get("price_range"), dict) else {}
    address = row.get("address")
    if isinstance(address, dict):
        address = address.get("address") or ", ".join(
            str(address.get(key)) for key in ("street1", "city", "state", "country", "postal_code")
            if address.get(key)
        )
    return {
        "hotel_id": row.get("tripadvisor_entity_id"),
        "name": row.get("name"),
        "address": address,
        "rating": row.get("rating"),
        "review_count": row.get("reviews"),
        "stars": row.get("hotel_class"),
        "ranking": row.get("ranking"),
        "award": row.get("award"),
        "price": row.get("price"),
        "price_range": price_range or None,
        "currency": row.get("currency"),
        "image_url": _safe_url(row.get("featured_image")),
        "booking_url": _safe_url(row.get("link")),
        "latitude": coords.get("latitude"),
        "longitude": coords.get("longitude"),
        "subratings": row.get("subratings") or row.get("sub_ratings"),
        "review_snippet": row.get("review_snippet"),
        "is_ad": row.get("is_ad"),
        "raw_listing": row,
    }


def _normalize_details(payload: dict[str, Any]) -> dict[str, Any]:
    coords = payload.get("coordinates") if isinstance(payload.get("coordinates"), dict) else {}
    offers = payload.get("booking_offers") or []
    normalized_offers = []
    for offer in offers:
        if not isinstance(offer, dict):
            continue
        price = offer.get("price") if isinstance(offer.get("price"), dict) else {}
        normalized_offers.append({
            "provider": offer.get("provider_name") or offer.get("provider"),
            "price": price.get("amount") if price else offer.get("price_shown"),
            "currency": price.get("currency") or offer.get("currency"),
            "available": offer.get("is_available", offer.get("has_availability")),
            "booking_url": _safe_url(offer.get("booking_link")),
        })
    images = payload.get("photo_details") or payload.get("images") or []
    gallery = []
    for item in images:
        if isinstance(item, dict):
            gallery.append({
                "url": _safe_url(item.get("url") or item.get("image_link")),
                "caption": item.get("caption"),
            })
    amenities = payload.get("amenities")
    if isinstance(amenities, dict):
        amenities = {key: value for key, value in amenities.items() if isinstance(value, list)}
    return {
        "hotel_id": payload.get("tripadvisor_entity_id"),
        "name": payload.get("name"),
        "description": payload.get("description"),
        "address": payload.get("address"),
        "phone": payload.get("phone"),
        "email": payload.get("email"),
        "website": _safe_url(payload.get("website")),
        "tripadvisor_url": _safe_url(payload.get("canonical_url") or payload.get("link")),
        "rating": payload.get("rating"),
        "review_count": payload.get("reviews"),
        "hotel_class": payload.get("hotel_class"),
        "ranking": payload.get("ranking"),
        "coordinates": {"latitude": coords.get("latitude"), "longitude": coords.get("longitude")},
        "featured_image": _safe_url(payload.get("featured_image")),
        "photo_gallery": gallery[:30],
        "amenities": amenities,
        "subratings": payload.get("sub_ratings") or payload.get("subratings"),
        "rating_distribution": payload.get("rating_distribution"),
        "review_keywords": payload.get("review_keywords") or payload.get("popular_mentions") or [],
        "recent_reviews": [
            {key: review.get(key) for key in ("title", "text", "rating", "published_at_date", "trip")}
            for review in (payload.get("initial_reviews") or [])[:5] if isinstance(review, dict)
        ],
        "booking_offers": normalized_offers,
        "price_range": payload.get("price_range"),
        "price_breakdown": payload.get("price_breakdown"),
        "nearby_entities": payload.get("nearby_entities"),
        "retrieved_at": datetime.now(timezone.utc).isoformat(),
    }


def search_tripadvisor_hotels(
    destination: str,
    check_in: str | None,
    check_out: str | None,
    adults: int = 1,
    rooms: int = 1,
    limit: int = 8,
    details_limit: int = 3,
) -> dict[str, Any]:
    """List hotels for a destination and enrich a bounded top subset with details."""
    provider = "Tripadvisor RapidAPI"
    if not destination:
        return {"status": "not_requested", "provider": provider,
                "reason": "Destination is required."}
    if not os.getenv("TRIPADVISOR_RAPIDAPI_KEY"):
        return {"status": "not_configured", "provider": provider,
                "reason": "Set TRIPADVISOR_RAPIDAPI_KEY in .env to enable hotel discovery."}
    if bool(check_in) != bool(check_out):
        return {"status": "invalid_dates", "provider": provider,
                "reason": "Both check-in and check-out dates must be supplied together."}
    if check_in and check_out:
        try:
            arrival, departure = date.fromisoformat(check_in), date.fromisoformat(check_out)
        except ValueError:
            return {"status": "invalid_dates", "provider": provider,
                    "reason": "Dates must use YYYY-MM-DD."}
        if departure <= arrival:
            return {"status": "invalid_dates", "provider": provider,
                    "reason": "Check-out must be after check-in."}

    adults = max(1, min(int(adults), 30))
    rooms = max(1, min(int(rooms), 8))
    limit = max(1, min(int(limit), 12))
    details_limit = max(0, min(int(details_limit), 5))
    params: dict[str, Any] = {
        "query": destination, "page": 1, "rooms": rooms, "adults": adults,
        "currency": "INR", "locale": "en-IN",
    }
    if check_in and check_out:
        params.update({"check_in_date": check_in, "check_out_date": check_out})

    try:
        listing_payload = _request("/hotels/list", params)
        raw_rows = _rows(listing_payload)
        matching_rows, rejected_destination_records = filter_destination_records(raw_rows, destination)
        hotels = [_normalize_hotel(row) for row in matching_rows[:limit]]
        detail_errors = 0
        for hotel in hotels[:details_limit]:
            hotel_id = hotel.get("hotel_id")
            if hotel_id is None:
                continue
            try:
                detail_payload = _request("/hotels/detail", {
                    "query": str(hotel_id), "locale": "en-IN",
                })
                details = _normalize_details(detail_payload)
                hotel["details"] = details
                hotel["details_status"] = "enriched"
                if not hotel.get("image_url"):
                    hotel["image_url"] = details.get("featured_image")
            except (requests.RequestException, ValueError, KeyError, TypeError, RuntimeError):
                detail_errors += 1
                hotel["details_status"] = "unavailable"

        return {
            "status": "tripadvisor_hotel_results" if hotels else "no_hotels_found",
            "provider": provider, "destination": destination,
            "check_in": check_in, "check_out": check_out,
            "adults": adults, "rooms": rooms,
            "count": len(hotels),
            "provider_count": listing_payload.get("count"),
            "current_page": listing_payload.get("current_page", 1),
            "total_pages": listing_payload.get("total_pages"),
            "hotels": hotels,
            "rejected_destination_records": rejected_destination_records,
            "details_requested": min(len(hotels), details_limit),
            "details_errors": detail_errors,
            "retrieved_at": datetime.now(timezone.utc).isoformat(),
            "note": "Tripadvisor listing prices/ranges and booking offers are provider-reported snapshots. Treat only explicit date-specific offer fields as quotes; prices and availability can change. Tripadvisor links open the seller/Tripadvisor page; this app does not reserve or pay.",
        }
    except requests.HTTPError as exc:
        status_code = exc.response.status_code if exc.response is not None else None
        return {"status": "provider_error", "provider": provider,
                "http_status": status_code, "reason": f"HTTP {status_code or 'error'} from Tripadvisor."}
    except (requests.RequestException, ValueError, KeyError, TypeError, RuntimeError) as exc:
        return {"status": "provider_error", "provider": provider,
                "reason": f"{type(exc).__name__}: {str(exc)[:180]}"}
