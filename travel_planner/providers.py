"""Free/low-cost travel data adapters with strict evidence labels.

Open-Meteo: weather/geocoding (no key).
OSRM public demo: road route estimate only; not transit or guaranteed SLA.
OpenTripMap: optional POI enrichment (API key required).
Amadeus: optional TEST-environment flight offers; test data is cached/limited,
not live production inventory. Never use it to claim bookable fares.
"""
from __future__ import annotations

import os
import re
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import date, datetime, timedelta, timezone
from functools import lru_cache
from typing import Any

import requests
from dotenv import load_dotenv

from travel_planner.indiarestros import search_restaurants as search_indiarestros_restaurants, search_dishes as search_indiarestros_dishes
from travel_planner.bookingcom import search_bookingcom_hotels, search_bookingcom_attractions

load_dotenv()
TIMEOUT = (3.05, 12)
UA = os.getenv("TRAVEL_ASSISTANT_USER_AGENT", "AgenticTravelPlanner/1.0 (portfolio project)")
SESSION = requests.Session()
SESSION.headers.update({"User-Agent": UA, "Accept": "application/json"})
CITY_RE = re.compile(r"\b(?:from|to|in|at)\s+([A-Z][A-Za-z .'-]{1,50}?)(?=\s+(?:to|from|for|on|with|under|for|and)\b|[,?.!]|$)")


def _get(url: str, params: dict | None = None) -> dict:
    response = SESSION.get(url, params=params, timeout=TIMEOUT)
    response.raise_for_status()
    return response.json()


@lru_cache(maxsize=128)
def geocode_city(city: str) -> tuple[float, float, str] | None:
    """Open-Meteo geocoder; cache avoids repeat lookups."""
    if not city or city.lower() in {"not supplied", "unknown"}:
        return None
    data = _get("https://geocoding-api.open-meteo.com/v1/search",
                {"name": city, "count": 1, "language": "en", "format": "json"})
    rows = data.get("results") or []
    if not rows:
        return None
    item = rows[0]
    label = ", ".join(x for x in [item.get("name"), item.get("admin1"), item.get("country")] if x)
    return float(item["latitude"]), float(item["longitude"]), label


def get_weather(city: str) -> dict[str, Any]:
    """Return forecast when supported; mark forecast horizon and retrieval time."""
    location = geocode_city(city)
    if not location:
        return {"status": "unavailable", "provider": "Open-Meteo", "reason": "Destination could not be geocoded."}
    lat, lon, label = location
    data = _get("https://api.open-meteo.com/v1/forecast", {
        "latitude": lat, "longitude": lon,
        "daily": "weather_code,temperature_2m_max,temperature_2m_min,precipitation_probability_max",
        "timezone": "auto", "forecast_days": 16,
    })
    return {"status": "forecast", "provider": "Open-Meteo", "location": label,
            "daily": data.get("daily", {}), "timezone": data.get("timezone"),
            "retrieved_at": datetime.now(timezone.utc).isoformat(),
            "note": "Forecast, not a guarantee; this request asks Open-Meteo for up to 16 forecast days."}


def get_road_route(origin: str, destination: str) -> dict[str, Any]:
    """OSRM driving estimate between geocoded city centres; not transit directions."""
    a, b = geocode_city(origin), geocode_city(destination)
    if not a or not b:
        return {"status": "unavailable", "provider": "OSRM", "reason": "Could not geocode both cities."}
    coords = f"{a[1]},{a[0]};{b[1]},{b[0]}"
    data = _get(f"https://router.project-osrm.org/route/v1/driving/{coords}",
                {"overview": "full", "geometries": "geojson", "alternatives": "false", "steps": "false"})
    routes = data.get("routes") or []
    if not routes:
        return {"status": "unavailable", "provider": "OSRM", "reason": "No road route returned."}
    route = routes[0]
    return {"status": "estimate", "provider": "OSRM", "origin": a[2], "destination": b[2],
            "distance_km": round(route["distance"] / 1000, 1),
            "duration_hours": round(route["duration"] / 3600, 2),
            "geometry": route.get("geometry"),
            "note": "Driving estimate between city-centre geocodes; not a flight/train/bus timetable. Public demo service has no production SLA."}




def get_osrm_route_between_coordinates(origin: tuple[float, float], destination: tuple[float, float]) -> dict[str, Any]:
    """Return OSM road-route geometry between exact provider coordinates."""
    try:
        origin_lat, origin_lon = float(origin[0]), float(origin[1])
        destination_lat, destination_lon = float(destination[0]), float(destination[1])
    except (TypeError, ValueError, IndexError):
        return {"status": "invalid_coordinates", "provider": "OSRM"}
    if not (-90 <= origin_lat <= 90 and -180 <= origin_lon <= 180
            and -90 <= destination_lat <= 90 and -180 <= destination_lon <= 180):
        return {"status": "invalid_coordinates", "provider": "OSRM"}
    coords = f"{origin_lon},{origin_lat};{destination_lon},{destination_lat}"
    data = _get(
        f"https://router.project-osrm.org/route/v1/driving/{coords}",
        {"overview": "full", "geometries": "geojson", "alternatives": "false", "steps": "false"},
    )
    routes = data.get("routes") or []
    if not routes:
        return {"status": "unavailable", "provider": "OSRM", "reason": "No route geometry returned."}
    route = routes[0]
    geometry = route.get("geometry")
    if not isinstance(geometry, dict) or not isinstance(geometry.get("coordinates"), list):
        return {"status": "unavailable", "provider": "OSRM", "reason": "Route geometry missing."}
    return {
        "status": "route_geometry",
        "provider": "OSRM",
        "geometry": geometry,
        "distance_km": round(float(route.get("distance", 0)) / 1000, 1),
        "duration_minutes": round(float(route.get("duration", 0)) / 60),
        "origin_coordinates": [origin_lat, origin_lon],
        "destination_coordinates": [destination_lat, destination_lon],
        "note": "OSRM driving geometry between exact provider-returned coordinates; public demo service has no production SLA.",
    }


def get_places(city: str, limit: int = 8) -> dict[str, Any]:
    """Optional OpenTripMap POI lookup. No key means explicit unavailable state."""
    key = os.getenv("OPENTRIPMAP_API_KEY")
    if not key:
        return {"status": "not_configured", "provider": "OpenTripMap",
                "reason": "Set OPENTRIPMAP_API_KEY to enable POI discovery."}
    location = geocode_city(city)
    if not location:
        return {"status": "unavailable", "provider": "OpenTripMap", "reason": "Could not geocode destination."}
    lat, lon, label = location
    data = _get("https://api.opentripmap.com/0.1/en/places/radius",
                {"radius": 8000, "lon": lon, "lat": lat, "limit": max(1, min(limit, 20)),
                 "rate": 2, "format": "json", "apikey": key})
    places = [{"name": p.get("name"), "kinds": p.get("kinds"),
               "distance_m": p.get("dist"), "xid": p.get("xid")}
              for p in data if p.get("name")]
    return {"status": "poi_results", "provider": "OpenTripMap", "location": label,
            "places": places, "retrieved_at": datetime.now(timezone.utc).isoformat(),
            "note": "POI discovery only; not opening hours, ticket price, ratings or booking availability."}


def _amadeus_token() -> str | None:
    client_id, secret = os.getenv("AMADEUS_CLIENT_ID"), os.getenv("AMADEUS_CLIENT_SECRET")
    if not client_id or not secret:
        return None
    response = SESSION.post("https://test.api.amadeus.com/v1/security/oauth2/token",
        data={"grant_type": "client_credentials", "client_id": client_id, "client_secret": secret},
        timeout=TIMEOUT)
    response.raise_for_status()
    return response.json()["access_token"]


def search_amadeus_test_fares(origin: str | None, destination: str | None, departure_date: str | None,
                              adults: int = 1, return_date: str | None = None) -> dict[str, Any]:
    """Amadeus test environment only. Cached/limited test offers must never be labelled live."""
    if not (origin and destination and departure_date):
        return {"status": "not_requested", "provider": "Amadeus TEST",
                "reason": "Origin, destination and departure date are all required."}
    token = _amadeus_token()
    if not token:
        return {"status": "not_configured", "provider": "Amadeus TEST",
                "reason": "Set AMADEUS_CLIENT_ID and AMADEUS_CLIENT_SECRET."}
    response = SESSION.get("https://test.api.amadeus.com/v2/shopping/flight-offers",
        headers={"Authorization": f"Bearer {token}"},
        params={"originLocationCode": origin, "destinationLocationCode": destination,
                "departureDate": departure_date, "adults": max(1, min(adults, 9)),
                "currencyCode": "INR", "max": 5, **({"returnDate": return_date} if return_date else {})}, timeout=TIMEOUT)
    response.raise_for_status()
    offers = response.json().get("data", [])
    return {"status": "test_offers" if offers else "no_test_offers", "provider": "Amadeus TEST",
            "offers": [{"price": o.get("price"), "itineraries": o.get("itineraries"),
                        "validating_airline_codes": o.get("validatingAirlineCodes")}
                       for o in offers],
            "retrieved_at": datetime.now(timezone.utc).isoformat(),
            "note": "Amadeus TEST data is limited/cached and is not a live production fare or bookable seat."}



def _apish_get(path: str, params: dict) -> dict:
    key = os.getenv("APISH_API_KEY")
    if not key:
        raise RuntimeError("APISH_API_KEY is not configured.")
    # Keep provider calls bounded; the collector runs independent requests concurrently.
    response = SESSION.get("https://api.api.sh" + path, params=params,
                          headers={"x-api-key": key}, timeout=(3.05, 15))
    response.raise_for_status()
    return response.json()




def _valid_http_url(value: Any) -> str | None:
    return value.strip() if isinstance(value, str) and value.strip().startswith(("https://", "http://")) else None


def _photo_url(value: Any) -> str | None:
    if isinstance(value, str):
        return _valid_http_url(value)
    if isinstance(value, dict):
        for key in ("photo_url_large", "photo_url", "url", "image_url", "thumbnail_url", "thumbnail"):
            candidate = _valid_http_url(value.get(key))
            if candidate:
                return candidate
    if isinstance(value, list):
        for item in value:
            candidate = _photo_url(item)
            if candidate:
                return candidate
    return None


def search_google_maps_photos(place: dict[str, Any], destination: str, limit: int = 5) -> dict[str, Any]:
    """Fetch real Google Maps gallery photo URLs for one provider-returned place."""
    if not os.getenv("APISH_API_KEY"):
        return {"status": "not_configured", "provider": "API.SH Google Maps Photos"}
    params: dict[str, Any] = {"gl": "IN", "hl": "en", "limit": max(1, min(limit, 10)), "raw": 0}
    for key in ("feature_id", "business_id", "place_id", "cid"):
        value = place.get(key)
        if isinstance(value, str) and value.strip():
            params[key] = value.strip()
            break
    if not any(key in params for key in ("feature_id", "business_id", "place_id", "cid")):
        name = place.get("name") or place.get("title")
        if not name:
            return {"status": "not_requested", "provider": "API.SH Google Maps Photos"}
        params["q"] = f"{name}, {destination}"
    data = _apish_get("/google-maps/v1/photos", params)
    photos = data.get("photos") or data.get("photo_results") or data.get("images") or []
    urls = []
    for photo in photos:
        url = _photo_url(photo)
        if url and url not in urls:
            urls.append(url)
    return {
        "status": "photo_results" if urls else "no_photos_found",
        "provider": "API.SH Google Maps Photos",
        "photo_urls": urls,
        "cached": data.get("cached"),
        "source_fetched_at": data.get("fetched_at"),
        "credits_used": data.get("credits_used"),
        "retrieved_at": datetime.now(timezone.utc).isoformat(),
    }


def get_google_maps_routes_to_places(origin: str, places: list[dict[str, Any]],
                                     mode: str = "driving", limit: int = 8) -> dict[str, Any]:
    """Get sourced point-to-point route estimates from one explicit anchor to provider coordinates."""
    if not os.getenv("APISH_API_KEY"):
        return {"status": "not_configured", "provider": "API.SH Google Maps", "routes": []}
    if mode not in {"driving", "walking", "cycling", "transit"}:
        return {"status": "invalid_mode", "provider": "API.SH Google Maps", "routes": []}
    selected = []
    for place in places:
        if not isinstance(place, dict):
            continue
        gps = place.get("gps_coordinates") or place.get("coordinates") or place.get("location") or {}
        if isinstance(gps, dict):
            lat_value = gps.get("latitude", gps.get("lat", place.get("latitude", place.get("lat"))))
            lon_value = gps.get("longitude", gps.get("lng", gps.get("lon", place.get("longitude", place.get("lng", place.get("lon"))))))
        else:
            lat_value = place.get("latitude", place.get("lat"))
            lon_value = place.get("longitude", place.get("lng", place.get("lon")))
        try:
            lat = float(lat_value)
            lon = float(lon_value)
        except (TypeError, ValueError):
            continue
        if -90 <= lat <= 90 and -180 <= lon <= 180:
            selected.append((place, f"{lat},{lon}"))
        if len(selected) >= max(1, min(limit, 8)):
            break
    if not selected:
        return {"status": "no_coordinate_destinations", "provider": "API.SH Google Maps",
                "origin_reference": origin, "mode": mode, "routes": []}
    data = _apish_get("/google-maps/v1/distance-matrix", {
        "origins": origin,
        "destinations": "|".join(coords for _, coords in selected),
        "mode": mode, "gl": "IN", "hl": "en", "raw": 0,
    })
    rows = data.get("rows") or []
    elements = (rows[0].get("elements") or []) if rows else []
    resolved_origin = (data.get("origin_points") or [{}])[0]
    routes = []
    for index, (place, coordinates) in enumerate(selected):
        element = elements[index] if index < len(elements) else {}
        routes.append({
            "place_name": place.get("name") or place.get("title"),
            "destination_coordinates": coordinates,
            "origin": resolved_origin.get("name") or origin,
            "destination": element.get("destination") or place.get("name"),
            "mode": mode,
            "status": "route_estimate" if element.get("status") == "ok" else "no_route",
            "distance": element.get("distance"),
            "distance_m": element.get("distance_m"),
            "duration": element.get("duration"),
            "duration_s": element.get("duration_s"),
            "duration_typical": element.get("duration_typical"),
            "route_summary": element.get("route_summary"),
            "provider": "API.SH Google Maps",
        })
    return {
        "status": "route_results" if any(route["status"] == "route_estimate" for route in routes) else "no_routes_found",
        "provider": "API.SH Google Maps",
        "origin_reference": resolved_origin.get("name") or origin,
        "origin_address": resolved_origin.get("address"),
        "mode": mode,
        "routes": routes,
        "cached": data.get("cached"),
        "source_fetched_at": data.get("fetched_at"),
        "credits_used": data.get("credits_used"),
        "retrieved_at": datetime.now(timezone.utc).isoformat(),
        "note": "Point-to-point route estimates from the explicit reference point; not a hotel-origin route or guaranteed future ETA.",
    }


def search_google_maps_places(destination: str, category: str, limit: int = 8) -> dict[str, Any]:
    """Public Google Maps business search via API.SH for cafes, restaurants or attractions."""
    if not os.getenv("APISH_API_KEY"):
        return {"status": "not_configured", "provider": "API.SH Google Maps",
                "reason": "Set APISH_API_KEY to enable local business search."}
    data = _apish_get("/google-maps/v1/search", {
        "q": f"{category} in {destination}", "limit": max(1, min(limit, 20)),
        "gl": "IN", "hl": "en", "raw": 0,
    })
    places = data.get("places") or []
    return {"status": "place_results" if places else "no_places_found",
            "provider": "API.SH Google Maps", "destination": destination,
            "category": category, "places": places[:limit],
            "cached": data.get("cached"), "source_fetched_at": data.get("fetched_at"),
            "credits_used": data.get("credits_used"),
            "retrieved_at": datetime.now(timezone.utc).isoformat(),
            "note": "Public Google Maps listing data. Ratings/review counts are provider-reported; verify current hours, menu, prices and availability before visiting."}


def get_google_maps_route(origin: str | None, destination: str,
                          mode: str = "driving") -> dict[str, Any]:
    """Google Maps Distance Matrix route estimate via API.SH."""
    if not (origin and destination):
        return {"status": "not_requested", "provider": "API.SH Google Maps"}
    if not os.getenv("APISH_API_KEY"):
        return {"status": "not_configured", "provider": "API.SH Google Maps",
                "reason": "Set APISH_API_KEY to enable Google Maps routing."}
    data = _apish_get("/google-maps/v1/distance-matrix", {
        "origins": origin, "destinations": destination, "mode": mode,
        "gl": "IN", "hl": "en", "raw": 0,
    })
    rows = data.get("rows") or []
    elements = (rows[0].get("elements") or []) if rows else []
    route = elements[0] if elements else {}
    return {"status": "route_estimate" if route.get("status") == "ok" else "no_route",
            "provider": "API.SH Google Maps", "mode": mode, "origin": origin,
            "destination": destination, "route": route,
            "cached": data.get("cached"), "source_fetched_at": data.get("fetched_at"),
            "credits_used": data.get("credits_used"),
            "note": "Google Maps route estimate; actual time varies with traffic, date and departure time."}


def search_public_flight_fares(origin_iata: str | None, destination_iata: str | None,
                               departure_date: str | None, return_date: str | None,
                               adults: int = 1) -> dict[str, Any]:
    """Public Skyscanner fare search through API.SH; INR/India market, read-only, not a booking."""
    if not (origin_iata and destination_iata and departure_date):
        return {"status": "not_requested", "provider": "API.SH Skyscanner Flights",
                "reason": "Origin, destination and departure date are required."}
    if not os.getenv("APISH_API_KEY"):
        return {"status": "not_configured", "provider": "API.SH Skyscanner Flights",
                "reason": "Set APISH_API_KEY; free account includes 1,000 monthly credits."}
    params = {"origin": origin_iata, "destination": destination_iata, "date": departure_date,
              "adults": max(1, min(adults, 9)), "currency": "INR", "market": "IN",
              "cabin": "economy", "sort": "cheapest", "limit": 12, "raw": 0}
    if return_date:
        params["return_date"] = return_date
    data = _apish_get("/skyscanner/v1/flights", params)
    flights = data.get("itineraries") or []
    site_names = {
        str(site.get("id")): str(site.get("name"))
        for site in (data.get("filter_stats") or {}).get("booking_sites") or []
        if isinstance(site, dict) and site.get("id") and site.get("name")
    }
    for itinerary in flights:
        if not isinstance(itinerary, dict):
            continue
        for offer in itinerary.get("offers") or []:
            if not isinstance(offer, dict):
                continue
            offer["booking_sites"] = [
                site_names[site] for site in (offer.get("booking_sites") or [])
                if str(site) in site_names
            ]
    return {"status": "public_fare_results" if flights else "no_fares_found",
            "provider": "API.SH Skyscanner Flights", "origin": origin_iata,
            "destination": destination_iata, "departure_date": departure_date,
            "return_date": return_date, "adults": max(1, min(adults, 9)), "requested_adults": adults,
            "currency": data.get("currency", "INR"),
            "search_complete": data.get("complete"), "flights": flights[:12],
            "cached": data.get("cached"), "source_fetched_at": data.get("fetched_at"),
            "credits_used": data.get("credits_used"),
            "retrieved_at": datetime.now(timezone.utc).isoformat(),
            "note": "Public Skyscanner search results in India market. Quote age is provided per booking-site offer; prices and seats can change. Not a ticket hold, guarantee or booking. Recheck with airline/seller before purchase."}


def search_public_hotel_offers(destination: str, check_in: str | None, check_out: str | None,
                               adults: int = 1, rooms: int = 1) -> dict[str, Any]:
    """Skyscanner public hotel search via API.SH; INR/India market, date-priced listings, no in-app booking."""
    if not (destination and check_in and check_out):
        return {"status": "not_requested", "provider": "API.SH Skyscanner Hotels",
                "reason": "Destination, check-in and check-out dates are required."}
    if not os.getenv("APISH_API_KEY"):
        return {"status": "not_configured", "provider": "API.SH Skyscanner Hotels",
                "reason": "Set APISH_API_KEY; free account includes 1,000 monthly credits."}
    room_count = max(1, min(8, rooms if rooms > 1 else (adults + 1) // 2))
    adults_per_room = max(1, min(14, (adults + room_count - 1) // room_count))
    data = _apish_get("/skyscanner/v1/hotels", {
        "q": destination, "checkin": check_in, "checkout": check_out,
        "adults": adults_per_room, "rooms": room_count,
        "sort": "price", "price_type": "total", "market": "IN", "currency": "INR",
        "limit": 12, "raw": 0,
    })
    hotels = data.get("hotels") or []
    return {"status": "public_hotel_results" if hotels else "no_hotels_found",
            "provider": "API.SH Skyscanner Hotels", "destination": destination,
            "check_in": check_in, "check_out": check_out,
            "rooms_requested": room_count, "adults_per_room": adults_per_room,
            "currency": data.get("currency", "INR"), "median_price": data.get("median_price"), "hotels": hotels[:12],
            "cached": data.get("cached"), "source_fetched_at": data.get("fetched_at"),
            "credits_used": data.get("credits_used"),
            "retrieved_at": datetime.now(timezone.utc).isoformat(),
            "note": "Public Skyscanner hotel search in India market/INR. Room count is estimated at roughly two adults per room; confirm actual occupancy. Availability and prices can change. Booking completes on the selected booking site, not in this app."}


def search_indian_trains(origin_city: str | None, destination_city: str | None,
                         departure_date: str | None) -> dict[str, Any]:
    """Search public Indian train timetable/indicative fare data through API.SH."""
    if not (origin_city and destination_city and departure_date):
        return {"status": "not_requested", "provider": "API.SH Indian Railways",
                "reason": "Origin, destination and ISO departure date are required."}
    if not os.getenv("APISH_API_KEY"):
        return {"status": "not_configured", "provider": "API.SH Indian Railways",
                "reason": "Set APISH_API_KEY to enable public train timetable search."}

    provider_calls: list[dict[str, Any]] = []
    provider_errors: list[str] = []

    def record_call(endpoint: str, payload: dict) -> None:
        item = {"endpoint": endpoint}
        for field in ("cached", "fetched_at", "credits_used"):
            if field in payload:
                item[field] = payload[field]
        provider_calls.append(item)

    def usage_fields() -> dict[str, Any]:
        credits = [
            call["credits_used"] for call in provider_calls
            if isinstance(call.get("credits_used"), (int, float))
        ]
        return {
            "api_calls": len(provider_calls),
            "credits_used": sum(credits) if credits else None,
            "provider_calls": provider_calls,
        }

    try:
        origin_data = _apish_get("/indian-rail/v1/stations", {"q": origin_city, "limit": 8, "raw": 0})
        record_call("stations:origin", origin_data)
        destination_data = _apish_get("/indian-rail/v1/stations", {"q": destination_city, "limit": 8, "raw": 0})
        record_call("stations:destination", destination_data)
        origin_rows = origin_data.get("stations") or []
        destination_rows = destination_data.get("stations") or []
        if not origin_rows or not destination_rows:
            return {"status": "no_station_match", "provider": "API.SH Indian Railways",
                    "origin_candidates": origin_rows[:5], "destination_candidates": destination_rows[:5],
                    **usage_fields()}

        def select_city_terminals(rows: list[dict], city: str | None) -> list[dict]:
            # Goa has multiple useful passenger terminals. Prefer these only when
            # the station search actually returned them; never fabricate station rows.
            if city and "goa" in city.casefold():
                by_code = {
                    str(row.get("code") or "").upper(): row
                    for row in rows if isinstance(row, dict) and row.get("code")
                }
                preferred = [by_code[code] for code in ("MAO", "THVM", "KRMI") if code in by_code]
                if preferred:
                    return preferred
            return rows[:2]

        selected_origins = select_city_terminals(origin_rows, origin_city)
        selected_destinations = select_city_terminals(destination_rows, destination_city)
        trains = []
        # Cross-product covers Goa's major terminals while keeping other cities bounded.
        for origin_station in selected_origins:
            for destination_station in selected_destinations:
                from_code = origin_station.get("code")
                to_code = destination_station.get("code")
                if not from_code or not to_code:
                    continue
                try:
                    data = _apish_get("/indian-rail/v1/trains",
                                     {"from": from_code, "to": to_code, "date": departure_date, "raw": 0})
                    record_call(f"trains:{from_code}-{to_code}", data)
                    trains.extend(data.get("trains") or data.get("results") or [])
                except requests.RequestException as exc:
                    provider_errors.append(str(exc)[:180])

        return {"status": "schedule_results" if trains else "no_trains_found",
                "provider": "API.SH Indian Railways", "origin": origin_city,
                "destination": destination_city, "date": departure_date,
                "trains": trains[:15], "retrieved_at": datetime.now(timezone.utc).isoformat(),
                **usage_fields(), "provider_errors": provider_errors,
                "note": "Public timetable and indicative fare data only. Not seat availability, confirmed fare, PNR or ticket booking. Verify on IRCTC/authorized seller before purchase."}
    except (requests.RequestException, ValueError, KeyError) as exc:
        return {"status": "provider_error", "provider": "API.SH Indian Railways",
                "reason": str(exc)[:240], **usage_fields()}

def search_amadeus_test_hotels(city_code: str | None, check_in: str | None,
                               check_out: str | None, adults: int = 1) -> dict[str, Any]:
    """Amadeus TEST hotel offers; test inventory is limited/cached and not bookable live."""
    if not (city_code and check_in and check_out):
        return {"status": "not_requested", "provider": "Amadeus Hotel TEST",
                "reason": "Destination city code, check-in and check-out dates are required."}
    token = _amadeus_token()
    if not token:
        return {"status": "not_configured", "provider": "Amadeus Hotel TEST",
                "reason": "Set AMADEUS_CLIENT_ID and AMADEUS_CLIENT_SECRET."}
    headers = {"Authorization": f"Bearer {token}"}
    hotels_response = SESSION.get("https://test.api.amadeus.com/v1/reference-data/locations/hotels/by-city",
        headers=headers, params={"cityCode": city_code, "radius": 5, "radiusUnit": "KM",
                                 "hotelSource": "ALL"}, timeout=TIMEOUT)
    hotels_response.raise_for_status()
    hotels = hotels_response.json().get("data", [])[:5]
    hotel_ids = [h.get("hotelId") for h in hotels if h.get("hotelId")][:3]
    if not hotel_ids:
        return {"status": "no_test_hotels", "provider": "Amadeus Hotel TEST",
                "city_code": city_code, "note": "Amadeus test hotel data is limited to selected cities/chains."}
    offers_response = SESSION.get("https://test.api.amadeus.com/v3/shopping/hotel-offers",
        headers=headers, params={"hotelIds": ",".join(hotel_ids), "adults": max(1, min(adults, 9)),
                                  "checkInDate": check_in, "checkOutDate": check_out,
                                  "roomQuantity": 1}, timeout=TIMEOUT)
    offers_response.raise_for_status()
    offers = offers_response.json().get("data", [])
    return {"status": "test_offers" if offers else "no_test_offers",
            "provider": "Amadeus Hotel TEST", "city_code": city_code,
            "hotels": offers, "retrieved_at": datetime.now(timezone.utc).isoformat(),
            "note": "TEST environment only; limited/cached test inventory, not a live production quote or confirmed room. Verify before relying on any price."}


def collect_free_travel_context(origin: str | None, destination: str,
                                departure_date: str | None = None, travelers: int = 1,
                                origin_iata: str | None = None, destination_iata: str | None = None,
                                return_date: str | None = None,
                                trip_days: int | None = None) -> dict[str, Any]:
    """Best-effort provider aggregation. Individual failures do not fail the trip plan."""
    effective_return_date = return_date
    if not effective_return_date and departure_date and trip_days:
        try:
            effective_return_date = (date.fromisoformat(departure_date) + timedelta(days=max(0, trip_days - 1))).isoformat()
        except ValueError:
            effective_return_date = None
    result: dict[str, Any] = {
        "retrieved_at": datetime.now(timezone.utc).isoformat(),
        "effective_return_date": effective_return_date,
        "return_date_basis": "user_provided" if return_date else ("derived_from_trip_days" if effective_return_date else "not_available"),
    }
    food_destination = "Dabolim, Goa" if destination_iata == "GOI" else destination
    dishes_city = "Goa" if destination_iata == "GOI" else destination
    rail_destination = "Goa" if destination_iata == "GOI" else destination
    bookingcom_destination = "Dabolim, Goa" if destination_iata == "GOI" else destination
    jobs = {
        "public_hotel_offers": lambda: search_public_hotel_offers(destination, departure_date, effective_return_date, travelers),
        "bookingcom_hotels": lambda: search_bookingcom_hotels(bookingcom_destination, departure_date, effective_return_date, travelers, 1, "INR", 12, 4),
        "bookingcom_attractions": lambda: search_bookingcom_attractions("Goa" if destination_iata == "GOI" else destination, limit=20),
        "indian_trains": lambda: search_indian_trains(origin, rail_destination, departure_date),
        "indian_return_trains": lambda: search_indian_trains(rail_destination, origin, effective_return_date) if effective_return_date else {"status": "not_requested", "provider": "API.SH Indian Railways"},
        "weather": lambda: get_weather(destination),
        "road_route": lambda: get_road_route(origin, destination) if origin else {"status": "not_requested", "provider": "OSRM"},
        "google_maps_route": lambda: get_google_maps_route(origin, destination) if origin and os.getenv("APISH_API_KEY") else {"status": "not_configured" if origin else "not_requested", "provider": "API.SH Google Maps"},
        "cafes": lambda: search_google_maps_places(destination, "cafes"),
        "restaurants": lambda: search_google_maps_places(destination, "restaurants"),
        "indiarestros_restaurants": lambda: search_indiarestros_restaurants(food_destination, limit=16),
        "indiarestros_dishes": lambda: search_indiarestros_dishes(dishes_city, limit=40),
        "attractions": lambda: search_google_maps_places(destination, "tourist attractions"),
        "airports": lambda: search_google_maps_places(destination, "airports"),
        "railway_stations": lambda: search_google_maps_places(destination, "railway stations"),
        "places": lambda: get_places(destination),
        "flight_test_offers": lambda: search_amadeus_test_fares(origin_iata, destination_iata, departure_date, travelers, effective_return_date),
        "hotel_test_offers": lambda: search_amadeus_test_hotels(destination_iata, departure_date, effective_return_date, travelers),
    }
    def run_one(name: str, job):
        try:
            return name, job()
        except requests.RequestException as exc:
            return name, {"status": "provider_error", "reason": str(exc)[:240]}
        except (ValueError, KeyError, TypeError, RuntimeError) as exc:
            return name, {"status": "provider_error", "reason": str(exc)[:240]}

    # Independent providers run concurrently; one slow provider cannot serialize all lookups.
    with ThreadPoolExecutor(max_workers=5) as pool:
        futures = [pool.submit(run_one, name, job) for name, job in jobs.items()]
        for future in as_completed(futures):
            name, value = future.result()
            result[name] = value
    # If a locality text search misses Booking.com supply, retry around the exact
    # airport coordinates returned by Google Maps; never guess the search center.
    booking_payload = result.get("bookingcom_hotels") or {}
    if destination_iata == "GOI" and booking_payload.get("status") == "no_hotels_found" and os.getenv("APISH_API_KEY"):
        airport_rows = (result.get("airports") or {}).get("places") or []
        airport = next((
            row for row in airport_rows if isinstance(row, dict)
            and "airport" in str(row.get("name") or row.get("title") or "").casefold()
            and any(term in str(row.get("name") or row.get("title") or "").casefold() for term in ("goa", "dabolim"))
        ), None)
        if airport:
            gps = airport.get("gps_coordinates") or airport.get("coordinates") or airport.get("location") or {}
            if isinstance(gps, dict):
                lat = gps.get("latitude", gps.get("lat"))
                lon = gps.get("longitude", gps.get("lng", gps.get("lon")))
            else:
                lat = airport.get("latitude", airport.get("lat"))
                lon = airport.get("longitude", airport.get("lng", airport.get("lon")))
            try:
                nearby = search_bookingcom_hotels(
                    "within 15 km of Goa International Airport (Dabolim)",
                    departure_date, effective_return_date, travelers, 1, "INR", 12, 4,
                    latitude=float(lat), longitude=float(lon), radius=15,
                )
                if nearby.get("status") == "hotel_results":
                    nearby["search_center"] = airport.get("name") or airport.get("title")
                    nearby["search_radius_km"] = 15
                    nearby["search_method"] = "provider-coordinate radius search"
                    result["bookingcom_hotels"] = nearby
            except (requests.RequestException, ValueError, KeyError, TypeError, RuntimeError):
                pass

    # If the city-slug dish search has no Goa results, retry within a radius
    # of the exact provider-resolved Dabolim airport coordinates.
    dish_payload = result.get("indiarestros_dishes") or {}
    if destination_iata == "GOI" and dish_payload.get("status") == "no_dishes_found":
        airport_rows_for_food = (result.get("airports") or {}).get("places") or []
        food_airport = next((
            row for row in airport_rows_for_food if isinstance(row, dict)
            and "airport" in str(row.get("name") or row.get("title") or "").casefold()
            and any(term in str(row.get("name") or row.get("title") or "").casefold() for term in ("goa", "dabolim"))
        ), None)
        if food_airport:
            gps = food_airport.get("gps_coordinates") or food_airport.get("coordinates") or food_airport.get("location") or {}
            if isinstance(gps, dict):
                lat = gps.get("latitude", gps.get("lat"))
                lon = gps.get("longitude", gps.get("lng", gps.get("lon")))
            else:
                lat = food_airport.get("latitude", food_airport.get("lat"))
                lon = food_airport.get("longitude", food_airport.get("lng", food_airport.get("lon")))
            try:
                nearby_dishes = search_indiarestros_dishes(
                    "Goa", limit=40, latitude=float(lat), longitude=float(lon), radius_m=15000
                )
                if nearby_dishes.get("status") == "dish_results":
                    nearby_dishes["search_center"] = food_airport.get("name") or food_airport.get("title")
                    nearby_dishes["search_radius_m"] = 15000
                    result["indiarestros_dishes"] = nearby_dishes
            except (requests.RequestException, ValueError, KeyError, TypeError, RuntimeError):
                pass

    # Prefer real IndiaRestros menu/restaurant photos where present; never substitute stock images.
    india_food = result.get("indiarestros_restaurants") or {}
    india_dishes = result.get("indiarestros_dishes") or {}
    if india_food.get("status") == "place_results":
        dishes_by_restaurant: dict[str, list[dict[str, Any]]] = {}
        for dish in india_dishes.get("dishes") or []:
            restaurant_name = str(dish.get("restaurant_name") or "").casefold().strip()
            if restaurant_name:
                dishes_by_restaurant.setdefault(restaurant_name, []).append(dish)
        for place in india_food.get("places") or []:
            if isinstance(place, dict):
                existing_menu = place.get("menu_items") or []
                dish_menu = dishes_by_restaurant.get(str(place.get("name") or "").casefold().strip(), [])
                place["menu_items"] = (existing_menu + dish_menu)[:8]
                place["menu_updated"] = place.get("menu_updated") or next((dish.get("menu_date") for dish in place["menu_items"] if dish.get("menu_date")), place.get("updated"))
    # Enrich a small, bounded set of Google Maps results with actual gallery photos.
    # Search thumbnails are reused first; missing photo lookups run concurrently with bounded timeouts.
    if os.getenv("APISH_API_KEY"):
        photo_call_records: list[dict[str, Any]] = []
        photo_places_enriched = 0
        photo_tasks: list[tuple[str, dict[str, Any]]] = []
        for category, max_photos in (("attractions", 4), ("restaurants", 2), ("cafes", 2), ("indiarestros_restaurants", 2)):
            payload = result.get(category) or {}
            if payload.get("status") != "place_results":
                continue
            for place in (payload.get("places") or [])[:max_photos]:
                if not isinstance(place, dict):
                    continue
                existing = (
                    _photo_url(place.get("thumbnail"))
                    or _photo_url(place.get("thumbnail_url"))
                    or _photo_url(place.get("image_url"))
                    or _photo_url(place.get("image"))
                    or _photo_url(place.get("photos_sample"))
                )
                if existing:
                    place["provider_photo_url"] = existing
                else:
                    photo_tasks.append((category, place))

        def fetch_one_photo(task: tuple[str, dict[str, Any]]) -> tuple[dict[str, Any], dict[str, Any]]:
            _, place = task
            try:
                return place, search_google_maps_photos(place, destination, limit=5)
            except (requests.RequestException, ValueError, KeyError, TypeError, RuntimeError):
                return place, {"status": "provider_error", "provider": "API.SH Google Maps Photos"}

        with ThreadPoolExecutor(max_workers=5) as photo_pool:
            for place, photo_result in photo_pool.map(fetch_one_photo, photo_tasks):
                photo_call_records.append({
                    "place": place.get("name") or place.get("title"),
                    "status": photo_result.get("status"),
                    "credits_used": photo_result.get("credits_used"),
                    "cached": photo_result.get("cached"),
                })
                urls = photo_result.get("photo_urls") or []
                if urls:
                    place["provider_photo_url"] = urls[0]
                    place["photo_provider"] = photo_result.get("provider")
                    place["photo_retrieved_at"] = photo_result.get("retrieved_at")
                    photo_places_enriched += 1
        if photo_call_records:
            known_photo_credits = [
                item["credits_used"] for item in photo_call_records
                if isinstance(item.get("credits_used"), (int, float))
            ]
            result["google_maps_photo_enrichment"] = {
                "provider": "API.SH Google Maps Photos",
                "status": "completed_with_results" if photo_places_enriched else "completed_without_photos",
                "api_calls": len(photo_call_records),
                "credits_used": sum(known_photo_credits) if known_photo_credits else None,
                "places_enriched": photo_places_enriched,
                "calls": photo_call_records,
            }

    # For Goa, use the exact arrival airport as an explicit reference point.
    # Never silently describe airport-to-attraction routes as hotel-to-attraction routes.
    if destination_iata == "GOI" and os.getenv("APISH_API_KEY"):
        attraction_payload = result.get("attractions") or {}
        attractions = attraction_payload.get("places") or []
        if attraction_payload.get("status") == "place_results" and attractions:
            anchor = "Goa International Airport (Dabolim), Goa, India"
            try:
                route_result = get_google_maps_routes_to_places(anchor, attractions, mode="driving", limit=8)
                result["sightseeing_routes"] = route_result
                route_by_name = {
                    route.get("place_name"): route
                    for route in route_result.get("routes", [])
                    if route.get("status") == "route_estimate"
                }
                for place in attractions:
                    if isinstance(place, dict):
                        route = route_by_name.get(place.get("name") or place.get("title"))
                        if route:
                            place["route_from_reference"] = route
            except (requests.RequestException, ValueError, KeyError, TypeError, RuntimeError) as exc:
                result["sightseeing_routes"] = {
                    "status": "provider_error", "provider": "API.SH Google Maps",
                    "origin_reference": anchor, "reason": str(exc)[:180], "routes": [],
                }

        # Attach an OSM road polyline only when airport and attraction coordinates
        # are both returned by the Google Maps provider.
        airport_rows = (result.get("airports") or {}).get("places") or []
        airport = next((
            row for row in airport_rows if isinstance(row, dict)
            and "airport" in str(row.get("name") or row.get("title") or "").casefold()
            and any(term in str(row.get("name") or row.get("title") or "").casefold() for term in ("goa", "dabolim"))
        ), None)
        if airport:
            airport_gps = airport.get("gps_coordinates") or airport.get("coordinates") or airport.get("location") or {}
            if isinstance(airport_gps, dict):
                origin_lat = airport_gps.get("latitude", airport_gps.get("lat"))
                origin_lon = airport_gps.get("longitude", airport_gps.get("lng", airport_gps.get("lon")))
            else:
                origin_lat = airport.get("latitude", airport.get("lat"))
                origin_lon = airport.get("longitude", airport.get("lng", airport.get("lon")))
            try:
                origin_point = (float(origin_lat), float(origin_lon))
            except (TypeError, ValueError):
                origin_point = None
            if origin_point:
                route_places = [place for place in attractions[:4] if isinstance(place, dict)]
                def add_geometry(place):
                    gps = place.get("gps_coordinates") or place.get("coordinates") or place.get("location") or {}
                    if isinstance(gps, dict):
                        lat = gps.get("latitude", gps.get("lat"))
                        lon = gps.get("longitude", gps.get("lng", gps.get("lon")))
                    else:
                        lat = place.get("latitude", place.get("lat"))
                        lon = place.get("longitude", place.get("lng", place.get("lon")))
                    try:
                        route = get_osrm_route_between_coordinates(origin_point, (float(lat), float(lon)))
                        if route.get("status") == "route_geometry":
                            place["route_geometry"] = route.get("geometry")
                            place["route_geometry_provider"] = route.get("provider")
                            place["route_geometry_distance_km"] = route.get("distance_km")
                            place["route_geometry_duration_minutes"] = route.get("duration_minutes")
                            place["route_geometry_origin"] = airport.get("name") or airport.get("title")
                    except (requests.RequestException, ValueError, KeyError, TypeError):
                        return
                with ThreadPoolExecutor(max_workers=3) as route_pool:
                    list(route_pool.map(add_geometry, route_places))
    return result
