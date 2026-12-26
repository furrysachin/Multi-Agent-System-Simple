"""Resolve free-form station names/codes using RailRadar's live directory."""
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
    """Resolve a station query; prefer exact code/name and avoid silent ambiguity."""
    query = _clean_query(value)
    try:
        matches = provider.search_stations(query, limit=10)
    except RailRadarError as exc:
        if not exc.retryable:
            raise
        matches = provider.search_stations(query, limit=10)
    valid = [
        item for item in matches
        if isinstance(item.get("code"), str)
        and item["code"].strip()
        and isinstance(item.get("name"), str)
        and item["name"].strip()
    ]
    if not valid:
        raise ValueError(f"Station nahi mila: {query}")

    folded = query.casefold()
    exact_code = [item for item in valid if item["code"].casefold() == folded]
    exact_name = [item for item in valid if item["name"].casefold() == folded]
    exact_city = [
        item for item in valid
        if isinstance(item.get("city"), str) and item["city"].casefold() == folded
    ]

    if exact_code:
        selected = exact_code[0]
    elif len(exact_name) == 1:
        selected = exact_name[0]
    elif exact_city:
        selected = max(
            exact_city,
            key=lambda item: (
                bool(item.get("isActive")),
                item.get("popularity") if isinstance(item.get("popularity"), (int, float)) else 0,
                item["code"],
            ),
        )
    elif len(valid) == 1:
        selected = valid[0]
    elif len(exact_name) > 1 or len(valid) > 1:
        choices = ", ".join(
            f'{item["name"]} ({item["code"]})' for item in valid[:5]
        )
        raise ValueError(f"Multiple stations mile: {choices}. Exact station name/code enter karein.")

    code = selected["code"].strip().upper()
    if not re.fullmatch(r"[A-Z0-9]{2,10}", code):
        raise RailRadarError("RailRadar returned an invalid station code")
    return {"code": code, "name": selected["name"].strip(), "city": selected.get("city")}
