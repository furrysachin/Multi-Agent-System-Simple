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
from travel_planner.destinations import canonicalize_city, filter_destination_records, flight_record_matches_destination, station_identity_matches
from travel_planner.booking_rapidapi import search_booking_rapidapi_hotels
from travel_planner.tripadvisor_rapidapi import search_tripadvisor_hotels\nfrom tools.hotel_web_search import search_hotel_web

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
    """Geocode a city with country constraints for ambiguous Indian destinations."""
    if not city or city.lower() in {"not supplied", "unknown"}:
        return None
    canonical = canonicalize_city(city) or city
    city_name, _, country_name = canonical.partition(",")
    params = {"name": city_name.strip(), "count": 10 if country_name else 1,
              "language": "en", "format": "json"}
    if country_name.strip().casefold() == "india":
        params["countryCode"] = "IN"
    data = _get("https://geocoding-api.open-meteo.com/v1/search", params)
    rows = data.get("results") or []
    if country_name.strip().casefold() == "india":
        rows = [row for row in rows if str(row.get("country_code", "")).upper() == "IN"]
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
    raw_offers = response.json().get("data", [])
    offers = [offer for offer in raw_offers
              if flight_record_matches_destination(offer, destination)]
    status = "test_offers" if offers else ("destination_unverified" if raw_offers else "no_test_offers")
    return {"status": status, "provider": "Amadeus TEST",
            "rejected_destination_records": len(raw_offers) - len(offers),
            "offers": [{"price": o.get("price"), "itineraries": o.get("itineraries"),
                        "validating_airline_codes": o.get("validatingAirlineCodes")}
                       for o in offers],
            "retrieved_at": datetime.now(timezone.utc).isoformat(),
            "note": "Amadeus TEST data is limited/cached and is not a live production fare or bookable seat."}



def _apish_get(path: str, params: dict) -> dict:
    key = os.getenv("APISH_API_KEY")
    if not key:
        raise RuntimeError("APISH_API_KEY is not configured.")
    response = SESSION.get("https://api.api.sh" + path, params=params,
                          headers={"x-api-key": key}, timeout=(5, 120))
    response.raise_for_status()
    return response.json()




def search_google_maps_places(destination: str, category: str, limit: int = 8) -> dict[str, Any]:
    """Public Google Maps business search via API.SH for cafes, restaurants or attractions."""
    if not os.getenv("APISH_API_KEY"):
        return {"status": "not_configured", "provider": "API.SH Google Maps",
                "reason": "Set APISH_API_KEY to enable local business search."}
    destination = canonicalize_city(destination) or destination
    data = _apish_get("/google-maps/v1/search", {
        "q": f"{category} in {destination}", "limit": max(1, min(limit, 20)),
        "gl": "IN", "hl": "en", "raw": 0,
    })
    raw_places = data.get("places") or []
    places, rejected = filter_destination_records(raw_places, destination)
    status = "place_results" if places else ("destination_mismatch" if rejected else "no_places_found")
    return {"status": status, "provider": "API.SH Google Maps", "destination": destination,
            "rejected_destination_records": rejected,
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
    """Public Skyscanner fare search; Goa falls back from GOI to GOX when needed."""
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
    api_calls = 1
    credits_used = data.get("credits_used")
    raw_flights = data.get("itineraries") or []
    flights = [item for item in raw_flights
               if flight_record_matches_destination(item, destination_iata)]
    rejected_total = len(raw_flights) - len(flights)
    searched_destination = destination_iata

    # Goa has two commercial airports. Search Mopa (GOX) only when the primary
    # Dabolim (GOI) query yields no destination-verified itineraries.
    if destination_iata.upper() == "GOI" and not flights:
        alternate_params = dict(params)
        alternate_params["destination"] = "GOX"
        alternate_data = _apish_get("/skyscanner/v1/flights", alternate_params)
        api_calls += 1
        alternate_credits = alternate_data.get("credits_used")
        if isinstance(credits_used, (int, float)) and isinstance(alternate_credits, (int, float)):
            credits_used += alternate_credits
        elif isinstance(alternate_credits, (int, float)):
            credits_used = alternate_credits
        alternate_raw = alternate_data.get("itineraries") or []
        alternate_flights = [
            item for item in alternate_raw
            if flight_record_matches_destination(item, "GOI")
        ]
        alternate_rejected = len(alternate_raw) - len(alternate_flights)
        rejected_total += alternate_rejected
        if alternate_flights:
            data = alternate_data
            raw_flights = alternate_raw
            flights = alternate_flights
            searched_destination = "GOX"

    rejected = rejected_total
    status = "public_fare_results" if flights else (
        "destination_unverified" if rejected or raw_flights else "no_fares_found"
    )
    return {"status": status,
            "provider": "API.SH Skyscanner Flights", "origin": origin_iata,
            "destination": destination_iata, "searched_destination": searched_destination,
            "rejected_destination_records": rejected,
            "departure_date": departure_date,
            "return_date": return_date, "currency": data.get("currency", "INR"),
            "search_complete": data.get("complete"), "flights": flights[:12],
            "cached": data.get("cached"), "source_fetched_at": data.get("fetched_at"),
            "api_calls": api_calls, "credits_used": credits_used,
            "retrieved_at": datetime.now(timezone.utc).isoformat(),
            "note": "Public Skyscanner search results in India market. Goa searches use GOI first and GOX as a fallback; quote age is provided per booking-site offer. Prices and seats can change. Not a ticket hold, guarantee or booking. Recheck with airline/seller before purchase."}



def search_public_hotel_offers(destination: str, check_in: str | None, check_out: str | None,
                               adults: int = 1, rooms: int = 1) -> dict[str, Any]:
    """Skyscanner public hotel search via API.SH; INR/India market, date-priced listings, no in-app booking."""
    if not (destination and check_in and check_out):
        return {"status": "not_requested", "provider": "API.SH Skyscanner Hotels",
                "reason": "Destination, check-in and check-out dates are required."}
    if not os.getenv("APISH_API_KEY"):
        return {"status": "not_configured", "provider": "API.SH Skyscanner Hotels",
                "reason": "Set APISH_API_KEY; free account includes 1,000 monthly credits."}
    destination = canonicalize_city(destination) or destination
    room_count = max(1, min(8, rooms if rooms > 1 else (adults + 1) // 2))
    adults_per_room = max(1, min(14, (adults + room_count - 1) // room_count))
    data = _apish_get("/skyscanner/v1/hotels", {
        "q": destination, "checkin": check_in, "checkout": check_out,
        "adults": adults_per_room, "rooms": room_count,
        "sort": "price", "price_type": "total", "market": "IN", "currency": "INR",
        "limit": 12, "raw": 0,
    })
    raw_hotels = data.get("hotels") or []
    hotels, rejected = filter_destination_records(raw_hotels, destination)
    status = "public_hotel_results" if hotels else ("destination_mismatch" if rejected else "no_hotels_found")
    return {"status": status,
            "provider": "API.SH Skyscanner Hotels", "destination": destination,
            "rejected_destination_records": rejected,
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
        raw_origin_rows = origin_data.get("stations") or []
        raw_destination_rows = destination_data.get("stations") or []
        origin_rows = [row for row in raw_origin_rows if station_identity_matches(row, origin_city)]
        destination_rows = [row for row in raw_destination_rows if station_identity_matches(row, destination_city)]
        rejected_station_records = (
            len(raw_origin_rows) - len(origin_rows) + len(raw_destination_rows) - len(destination_rows)
        )
        if not origin_rows or not destination_rows:
            return {"status": "no_station_match", "provider": "API.SH Indian Railways",
                    "origin_candidates": origin_rows[:5], "destination_candidates": destination_rows[:5],
                    "rejected_destination_records": rejected_station_records, **usage_fields()}

        trains = []
        # A small cross-product handles common multi-terminal cities while bounding API credits.
        for origin_station in origin_rows[:2]:
            for destination_station in destination_rows[:2]:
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
                "trains": trains[:15], "rejected_destination_records": rejected_station_records,
                "retrieved_at": datetime.now(timezone.utc).isoformat(),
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
    raw_offers = offers_response.json().get("data", [])
    destination_name = "Goa, India" if city_code.upper() in {"GOI", "GOX"} else city_code
    offers, rejected = filter_destination_records(raw_offers, destination_name)
    status = "test_offers" if offers else ("destination_mismatch" if rejected else "no_test_offers")
    return {"status": status,
            "provider": "Amadeus Hotel TEST", "city_code": city_code,
            "rejected_destination_records": rejected,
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
            effective_return_date = (date.fromisoformat(departure_date) + timedelta(days=max(1, trip_days))).isoformat()
        except ValueError:
            effective_return_date = None
    result: dict[str, Any] = {
        "retrieved_at": datetime.now(timezone.utc).isoformat(),
        "effective_return_date": effective_return_date,
        "return_date_basis": "user_provided" if return_date else ("derived_from_trip_days" if effective_return_date else "not_available"),
    }
    jobs = {
        "public_flight_fares": lambda: search_public_flight_fares(origin_iata, destination_iata, departure_date, effective_return_date, travelers),
        "public_hotel_offers": lambda: search_public_hotel_offers(destination, departure_date, effective_return_date, travelers),
        "booking_rapidapi_hotels": lambda: search_booking_rapidapi_hotels(destination, departure_date, effective_return_date, travelers),
        "tripadvisor_rapidapi_hotels": lambda: search_tripadvisor_hotels(destination, departure_date, effective_return_date, travelers),\n        "hotel_web_search": lambda: search_hotel_web(destination, departure_date, effective_return_date, travelers),
        "indian_trains": lambda: search_indian_trains(origin, destination, departure_date),
        "indian_return_trains": lambda: search_indian_trains(destination, origin, effective_return_date) if effective_return_date else {"status": "not_requested", "provider": "API.SH Indian Railways"},
        "weather": lambda: get_weather(destination),
        "road_route": lambda: get_road_route(origin, destination) if origin else {"status": "not_requested", "provider": "OSRM"},
        "google_maps_route": lambda: get_google_maps_route(origin, destination) if origin and os.getenv("APISH_API_KEY") else {"status": "not_configured" if origin else "not_requested", "provider": "API.SH Google Maps"},
        "cafes": lambda: search_google_maps_places(destination, "cafes"),
        "restaurants": lambda: search_google_maps_places(destination, "restaurants"),
        "attractions": lambda: search_google_maps_places(destination, "tourist attractions"),
        "places": lambda: get_places(destination),
        "flight_test_offers": lambda: search_amadeus_test_fares(origin_iata, destination_iata, departure_date, travelers, effective_return_date),
        "hotel_test_offers": lambda: search_amadeus_test_hotels(destination_iata, departure_date, effective_return_date, travelers),
    }
    def run_one(name: str, job):
        try:
            return name, job()
        except Exception as exc:
            # A faulty optional integration must not discard successful sibling results.
            return name, {"status": "provider_error", "reason": f"{type(exc).__name__}: {str(exc)[:200]}"}

    # Independent providers run concurrently; one slow provider cannot serialize all lookups.
    with ThreadPoolExecutor(max_workers=5) as pool:
        futures = [pool.submit(run_one, name, job) for name, job in jobs.items()]
        for future in as_completed(futures):
            name, value = future.result()
            result[name] = value
    return result
