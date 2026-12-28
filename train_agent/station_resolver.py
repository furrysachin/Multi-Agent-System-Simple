"""Resolve station names, city aliases, and explicit station codes."""
from __future__ import annotations

import re
from typing import Any

from .provider import RailRadarError, RailRadarProvider

# Region and spelling aliases are normalized before querying RailRadar.
# Goa is a region rather than one station; preserve the useful regional defaults.
LOCATION_ALIASES = {
    "goa": "Madgaon",
    "south goa": "Madgaon",
    "north goa": "Thivim",
    "kolkatta": "Kolkata",
    "calcutta": "Kolkata",
    "bengaluru": "Bangalore",
    "bangalore": "Bangalore",
    "madras": "Chennai",
    "bombay": "Mumbai",
    "gurgaon": "Gurugram",
    "trivandrum": "Thiruvananthapuram",
    "cochin": "Kochi",
    "ernakulam": "Kochi",
    "orissa": "Odisha",
    "uttaranchal": "Uttarakhand",
    "pondicherry": "Puducherry",
    "simla": "Shimla",
    "bhubaneshwar": "Bhubaneswar",
    "bhuvaneshwar": "Bhubaneswar",
    "allahabad": "Prayagraj",
    "banaras": "Varanasi",
    "benaras": "Varanasi",
    "baroda": "Vadodara",
    "belgaum": "Belagavi",
    "mysore": "Mysuru",
    "mangalore": "Mangaluru",
    "tanjore": "Thanjavur",
    "trichy": "Tiruchirappalli",
    "pondicherry city": "Puducherry",
}

# A state/UT is not a railway station or a unique rail destination. Reject it
# explicitly instead of silently selecting an arbitrary station in that region.
INDIAN_STATES_AND_UTS = {
    "andhra pradesh", "arunachal pradesh", "assam", "bihar", "chhattisgarh",
    "goa state", "gujarat", "haryana", "himachal pradesh", "jharkhand",
    "karnataka", "kerala", "madhya pradesh", "maharashtra", "manipur",
    "meghalaya", "mizoram", "nagaland", "odisha", "punjab", "rajasthan",
    "sikkim", "tamil nadu", "telangana", "tripura", "uttar pradesh",
    "uttarakhand", "west bengal", "andaman and nicobar islands",
    "chandigarh", "dadra and nagar haveli and daman and diu", "delhi nct",
    "jammu and kashmir", "ladakh", "lakshadweep", "puducherry",
    # Common former/alternate spellings of state and UT names.
    "orissa", "uttaranchal", "pondicherry", "jammu kashmir",
}

# City names with several stations use a documented default hub.
# Resolve the code through RailRadar instead of fabricating station metadata.
CITY_STATION_DEFAULT_CODES = {
    "chennai": "MAS",
    "madras": "MAS",
    "delhi": "NDLS",
    "new delhi": "NDLS",
    "mumbai": "CSMT",
    "bombay": "CSMT",
    "kolkata": "HWH",
    "kolkatta": "HWH",
    "calcutta": "HWH",
}


def _clean_query(value: str) -> str:
    query = value.strip()
    if not query or len(query) > 100 or "/" in query or "\\" in query:
        raise ValueError("Station name/code 1-100 characters ka hona chahiye")
    return query


def _search(provider: RailRadarProvider, query: str) -> list[dict[str, Any]]:
    try:
        return provider.search_stations(query, limit=10)
    except RailRadarError as exc:
        if not exc.retryable:
            raise
        return provider.search_stations(query, limit=10)


def _station_label(item: dict[str, Any]) -> str:
    return f'{item["name"].strip()} ({item["code"].strip().upper()})'


def resolve_station(provider: RailRadarProvider, value: str) -> dict[str, Any]:
    """Resolve a station safely without treating a coincidental code as a city."""
    query = _clean_query(value)
    folded = query.casefold()

    if folded in INDIAN_STATES_AND_UTS:
        raise ValueError(
            f"'{query}' ek state/UT hai, single railway station nahi. "
            "Please city, station name, ya station code enter karein."
        )

    # An all-uppercase value is an explicit station-code attempt. Otherwise,
    # normalize known spelling/region aliases before searching RailRadar.
    if folded in CITY_STATION_DEFAULT_CODES:
        lookup_query = CITY_STATION_DEFAULT_CODES[folded]
    elif query != query.upper():
        lookup_query = LOCATION_ALIASES.get(folded, query)
    else:
        lookup_query = query
    matches = _search(provider, lookup_query)

    valid = [
        item
        for item in matches
        if isinstance(item, dict)
        and isinstance(item.get("code"), str)
        and item["code"].strip()
        and isinstance(item.get("name"), str)
        and item["name"].strip()
    ]
    if not valid:
        raise ValueError(f"Station nahi mila: {lookup_query}")

    lookup_folded = lookup_query.casefold()
    exact_name = [
        item for item in valid
        if item["name"].strip().casefold() == lookup_folded
    ]
    exact_city = [
        item for item in valid
        if isinstance(item.get("city"), str)
        and item["city"].strip().casefold() == lookup_folded
    ]

    selected: dict[str, Any] | None = None
    if len(exact_name) == 1:
        selected = exact_name[0]
    elif len(exact_name) > 1:
        choices = ", ".join(_station_label(item) for item in exact_name[:5])
        raise ValueError(
            f"Multiple stations match '{lookup_query}': {choices}. "
            "Enter the exact station code."
        )
    elif exact_city:
        selected = max(
            exact_city,
            key=lambda item: (
                bool(item.get("isActive")),
                item.get("popularity")
                if isinstance(item.get("popularity"), (int, float))
                else 0,
                item["code"],
            ),
        )
    else:
        # Handles common input such as "Pune" when RailRadar returns only
        # "Pune Jn" and omits the optional city field. Token boundary prevents
        # "Goa" from matching the unrelated station "Gohad Road".
        prefix_matches = [
            item for item in valid
            if item["name"].strip().casefold().startswith(lookup_folded + " ")
        ]
        if len(prefix_matches) == 1:
            selected = prefix_matches[0]
        elif len(prefix_matches) > 1:
            choices = ", ".join(
                _station_label(item) for item in prefix_matches[:5]
            )
            raise ValueError(
                f"Multiple stations match '{lookup_query}': {choices}. "
                "Enter the exact station name or code."
            )

    if selected is None and lookup_query == lookup_query.upper() and re.fullmatch(
        r"[A-Z0-9]{2,10}", lookup_query
    ):
        code_matches = [
            item for item in valid
            if item["code"].strip().upper() == lookup_query
        ]
        if len(code_matches) == 1:
            selected = code_matches[0]

    if selected is None:
        choices = ", ".join(_station_label(item) for item in valid[:5])
        raise ValueError(
            f"No exact station match for '{query}'. "
            f"Possible results: {choices}. "
            "Use a station name/code; Goa defaults to Madgaon, "
            "and North Goa defaults to Thivim."
        )

    code = selected["code"].strip().upper()
    if not re.fullmatch(r"[A-Z0-9]{2,10}", code):
        raise RailRadarError("RailRadar returned an invalid station code")

    return {
        "code": code,
        "name": selected["name"].strip(),
        "city": selected.get("city"),
    }
