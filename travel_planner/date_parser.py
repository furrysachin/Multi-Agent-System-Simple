"""Deterministic extraction of explicit trip dates from user requests."""
from __future__ import annotations

import re
from datetime import datetime

_DATE_PATTERNS = (
    (re.compile(r"\b20\d{2}-\d{1,2}-\d{1,2}\b"), ("%Y-%m-%d",)),
    (re.compile(r"\b20\d{2}/\d{1,2}/\d{1,2}\b"), ("%Y/%m/%d",)),
    # Indian date convention: day/month/year is preferred for ambiguous numeric dates.
    (re.compile(r"\b\d{1,2}[/-]\d{1,2}[/-]20\d{2}\b"), ("%d/%m/%Y", "%d-%m-%Y", "%m/%d/%Y", "%m-%d-%Y")),
    (re.compile(r"\b\d{1,2}\s+[A-Za-z]{3,9},?\s+20\d{2}\b"), ("%d %B %Y", "%d %b %Y")),
    (re.compile(r"\b[A-Za-z]{3,9}\s+\d{1,2},?\s+20\d{2}\b"), ("%B %d %Y", "%b %d %Y")),
)


def extract_trip_dates(query: str) -> list[str]:
    """Return up to two explicit, valid dates in the order written, as YYYY-MM-DD.

    Dates without a year are deliberately ignored rather than guessed.
    """
    matches: list[tuple[int, str]] = []
    for pattern, formats in _DATE_PATTERNS:
        for match in pattern.finditer(query or ""):
            raw = re.sub(r",", "", match.group(0))
            parsed = None
            for fmt in formats:
                try:
                    parsed = datetime.strptime(raw, fmt).date()
                    break
                except ValueError:
                    continue
            if parsed:
                matches.append((match.start(), parsed.isoformat()))
    matches.sort(key=lambda item: item[0])
    unique: list[str] = []
    for _, value in matches:
        if value not in unique:
            unique.append(value)
        if len(unique) == 2:
            break
    return unique


_ROUTE_PATTERN = re.compile(
    r"\bfrom\s+([A-Za-z][A-Za-z .'-]*?)\s+to\s+"
    r"([A-Za-z][A-Za-z .'-]*?)(?=\s+(?:on|for|with|return|round|budget|under|including)\b|[,?.!]|$)",
    re.IGNORECASE,
)
_NATURAL_ROUTE_PATTERN = re.compile(
    r"^\s*(?:\d{1,2}\s*[- ]?\s*(?:days?|din|दिन|दिवस)(?:\s+(?:ka|ki|ke))?\s+)?"
    r"([A-Za-z][A-Za-z .'-]*?)\s+to\s+"
    r"([A-Za-z][A-Za-z .'-]*?)(?=\s+(?:\d|on\b|for\b|with\b|return\b|round\b|budget\b|under\b|including\b|trip\b|travel\b)|[,?.!]|$)",
    re.IGNORECASE,
)


def extract_city_route(query: str) -> tuple[str, str] | None:
    """Extract explicit city routes from 'from X to Y' and 'N din ka X to Y' requests."""
    query = query or ""
    match = _ROUTE_PATTERN.search(query)
    if not match:
        match = _NATURAL_ROUTE_PATTERN.search(query)
    if not match:
        return None
    origin, destination = (part.strip(" ,.") for part in match.groups())
    if match.re is _NATURAL_ROUTE_PATTERN and origin.split()[0].casefold() in {
        "plan", "find", "search", "show", "get", "book", "flights", "flight", "trip", "travel"
    }:
        return None
    if not origin or not destination or origin.casefold() == destination.casefold():
        return None
    return origin, destination


def extract_trip_days(query: str) -> int | None:
    """Extract an explicit trip duration, accepting forms such as '3 days' and '3-day'."""
    match = re.search(
        r"(?<!\d)(\d{1,2})\s*[- ]?\s*(?:days?|din|दिन|दिवस)\b",
        query or "",
        re.IGNORECASE,
    )
    if not match:
        return None
    days = int(match.group(1))
    return days if 1 <= days <= 60 else None
