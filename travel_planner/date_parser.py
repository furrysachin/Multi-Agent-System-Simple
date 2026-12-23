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
    # Common compact ranges such as "5–10 January 2027" and "Jan 5-10, 2027".
    range_patterns = (
        re.compile(r"\b(\d{1,2})\s*(?:-|–|—|to)\s*(\d{1,2})\s+([A-Za-z]{3,9}),?\s+(20\d{2})\b", re.I),
        re.compile(r"\b([A-Za-z]{3,9})\s+(\d{1,2})\s*(?:-|–|—|to)\s*(\d{1,2}),?\s+(20\d{2})\b", re.I),
    )
    for pattern in range_patterns:
        for match in pattern.finditer(query or ""):
            try:
                if match.group(1).isalpha():
                    month, first_day, last_day, year = match.groups()
                else:
                    first_day, last_day, month, year = match.groups()
                parsed_range = []
                for month_format in ("%B", "%b"):
                    try:
                        first = datetime.strptime(f"{first_day} {month} {year}", f"%d {month_format} %Y").date()
                        last = datetime.strptime(f"{last_day} {month} {year}", f"%d {month_format} %Y").date()
                        parsed_range = [first, last]
                        break
                    except ValueError:
                        continue
                matches.extend(((match.start(), parsed_range[0].isoformat()),
                                (match.start() + 1, parsed_range[1].isoformat())) if parsed_range else ())
            except (ValueError, IndexError):
                continue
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


_ROUTE_PATTERNS = (
    re.compile(
        r"\bfrom\s+([A-Za-z][A-Za-z .'-]*?)\s+to\s+"
        r"([A-Za-z][A-Za-z .'-]*?)(?=\s+(?:\d|on|for|with|return|round|budget|under|including|people|persons)\b|[,?.!]|$)",
        re.IGNORECASE,
    ),
    re.compile(
        r"^\s*(?:plan\s+(?:a\s+)?(?:trip|journey)\s+)?"
        r"([A-Za-z][A-Za-z .'-]*?)\s+to\s+"
        r"([A-Za-z][A-Za-z .'-]*?)(?=\s+(?:\d|on|for|with|return|round|budget|under|including|people|persons)\b|[,?.!]|$)",
        re.IGNORECASE,
    ),
)


def extract_city_route(query: str) -> tuple[str, str] | None:
    """Extract explicit 'CITY to CITY' or 'from CITY to CITY' names, including non-airport towns."""
    match = next((pattern.search(query or "") for pattern in _ROUTE_PATTERNS if pattern.search(query or "")), None)
    if not match:
        return None
    origin, destination = (part.strip(" ,.") for part in match.groups())
    if not origin or not destination or origin.casefold() == destination.casefold():
        return None
    if origin.casefold() in {"plan", "trip", "plan a trip", "plan trip", "flights", "travel"}:
        return None
    if any(word in origin.casefold().split() for word in {"plan", "trip", "flights", "travel", "journey"}):
        return None
    return origin, destination



def derive_checkout_date(departure_date: str | None, trip_days: int | None) -> str | None:
    """Derive checkout as the last inclusive calendar day (N days = N-1 nights)."""
    if not departure_date or trip_days is None:
        return None
    try:
        days = int(trip_days)
        if not 1 <= days <= 30:
            return None
        return (date.fromisoformat(departure_date) + timedelta(days=days - 1)).isoformat()
    except (TypeError, ValueError):
        return None
