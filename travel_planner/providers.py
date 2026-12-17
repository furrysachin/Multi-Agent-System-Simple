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
from datetime import datetime, timezone
from functools import lru_cache
from typing import Any

import requests
from dotenv import load_dotenv
from travel_planner.date_parser import derive_checkout_date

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


@lru_cache(maxsize=256)
def geocode_city(city: str) -> tuple[float, float, str] | None:
    """Resolve city with country/state-aware ranking instead of taking result[0]."""
    if not city or city.casefold().strip() in {"not supplied", "unknown"}:
        return None
    from travel_planner.location_resolver import select_geocoding_result, split_location_query

    place, country_hint, _state_hint = split_location_query(city)
    params = {"name": place, "count": 10, "language": "en", "format": "json"}
    if country_hint:
        params["countryCode"] = country_hint
    data = _get("https://geocoding-api.open-meteo.com/v1/search", params)
    rows = data.get("results") or []
    item = select_geocoding_result(city, rows)
    if not item:
        return None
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
                {"overview": "false", "alternatives": "false", "steps": "false"})
    routes = data.get("routes") or []
    if not routes:
        return {"status": "unavailable", "provider": "OSRM", "reason": "No road route returned."}
    route = routes[0]
    return {"status": "estimate", "provider": "OSRM", "origin": a[2], "destination": b[2],
            "distance_km": round(route["distance"] / 1000, 1),
            "duration_hours": round(route["duration"] / 3600, 2),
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
    response = SESSION.get("https://api.api.sh" + path, params=params,
                          headers={"x-api-key": key}, timeout=(5, 120))
    response.raise_for_status()
    return response.json()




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
    try:
        data = _apish_get("/skyscanner/v1/flights", params)
    except requests.HTTPError as exc:
        if exc.response is not None and exc.response.status_code == 404:
            return {
                "status": "no_fares_found", "provider": "API.SH Skyscanner Flights",
                "origin": origin_iata, "destination": destination_iata,
                "departure_date": departure_date, "return_date": return_date,
                "currency": "INR",
                "reason": "API.SH returned 404; its documentation defines this as a completed lookup with no matching results.",
                "retrieved_at": datetime.now(timezone.utc).isoformat(),
            }
        raise
    flights = data.get("itineraries") or []
    return {"status": "public_fare_results" if flights else "no_fares_found",
            "provider": "API.SH Skyscanner Flights", "origin": origin_iata,
            "destination": destination_iata, "departure_date": departure_date,
            "return_date": return_date, "currency": data.get("currency", "INR"),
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
    try:
        data = _apish_get("/skyscanner/v1/hotels", {
            "q": destination, "checkin": check_in, "checkout": check_out,
            "adults": adults_per_room, "rooms": room_count,
            "sort": "price", "price_type": "total", "market": "IN", "currency": "INR",
            "limit": 12, "raw": 0,
        })
    except requests.HTTPError as exc:
        if exc.response is not None and exc.response.status_code == 404:
            return {
                "status": "no_hotels_found", "provider": "API.SH Skyscanner Hotels",
                "destination": destination, "check_in": check_in, "check_out": check_out,
                "reason": "API.SH returned 404; its documentation defines this as a completed lookup with no matching results.",
                "retrieved_at": datetime.now(timezone.utc).isoformat(),
            }
        raise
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
        station_queries = {
            "mumbai": ["Mumbai", "Mumbai Central", "Chhatrapati Shivaji Maharaj Terminus", "Dadar"],
            "delhi": ["Delhi", "New Delhi", "Hazrat Nizamuddin", "Delhi Sarai Rohilla"],
            "goa": ["Goa", "Madgaon", "Thivim", "Vasco da Gama"],
            "pune": ["Pune", "Pune Junction"],
            "jaipur": ["Jaipur", "Jaipur Junction"],
            "bhopal": ["Bhopal", "Bhopal Junction"],
            "indore": ["Indore", "Indore Junction"],
            "lucknow": ["Lucknow", "Lucknow Junction"],
            "varanasi": ["Varanasi", "Varanasi Junction", "Banaras"],
            "agra": ["Agra", "Agra Cantt"],
            "patna": ["Patna", "Patna Junction"],
            "hyderabad": ["Hyderabad", "Secunderabad Junction"],
            "bengaluru": ["Bengaluru", "KSR Bengaluru", "Yesvantpur"],
            "bangalore": ["Bengaluru", "KSR Bengaluru", "Yesvantpur"],
            "chennai": ["Chennai", "Chennai Central", "Chennai Egmore"],
            "kolkata": ["Kolkata", "Howrah Junction", "Sealdah"],
            "ahmedabad": ["Ahmedabad", "Ahmedabad Junction"],
            "kochi": ["Kochi", "Ernakulam Junction"],
            "coimbatore": ["Coimbatore", "Coimbatore Junction"],
            "madurai": ["Madurai", "Madurai Junction"],
            "visakhapatnam": ["Visakhapatnam"],
            "vijayawada": ["Vijayawada", "Vijayawada Junction"],
            "guwahati": ["Guwahati"],
            "bhubaneswar": ["Bhubaneswar"],
            "ranchi": ["Ranchi", "Ranchi Junction"],
            "dehradun": ["Dehradun"],
            "amritsar": ["Amritsar", "Amritsar Junction"],
            "surat": ["Surat"],
            "vadodara": ["Vadodara", "Vadodara Junction"],
            "jodhpur": ["Jodhpur", "Jodhpur Junction"],
            "udaipur": ["Udaipur", "Udaipur City"],
            "mysuru": ["Mysuru", "Mysuru Junction"],
            "thiruvananthapuram": ["Thiruvananthapuram", "Thiruvananthapuram Central"],
        }

        def find_station_rows(city: str, label: str) -> list[dict[str, Any]]:
            from travel_planner.location_resolver import canonical_city_name
            city_name = canonical_city_name(city) or city
            candidates = station_queries.get(city.casefold(), station_queries.get(city_name.casefold(), [city_name]))
            for station_query in candidates:
                try:
                    payload = _apish_get(
                        "/indian-rail/v1/stations",
                        {"q": station_query, "limit": 8, "raw": 0},
                    )
                    record_call(f"stations:{label}:{station_query}", payload)
                    rows = payload.get("stations") or []
                    if rows:
                        return rows
                except requests.HTTPError as exc:
                    if exc.response is None or exc.response.status_code != 404:
                        raise
                    provider_errors.append(f"station lookup returned no match for {station_query}")
            return []

        origin_rows = find_station_rows(origin_city, "origin")
        destination_rows = find_station_rows(destination_city, "destination")
        if not origin_rows or not destination_rows:
            return {"status": "no_station_match", "provider": "API.SH Indian Railways",
                    "origin_candidates": origin_rows[:5], "destination_candidates": destination_rows[:5],
                    **usage_fields()}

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
    if not effective_return_date:
        effective_return_date = derive_checkout_date(departure_date, trip_days)
    result: dict[str, Any] = {
        "retrieved_at": datetime.now(timezone.utc).isoformat(),
        "effective_return_date": effective_return_date,
        "return_date_basis": "user_provided" if return_date else ("derived_from_trip_days" if effective_return_date else "not_available"),
    }
    jobs = {
        "public_flight_fares": lambda: search_public_flight_fares(origin_iata, destination_iata, departure_date, effective_return_date, travelers),
        "public_hotel_offers": lambda: search_public_hotel_offers(destination, departure_date, effective_return_date, travelers),
        "indian_trains": lambda: search_indian_trains(origin, destination, departure_date),
        "indian_return_trains": lambda: search_indian_trains(destination, origin, effective_return_date) if effective_return_date else {"status": "not_requested", "provider": "API.SH Indian Railways"},
        "weather": lambda: get_weather(destination),
        "road_route": lambda: get_google_maps_route(origin, destination) if os.getenv("APISH_API_KEY") else (get_road_route(origin, destination) if origin else {"status": "not_requested", "provider": "OSRM"}),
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
    return result
