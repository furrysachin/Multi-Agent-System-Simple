"""Offline city/airport name resolver. No flight-status or airfare API is called."""
from __future__ import annotations
import re
import airportsdata
from travel_planner.date_parser import extract_city_route

API_KEY = None
DEFAULT_ORIGIN_IATA = None
_AIRPORTS = {code: airport for code, airport in airportsdata.load("IATA").items() if str(airport.get("country") or "").upper() == "IN"}
_COMMON = {
    "pune":"PNQ","pune airport":"PNQ","mumbai":"BOM","bombay":"BOM",
    "goa":"GOI","dabolim":"GOI","mopa":"GOX","bhopal":"BHO",
    "hyderabad":"HYD",
    "amritsar":"ATQ","varanasi":"VNS","delhi":"DEL","new delhi":"DEL",
    "bengaluru":"BLR","bangalore":"BLR","chennai":"MAA","kolkata":"CCU",
    "ahmedabad":"AMD","jaipur":"JAI","kochi":"COK","cochin":"COK",
}

def resolve_location_to_iata(location: str | None) -> str | None:
    if not location:
        return None
    value = str(location).strip()
    if value.isupper() and re.fullmatch(r"[A-Za-z]{3}", value):
        code = value.upper()
        return code if code in _AIRPORTS else None
    key = re.sub(r"\s+", " ", value).strip().casefold()
    if key in _COMMON:
        return _COMMON[key]
    matches = [
        (code, airport) for code, airport in _AIRPORTS.items()
        if str(airport.get("city") or "").casefold() == key
    ]
    if matches:
        matches.sort(key=lambda pair: (pair[0] not in {"ATQ","VNS"}, pair[0]))
        return matches[0][0]
    return None

def parse_route(query: str) -> tuple[str | None, str | None]:
    explicit = re.search(r"\b([A-Z]{3})\s*(?:to|→|-)\s*([A-Z]{3})\b", query)
    if explicit:
        origin, destination = explicit.group(1).upper(), explicit.group(2).upper()
        return (
            origin if origin in _AIRPORTS else None,
            destination if destination in _AIRPORTS else None,
        )
    cities = extract_city_route(query)
    if cities:
        return resolve_location_to_iata(cities[0]), resolve_location_to_iata(cities[1])
    reverse = re.search(r"\bto\s+(.+?)\s+from\s+(.+?)(?=[,.!?]|\s+for\s+|$)", query, re.I)
    if reverse:
        return resolve_location_to_iata(reverse.group(2)), resolve_location_to_iata(reverse.group(1))
    origin = re.search(r"\bfrom\s+(.+?)(?=[,.!?]|\s+for\s+|$)", query, re.I)
    destination = re.search(r"\bto\s+(.+?)(?=[,.!?]|\s+for\s+|$)", query, re.I)
    return (
        resolve_location_to_iata(origin.group(1)) if origin else None,
        resolve_location_to_iata(destination.group(1)) if destination else None,
    )

def search_flights(query: str) -> str:
    """Compatibility helper for old callers; returns only offline-data status."""
    origin, destination = parse_route(query)
    if not origin:
        return "Please specify your departure city. No default origin is configured."
    if not destination:
        return "Please specify your destination city."
    return "Flight recommendations are generated from the locally trained historical dataset; no live fare or availability lookup is performed."
