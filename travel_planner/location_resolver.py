"""Shared location disambiguation helpers for travel provider adapters.

The app defaults ambiguous city lookups toward India when an Indian match exists,
but explicit country/state qualifiers always take precedence.
"""
from __future__ import annotations

import re
from typing import Any

import pycountry


COUNTRY_ALIASES = {
    "india": "IN", "bharat": "IN", "usa": "US", "united states": "US",
    "uk": "GB", "united kingdom": "GB", "uae": "AE", "south korea": "KR",
    "russia": "RU", "vietnam": "VN", "bangladesh": "BD", "japan": "JP",
    "china": "CN", "singapore": "SG", "malaysia": "MY", "thailand": "TH",
    "indonesia": "ID", "nepal": "NP", "qatar": "QA", "saudi arabia": "SA",
    "turkey": "TR", "canada": "CA", "australia": "AU", "germany": "DE",
    "france": "FR", "italy": "IT", "spain": "ES",
}

INDIA_STATES_AND_UTS = {
    "andhra pradesh", "arunachal pradesh", "assam", "bihar", "chhattisgarh",
    "goa", "gujarat", "haryana", "himachal pradesh", "jharkhand", "karnataka",
    "kerala", "madhya pradesh", "maharashtra", "manipur", "meghalaya", "mizoram",
    "nagaland", "odisha", "punjab", "rajasthan", "sikkim", "tamil nadu",
    "telangana", "tripura", "uttar pradesh", "uttarakhand", "west bengal",
    "andaman and nicobar islands", "chandigarh",
    "dadra and nagar haveli and daman and diu", "delhi",
    "jammu and kashmir", "ladakh", "lakshadweep", "puducherry",
}

CITY_ALIASES = {
    "bangalore": "Bengaluru", "bombay": "Mumbai", "delhi": "New Delhi", "calcutta": "Kolkata",
    "madras": "Chennai", "cochin": "Kochi",
    "trivandrum": "Thiruvananthapuram", "poona": "Pune",
    "allahabad": "Prayagraj", "gurgaon": "Gurugram", "baroda": "Vadodara",
    "mysore": "Mysuru", "mangalore": "Mangaluru", "belgaum": "Belagavi",
}


def normalize_place_name(value: str | None) -> str:
    """Normalize names for exact comparisons without losing Unicode letters."""
    return re.sub(r"[^\w]+", " ", (value or "").casefold(), flags=re.UNICODE).strip()


def split_location_query(location: str) -> tuple[str, str | None, str | None]:
    """Return (place name, country ISO-2 hint, Indian state/UT hint)."""
    parts = [part.strip() for part in (location or "").split(",") if part.strip()]
    if not parts:
        return "", None, None
    place = CITY_ALIASES.get(parts[0].casefold(), parts[0])
    country_code = None
    state_hint = None
    for part in parts[1:] + parts[:1]:
        normalized = normalize_place_name(part)
        if normalized in COUNTRY_ALIASES:
            country_code = COUNTRY_ALIASES[normalized]
        else:
            try:
                country_code = country_code or pycountry.countries.lookup(part).alpha_2
            except LookupError:
                pass
        if normalized in INDIA_STATES_AND_UTS:
            state_hint = normalized
    return place, country_code, state_hint


def select_geocoding_result(location: str, rows: list[dict[str, Any]]) -> dict[str, Any] | None:
    """Select the matching geocoder result; never blindly trust the first result."""
    place, country_hint, state_hint = split_location_query(location)
    wanted = normalize_place_name(place)
    if not wanted or not rows:
        return None

    ranked: list[tuple[int, dict[str, Any]]] = []
    for item in rows:
        if not isinstance(item, dict):
            continue
        candidate_name = normalize_place_name(item.get("name"))
        admin1 = normalize_place_name(item.get("admin1"))
        country_code = str(item.get("country_code") or "").upper()
        score = 0

        if candidate_name == wanted:
            score += 100
        elif wanted in candidate_name or candidate_name in wanted:
            score += 35
        else:
            continue

        if country_hint:
            score += 120 if country_code == country_hint else -200
        elif country_code == "IN":
            score += 25

        if state_hint:
            score += 100 if admin1 == state_hint else -100

        feature = str(item.get("feature_code") or "").upper()
        if feature.startswith(("PPL", "ADM")):
            score += 8
        population = item.get("population")
        if isinstance(population, (int, float)) and population > 0:
            score += min(10, int(population).bit_length())
        ranked.append((score, item))

    if not ranked:
        return None
    ranked.sort(key=lambda pair: pair[0], reverse=True)
    best_score, best = ranked[0]
    return best if best_score >= 50 else None



def canonical_city_name(location: str | None) -> str:
    """Return a provider-friendly city name without country/state suffixes."""
    if not location:
        return ""
    place, _country_code, _state_hint = split_location_query(location)
    return place.strip()
