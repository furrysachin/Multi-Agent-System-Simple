"""Deterministic extraction of explicit trip dates from user requests."""
from __future__ import annotations

import re
from datetime import date, datetime, timedelta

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
_REVERSE_ROUTE_PATTERN = re.compile(
    r"\bto\s+([A-Za-z][A-Za-z .'-]*?)\s+from\s+"
    r"([A-Za-z][A-Za-z .'-]*?)(?=\s+(?:on|for|with|return|round|budget|under|including)\b|[,?.!]|$)",
    re.IGNORECASE,
)
_CONCISE_ROUTE_PATTERN = re.compile(
    r"^\s*(?!plan\b|find\b|search\b|book\b|show\b|get\b|need\b|want\b|"
    r"looking\b|help\b|suggest\b|recommend\b)"
    r"([A-Za-z][A-Za-z .'-]*?)\s+to\s+"
    r"([A-Za-z][A-Za-z .'-]*?)(?=\s+(?:on|for|with|return|round|budget|under|including)\b|[,?.!]|$)",
    re.IGNORECASE,
)


def extract_city_route(query: str) -> tuple[str, str] | None:
    """Extract explicit city routes in from/to, to/from, or concise City-to-City form."""
    query = query or ""
    match = _ROUTE_PATTERN.search(query)
    if match:
        origin, destination = match.groups()
    else:
        reverse = _REVERSE_ROUTE_PATTERN.search(query)
        if reverse:
            destination, origin = reverse.groups()
        else:
            concise = _CONCISE_ROUTE_PATTERN.search(query)
            if not concise:
                return None
            origin, destination = concise.groups()

    origin, destination = (part.strip(" ,.") for part in (origin, destination))
    if not origin or not destination or origin.casefold() == destination.casefold():
        return None
    return origin, destination


_DURATION_PATTERN = re.compile(
    r"(?<!\d)(\d{1,2})\s*(?:-\s*)?days?\b|(?<!\d)(\d{1,2})\s*(?:din|दिन|दिवस)",
    re.IGNORECASE,
)


def extract_trip_duration_days(query: str) -> int | None:
    """Extract an explicit trip length such as '7-day', '7 days' or '7 din'."""
    match = _DURATION_PATTERN.search(query or "")
    if not match:
        return None
    value = next((group for group in match.groups() if group is not None), None)
    if value is None:
        return None
    days = int(value)
    return days if 1 <= days <= 60 else None


def derive_checkout_date(departure_date: str | None, trip_days: int | None) -> str | None:
    """Return the last calendar day/checkout date for an inclusive trip duration."""
    if not departure_date or not trip_days or not 1 <= trip_days <= 60:
        return None
    try:
        return (date.fromisoformat(departure_date) + timedelta(days=trip_days - 1)).isoformat()
    except ValueError:
        return None
