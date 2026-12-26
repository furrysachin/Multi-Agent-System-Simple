"""Resolve station names/codes using RailRadar's live directory."""
from __future__ import annotations

import re
from typing import Any

from .provider import RailRadarError, RailRadarProvider


def _clean_query(value: str) -> str:
    query = value.strip()
    if not query or len(query) > 100 or "/" in query or "\\" in query:
        raise ValueError("Station name/code 1-100 characters ka hona chahiye")
    return query


def resolve_station(provider: RailRadarProvider, value: str) -> dict[str, Any]:
    """Resolve exact station names, cities, or explicitly entered station codes."""
    query = _clean_query(value)

    try:
        matches = provider.search_stations(query, limit=10)
    except RailRadarError as exc:
        if not exc.retryable:
            raise
        matches = provider.search_stations(query, limit=10)

    valid = [
        item
        for item in matches
        if isinstance(item.get("code"), str)
        and item["code"].strip()
        and isinstance(item.get("name"), str)
        and item["name"].strip()
    ]

    if not valid:
        raise ValueError(f"Station nahi mila: {query}")

    folded = query.casefold()

    exact_name = [
        item for item in valid
        if item["name"].strip().casefold() == folded
    ]

    exact_city = [
        item for item in valid
        if isinstance(item.get("city"), str)
        and item["city"].strip().casefold() == folded
    ]

    # Exact station name takes priority.
    if len(exact_name) == 1:
        selected = exact_name[0]

    elif len(exact_name) > 1:
        choices = ", ".join(
            f'{item["name"]} ({item["code"]})'
            for item in exact_name[:5]
        )
        raise ValueError(
            f"Multiple stations match '{query}': {choices}. "
            "Enter the exact station code."
        )

    # City names should not be interpreted as coincidentally matching codes.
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

    # Accept a station code only when explicitly entered in uppercase.
    elif query == query.upper() and re.fullmatch(r"[A-Z0-9]{2,10}", query):
        exact_code = [
            item for item in valid
            if item["code"].strip().upper() == query
        ]
        if len(exact_code) == 1:
            selected = exact_code[0]
        else:
            candidates = exact_code

    else:
        candidates = []

    if "selected" not in locals():
        choices = ", ".join(
            f'{item["name"]} ({item["code"]})'
            for item in (candidates or valid)[:5]
        )
        raise ValueError(
            f"No exact station match for '{query}'. "
            f"Possible results: {choices}. "
            "Enter the exact station name or uppercase station code."
        )

    code = selected["code"].strip().upper()

    if not re.fullmatch(r"[A-Z0-9]{2,10}", code):
        raise RailRadarError("RailRadar returned an invalid station code")

    return {
        "code": code,
        "name": selected["name"].strip(),
        "city": selected.get("city"),
    }