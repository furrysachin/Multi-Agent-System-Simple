"""Destination normalization and provider-result identity checks.

The travel planner treats city names as stronger evidence than ambiguous IATA-like
three-letter words in free-form requests. Provider records that explicitly identify
a different city/country are rejected before they reach the itinerary.
"""
from __future__ import annotations

import re
from typing import Any

CITY_AIRPORTS: dict[str, tuple[str, ...]] = {
    "goa": ("GOI", "GOX"),
    "pune": ("PNQ",),
    "mumbai": ("BOM",),
    "delhi": ("DEL",),
    "new delhi": ("DEL",),
    "bengaluru": ("BLR",),
    "bangalore": ("BLR",),
}

CITY_COUNTRIES = {
    "goa": "India",
    "pune": "India",
    "mumbai": "India",
    "delhi": "India",
    "new delhi": "India",
    "bengaluru": "India",
    "bangalore": "India",
}

_GOAN_CITIES = ("goa", "panaji", "panjim", "margao", "madgaon", "vasco da gama",
                "calangute", "candolim", "mapusa", "ponda", "north goa", "south goa")
_IDENTITY_KEYS = {
    "name", "title", "hotel_name", "city", "city_name", "destination", "destination_name", "destination_city",
    "location", "address", "formatted_address", "full_address", "vicinity",
    "country", "country_name", "airport", "airport_name", "arrival",
    "arrival_airport", "arrival_city", "destination_iata", "arrival_iata",
    "iata", "to", "region", "state", "administrative_area",
}


def _norm(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", value.casefold()).strip()


def canonicalize_city(city: str | None) -> str | None:
    if not city:
        return city
    normalized = _norm(city)
    for known, country in CITY_COUNTRIES.items():
        if normalized == known or normalized == f"{known} {country.casefold()}":
            return f"{known.title()}, {country}"
    return city.strip()


def preferred_airport_codes(city: str | None) -> tuple[str, ...]:
    if not city:
        return ()
    return CITY_AIRPORTS.get(_norm(city).replace(" india", ""), ())


def _identity_values(value: Any, parent_key: str = "") -> list[str]:
    values: list[str] = []
    if isinstance(value, dict):
        for key, child in value.items():
            key_norm = str(key).casefold()
            if key_norm in _IDENTITY_KEYS or any(
                token in key_norm for token in ("destination", "arrival", "address", "country", "city")
            ):
                if isinstance(child, (str, int, float)):
                    values.append(str(child))
                else:
                    values.extend(_identity_values(child, key_norm))
            elif isinstance(child, (dict, list)):
                values.extend(_identity_values(child, key_norm))
    elif isinstance(value, list):
        for child in value:
            values.extend(_identity_values(child, parent_key))
    elif isinstance(value, str) and parent_key in _IDENTITY_KEYS:
        values.append(value)
    return values


def _has_india_evidence(value: Any, parent_key: str = "") -> bool:
    if isinstance(value, dict):
        for key, child in value.items():
            key_norm = str(key).casefold()
            if key_norm in {"country", "country_name", "country_code", "countrycode"}:
                if isinstance(child, str) and _norm(child) in {"india", "in", "ind"}:
                    return True
            if key_norm in {"url", "link", "website"} and isinstance(child, str):
                if re.search(r"https?://[^/]+\.in(?:/|$)", child, re.I):
                    return True
            if _has_india_evidence(child, key_norm):
                return True
    elif isinstance(value, list):
        return any(_has_india_evidence(item, parent_key) for item in value)
    elif isinstance(value, str):
        return bool(
            re.search(r"\bindia\b", value, re.I)
            or re.search(r"https?://[^/\s]+\.in(?:/|\b)", value, re.I)
        )
    return False


def destination_identity_matches(record: Any, destination: str | None) -> bool:
    """Reject records explicitly tied to another city/country; unknown identity is not proof."""
    if not destination:
        return False
    target = _norm(destination)
    values = _identity_values(record)
    identity = _norm(" ".join(values))
    if not identity:
        return False
    if "india" in target and not _has_india_evidence(record):
        return False

    if "goa" in target or target in {"panaji", "panjim"}:
        if re.search(r"\b(genoa|italy|liguria)\b", identity):
            return False
        return any(_norm(name) in identity for name in _GOAN_CITIES) and (
            "india" in identity or any(_norm(name) in identity for name in _GOAN_CITIES)
        )

    target_city = target.split(" india")[0].strip()
    if re.search(r"\b(genoa|italy)\b", target_city):
        return "genoa" in identity and "italy" in identity
    # For other destinations, require the requested city name in provider identity.
    return bool(target_city and target_city in identity)


def filter_destination_records(records: list[Any], destination: str | None) -> tuple[list[Any], int]:
    accepted, rejected = [], 0
    for record in records or []:
        if destination_identity_matches(record, destination):
            accepted.append(record)
        else:
            rejected += 1
    return accepted, rejected



def flight_record_matches_destination(record: Any, destination_iata: str | None) -> bool:
    """Require a matching arrival airport code or explicit destination city in a flight offer."""
    if not destination_iata:
        return False
    expected = set(preferred_airport_codes("Goa") if destination_iata.upper() == "GOI" else (destination_iata.upper(),))
    found_codes: list[str] = []
    destination_labels: list[str] = []

    def walk(value: Any, key_context: str = "") -> None:
        if isinstance(value, dict):
            for key, child in value.items():
                key_text = str(key).casefold()
                is_destination_field = any(token in key_text for token in ("destination", "arrival", "to"))
                is_destination_context = any(
                    token in key_context for token in ("destination", "arrival", "to")
                )
                if isinstance(child, str) and is_destination_field:
                    if re.fullmatch(r"[A-Za-z]{3}", child.strip()):
                        found_codes.append(child.strip().upper())
                    else:
                        destination_labels.append(child)
                elif isinstance(child, str) and is_destination_context and key_text in {"iata", "code"}:
                    if re.fullmatch(r"[A-Za-z]{3}", child.strip()):
                        found_codes.append(child.strip().upper())
                elif isinstance(child, str) and is_destination_context and key_text in {"name", "city", "country"}:
                    destination_labels.append(child)
                else:
                    walk(child, key_text)
        elif isinstance(value, list):
            for child in value:
                walk(child, key_context)

    walk(record)
    if found_codes:
        return any(code in expected for code in found_codes)
    if destination_iata.upper() == "GOI":
        identity = _norm(" ".join(destination_labels))
        return bool(identity) and "goa" in identity and not re.search(r"\b(genoa|italy|liguria)\b", identity)
    return bool(destination_labels) and _norm(destination_iata) in _norm(" ".join(destination_labels))



def city_name_matches(expected: str | None, actual: str | None) -> bool:
    """Compare provider-returned route cities with the requested city, including Goa aliases."""
    if not expected or not actual:
        return False
    expected_city = _norm((canonicalize_city(expected) or expected).split(",")[0])
    actual_text = _norm(actual)
    actual_city = _norm((canonicalize_city(actual) or actual).split(",")[0])
    if expected_city == "goa":
        if re.search(r"\b(genoa|italy|liguria)\b", actual_text):
            return False
        return actual_city in {_norm(name) for name in _GOAN_CITIES}
    return expected_city == actual_city


def route_identity_matches(
    expected_origin: str | None,
    expected_destination: str | None,
    actual_origin: str | None,
    actual_destination: str | None,
) -> bool:
    return (
        city_name_matches(expected_origin, actual_origin)
        and city_name_matches(expected_destination, actual_destination)
    )


def station_identity_matches(record: Any, city: str | None) -> bool:
    """Validate railway station records, including Goa's commonly used station names."""
    if not city:
        return False
    values = _identity_values(record)
    if isinstance(record, dict):
        values.extend(str(record[key]) for key in ("name", "station", "station_name", "stationName") if record.get(key))
    identity = _norm(" ".join(values))
    if not identity or re.search(r"\b(genoa|italy|liguria)\b", identity):
        return False
    target = _norm((canonicalize_city(city) or city).split(",")[0])
    if target == "goa":
        station_names = {
            "madgaon", "margao", "thivim", "karmali", "vasco da gama",
            "canacona", "pernem", "sanvordem", "culem", "sankval",
        }
        return any(_norm(name) in identity for name in _GOAN_CITIES + tuple(station_names))
    return target in identity
