"""IndiaRestros public read-only restaurant and menu API adapter.

The API is keyless and supports Indian restaurant listings, menu items and INR
prices where its periodically refreshed source data contains them. It is not
a live POS/menu feed and it does not guarantee today's prices or availability.
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any
from urllib.parse import quote

import requests

BASE_URL = "https://indiarestros.com/api/v1"
TIMEOUT = (4, 15)
USER_AGENT = "AgenticTravelPlanner/1.0 (read-only travel research; https://github.com/furrysachin/Multi-Agent-System-Simple)"


def _request(path: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
    response = requests.get(
        f"{BASE_URL}{path}",
        params=params or {},
        headers={"Accept": "application/json", "User-Agent": USER_AGENT},
        timeout=TIMEOUT,
    )
    response.raise_for_status()
    payload = response.json()
    if not isinstance(payload, dict):
        raise ValueError("IndiaRestros returned an unexpected response shape.")
    return payload


def _rows(payload: dict[str, Any], *keys: str) -> list[dict[str, Any]]:
    for key in keys:
        value = payload.get(key)
        if isinstance(value, list):
            return [row for row in value if isinstance(row, dict)]
    return []


def _city_slug(city: str) -> str:
    return "-".join(city.casefold().strip().split())


def _address_text(value: Any) -> str | None:
    if isinstance(value, str):
        return value
    if isinstance(value, dict):
        parts = [value.get(key) for key in ("formatted", "full", "line1", "line2", "street", "locality", "city", "state", "pincode")]
        text = ", ".join(str(part) for part in parts if part)
        return text or None
    return None


def _photo_url(record: dict[str, Any]) -> str | None:
    candidates: list[Any] = []
    for key in ("photo_url", "image_url", "thumbnail", "cover_image", "photo"):
        candidates.append(record.get(key))
    for key in ("photos", "images", "media"):
        value = record.get(key)
        if isinstance(value, list):
            candidates.extend(value)
    for candidate in candidates:
        if isinstance(candidate, dict):
            candidate = candidate.get("url") or candidate.get("src") or candidate.get("image_url")
        if isinstance(candidate, str) and candidate.startswith(("https://", "http://")):
            return candidate
    return None


def search_restaurants(city: str, limit: int = 12) -> dict[str, Any]:
    """Search keyless IndiaRestros records for restaurants/cafes in a city."""
    if not city or city.casefold() in {"unknown", "not supplied"}:
        return {"status": "not_requested", "provider": "IndiaRestros"}
    payload = _request("/restaurants", {"near": city, "limit": max(1, min(limit, 30))})
    rows = _rows(payload, "results", "restaurants", "data")
    places = []
    for index, original in enumerate(rows):
        row = dict(original)
        restaurant_id = row.get("id")
        if restaurant_id and index < 8:
            try:
                detail = _request(f"/restaurants/{quote(str(restaurant_id), safe='')}")
                if isinstance(detail.get("restaurant"), dict):
                    detail = detail["restaurant"]
                elif isinstance(detail.get("data"), dict):
                    detail = detail["data"]
                row.update(detail)
            except (requests.RequestException, ValueError, TypeError):
                pass
        name = row.get("name") or row.get("restaurant_name") or row.get("title")
        if not name:
            continue
        address = _address_text(row.get("address") or row.get("full_address")) or row.get("locality")
        lat = row.get("latitude", row.get("lat"))
        lon = row.get("longitude", row.get("lon", row.get("lng")))
        coordinates = row.get("coordinates") or row.get("location") or {}
        if isinstance(coordinates, dict):
            lat = coordinates.get("lat", coordinates.get("latitude", lat))
            lon = coordinates.get("lon", coordinates.get("lng", coordinates.get("longitude", lon)))
        url = row.get("url") or row.get("page_url")
        if not isinstance(url, str) or not url.startswith("https://"):
            url = None
        menu_items = []
        menu_updated = row.get("updated")
        menu_source = None
        if restaurant_id and len(places) < 4:
            try:
                menu_payload = get_restaurant_menu(str(restaurant_id))
                menu_updated = menu_payload.get("menu_date") or menu_updated
                menu_source = menu_payload.get("source")
                for section in menu_payload.get("sections") or []:
                    if not isinstance(section, dict):
                        continue
                    for item in section.get("items") or []:
                        if not isinstance(item, dict):
                            continue
                        item_name = item.get("name") or item.get("dish_name") or item.get("title")
                        if not item_name:
                            continue
                        raw_price = item.get("price") or item.get("price_inr")
                        try:
                            price = float(raw_price) if raw_price is not None else None
                        except (TypeError, ValueError):
                            price = None
                        menu_items.append({
                            "name": str(item_name),
                            "price": price,
                            "currency": item.get("currency") or "INR",
                            "veg": item.get("veg"),
                            "menu_date": menu_updated,
                            "menu_source": item.get("source") or menu_source,
                        })
            except (requests.RequestException, ValueError, TypeError):
                pass
        places.append({
            "id": row.get("id"),
            "name": str(name),
            "category": row.get("kind") or row.get("type") or row.get("category"),
            "cuisine": row.get("cuisine") or ", ".join(row.get("cuisines") or []),
            "address": address,
            "latitude": lat,
            "longitude": lon,
            "rating": (row.get("rating_external") or {}).get("value") if isinstance(row.get("rating_external"), dict) else row.get("rating"),
            "reviews": (row.get("rating_external") or {}).get("count") if isinstance(row.get("rating_external"), dict) else (row.get("review_count") or row.get("ratings_count")),
            "cost_for_two": row.get("cost_for_two") or row.get("price_for_two"),
            "hours": row.get("hours") or row.get("opening_hours"),
            "open_now": row.get("open_now"),
            "open_status": ("Listed open now" if row.get("open_now") is True else "Listed closed" if row.get("open_now") is False else None),
            "price_level": row.get("price_band"),
            "sources": row.get("sources") or row.get("facts"),
            "photo_url": _photo_url(row),
            "website": (row.get("website") or {}).get("v") if isinstance(row.get("website"), dict) else row.get("website"),
            "url": url,
            "source": "IndiaRestros",
            "updated": row.get("updated"),
            "confidence": row.get("confidence"),
            "menu_items": menu_items,
            "menu_updated": menu_updated,
            "menu_source": menu_source,
            "raw_source_facts": row.get("facts") or row.get("sources"),
        })
    return {
        "status": "place_results" if places else "no_places_found",
        "provider": "IndiaRestros",
        "destination": city,
        "places": places,
        "retrieved_at": datetime.now(timezone.utc).isoformat(),
        "note": "Keyless public restaurant records. Data is periodically refreshed, not live; ratings, hours and cost-for-two are shown only when present. Menu prices may be out of date and should be checked with the venue.",
    }


def search_dishes(city: str, limit: int = 30, latitude: float | None = None, longitude: float | None = None, radius_m: int = 15000) -> dict[str, Any]:
    """Return priced dish/menu records for a city where available."""
    if not city or city.casefold() in {"unknown", "not supplied"}:
        return {"status": "not_requested", "provider": "IndiaRestros"}
    params: dict[str, Any] = {"limit": max(1, min(limit, 60))}
    if latitude is not None and longitude is not None:
        params.update({"lat": float(latitude), "lon": float(longitude), "radius_m": max(500, min(int(radius_m), 50000))})
    else:
        params["city"] = _city_slug(city)
    payload = _request("/dishes", params)
    rows = _rows(payload, "results", "dishes", "data")
    dishes = []
    for row in rows:
        name = row.get("name") or row.get("dish_name") or row.get("title")
        if not name:
            continue
        price = row.get("price")
        try:
            price = float(price) if price is not None else None
        except (TypeError, ValueError):
            price = None
        restaurant_url = row.get("restaurant_url") or row.get("r_url") or row.get("url")
        if not isinstance(restaurant_url, str) or not restaurant_url.startswith("https://"):
            restaurant_url = None
        dishes.append({
            "name": str(name),
            "price": price,
            "currency": row.get("currency") or "INR",
            "veg": row.get("veg"),
            "restaurant_name": row.get("r_name") or row.get("restaurant_name"),
            "restaurant_id": row.get("restaurant_id") or row.get("r_id"),
            "restaurant_url": restaurant_url,
            "menu_source": row.get("menu_source") or row.get("menu_src") or row.get("src"),
            "menu_date": row.get("menu_date") or row.get("menu_at") or row.get("updated"),
            "confidence": row.get("confidence"),
        })
    return {
        "status": "dish_results" if dishes else "no_dishes_found",
        "provider": "IndiaRestros",
        "destination": city,
        "dishes": dishes,
        "retrieved_at": datetime.now(timezone.utc).isoformat(),
        "note": "Menu prices are from periodically refreshed published menus, not live POS prices; confirm with the restaurant. Only returned numeric prices are shown.",
    }


def get_restaurant_menu(restaurant_id: str) -> dict[str, Any]:
    """Fetch one venue's full menu and preserve its source/date metadata."""
    if not restaurant_id:
        return {"status": "not_requested", "provider": "IndiaRestros"}
    payload = _request(f"/restaurants/{quote(restaurant_id, safe='')}/menu")
    sections = _rows(payload, "sections", "menu", "results", "data")
    return {
        "status": "menu_results" if sections else "no_menu_found",
        "provider": "IndiaRestros",
        "restaurant_id": restaurant_id,
        "sections": sections,
        "source": payload.get("source") or payload.get("src"),
        "menu_date": payload.get("date") or payload.get("updated"),
        "retrieved_at": datetime.now(timezone.utc).isoformat(),
    }
