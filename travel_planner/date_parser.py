"""Deterministic extraction of explicit trip dates and city routes."""
from __future__ import annotations

import re
from datetime import date, datetime

_DATE_PATTERNS = (
    (re.compile(r"\b20\d{2}-\d{1,2}-\d{1,2}\b"), ("%Y-%m-%d",)),
    (re.compile(r"\b20\d{2}/\d{1,2}/\d{1,2}\b"), ("%Y/%m/%d",)),
    # Indian date convention: day/month/year is preferred for ambiguous numeric dates.
    (re.compile(r"\b\d{1,2}[/-]\d{1,2}[/-]20\d{2}\b"), ("%d/%m/%Y", "%d-%m-%Y", "%m/%d/%Y", "%m-%d-%Y")),
    (re.compile(r"\b\d{1,2}\s+[A-Za-z]{3,9},?\s+20\d{2}\b"), ("%d %B %Y", "%d %b %Y")),
    (re.compile(r"\b[A-Za-z]{3,9}\s+\d{1,2},?\s+20\d{2}\b"), ("%B %d %Y", "%b %d %Y")),
)
_YEARLESS_MONTH_DATE = re.compile(
    r"\b(?:(\d{1,2})\s+([A-Za-z]{3,9})|([A-Za-z]{3,9})\s+(\d{1,2}))"
    r"(?!\s*,?\s*20\d{2})\b",
    re.IGNORECASE,
)


def _month_number(value: str) -> int | None:
    for fmt in ("%B", "%b"):
        try:
            return datetime.strptime(value, fmt).month
        except ValueError:
            continue
    return None


def extract_trip_dates(query: str, reference_date: date | None = None) -> list[str]:
    """Return up to two valid dates in written order as YYYY-MM-DD.

    Explicit years are preserved. For yearless month/day ranges, infer the
    nearest upcoming first date and roll later dates forward across New Year.
    """
    query = query or ""
    today = reference_date or date.today()
    matches: list[tuple[int, date, bool]] = []

    for pattern, formats in _DATE_PATTERNS:
        for match in pattern.finditer(query):
            raw = re.sub(r",", "", match.group(0))
            parsed = None
            for fmt in formats:
                try:
                    parsed = datetime.strptime(raw, fmt).date()
                    break
                except ValueError:
                    continue
            if parsed:
                matches.append((match.start(), parsed, False))

    for match in _YEARLESS_MONTH_DATE.finditer(query):
        day_text, month_text = (match.group(1), match.group(2)) if match.group(1) else (match.group(4), match.group(3))
        month = _month_number(month_text)
        if not month:
            continue
        try:
            parsed = date(today.year, month, int(day_text))
        except ValueError:
            continue
        matches.append((match.start(), parsed, True))

    matches.sort(key=lambda item: item[0])
    resolved: list[date] = []
    for _, parsed, yearless in matches:
        if yearless:
            if resolved:
                previous = resolved[-1]
                year = previous.year + (1 if (parsed.month, parsed.day) < (previous.month, previous.day) else 0)
            else:
                year = today.year + (1 if parsed.replace(year=today.year) < today else 0)
            try:
                parsed = parsed.replace(year=year)
            except ValueError:
                continue
        if not resolved or parsed != resolved[-1]:
            resolved.append(parsed)
        if len(resolved) == 2:
            break
    return [item.isoformat() for item in resolved]

_ARROW_ROUTE_PATTERN = re.compile(
    r"\bfrom\s+([A-Za-z][A-Za-z .'-]*?)\s*(?:→|->|–>|—>)\s*"
    r"([A-Za-z][A-Za-z .'-]*?)(?=\s+(?:on|for|with|return|round|budget|under|including|trip|travel|plan|banao)\b|\s+\d|\s*[,|?.!]|$)",
    re.IGNORECASE,
)
_ARROW_NATURAL_ROUTE_PATTERN = re.compile(
    r"^\s*(?:plan\s+(?:a\s+)?(?:\d+\s*[- ]?\s*days?\s+)?(?:trip\s+)?|"
    r"(?:\d+\s*[- ]?\s*days?\s+(?:trip\s+)?)?)?"
    r"([A-Za-z][A-Za-z .'-]*?)\s*(?:→|->|–>|—>)\s*"
    r"([A-Za-z][A-Za-z .'-]*?)(?=\s+(?:on|for|with|return|round|budget|under|including|trip|travel)\b|\s+\d|\s*[,|?.!]|$)",
    re.IGNORECASE,
)

_ROUTE_PATTERN = re.compile(
    r"\bfrom\s+([A-Za-z][A-Za-z .'-]*?)\s+to\s+"
    r"([A-Za-z][A-Za-z .'-]*?)(?=\s+(?:on|for|with|return|round|budget|under|including|from|trip|travel|banao|plan)\b|\s+\d|\s+(?:dates?|travellers?|travelers?|people|persons|adults?|departure|starting)\b|\s*[,|?.!]|$)",
    re.IGNORECASE,
)
_NATURAL_ROUTE_PATTERN = re.compile(
    r"^\s*(?:\d{1,2}\s*[- ]?\s*(?:days?|din|दिन|दिवस)(?:\s+(?:ka|ki|ke))?\s+)?"
    r"([A-Za-z][A-Za-z .'-]*?)\s+to\s+"
    r"([A-Za-z][A-Za-z .'-]*?)(?=\s+(?:\d|on\b|for\b|with\b|return\b|round\b|budget\b|under\b|including\b|trip\b|travel\b)|\s+\d|\s+(?:dates?|travellers?|travelers?|people|persons|adults?|departure|starting)\b|\s*[,|?.!]|$)",
    re.IGNORECASE,
)
_ANYWHERE_ROUTE_PATTERN = re.compile(
    r"\b([A-Za-z][A-Za-z .'-]*?)\s+to\s+"
    r"([A-Za-z][A-Za-z .'-]*?)(?=\s+(?:on|for|with|return|round|budget|under|including|from|trip|travel|banao|plan|se|tak)\b|\s+\d|\s+(?:dates?|travellers?|travelers?|people|persons|adults?|departure|starting)\b|\s*[,|?.!]|$)",
    re.IGNORECASE,
)
_REVERSE_ROUTE_PATTERN = re.compile(
    r"\bto\s+([A-Za-z][A-Za-z .'-]*?)\s+from\s+"
    r"([A-Za-z][A-Za-z .'-]*?)(?=\s+(?:on|for|with|return|round|budget|under|including|trip|travel|banao|plan)\b|\s+\d|\s*[,|?.!]|$)",
    re.IGNORECASE,
)



def extract_city_route(query: str) -> tuple[str, str] | None:
    """Extract routes from 'from X to Y', natural 'X to Y', and Hinglish prompts."""
    query = query or ""
    match = _ARROW_ROUTE_PATTERN.search(query)
    if not match:
        match = _ARROW_NATURAL_ROUTE_PATTERN.search(query)
    if not match:
        match = _ROUTE_PATTERN.search(query)
    if not match:
        match = _REVERSE_ROUTE_PATTERN.search(query)
        if match:
            destination, origin = (part.strip(" ,.") for part in match.groups())
            return (origin, destination) if origin and destination else None
    if not match:
        match = _NATURAL_ROUTE_PATTERN.search(query)
    if not match:
        match = _ANYWHERE_ROUTE_PATTERN.search(query)
    if not match:
        return None

    origin, destination = (part.strip(" ,.") for part in match.groups())
    # Remove prompt verbs and generic trip wording before the actual origin.
    origin = re.split(r"\b(?:banao|plan|make)\s+", origin, flags=re.IGNORECASE)[-1]
    origin = re.sub(r"^\s*(?:(?:\d+\s*[- ]?\s*(?:days?|din)\s+(?:ka\s+)?)|(?:a\s+)?(?:trip|travel|journey)\s+)+", "", origin, flags=re.IGNORECASE)
    if not origin or not destination:
        return None
    if re.search(r"\b(?:plan|make|trip|travel|journey|from|to)\b", origin, re.I):
        return None
    if origin.casefold() == destination.casefold():
        return None
    return origin, destination


def extract_traveler_count(query: str) -> int | None:
    """Extract group size from common English and Hinglish traveler forms."""
    match = re.search(
        r"\b(\d{1,2})\s*(?:people|persons|passengers?|travelers?|travellers?|adults?|pax|लोग)"
        r"(?:\s*\(\s*s\s*\))?(?=\s|[,|?.!]|$)",
        query or "",
        re.IGNORECASE,
    )
    if not match:
        return None
    count = int(match.group(1))
    return count if 1 <= count <= 100 else None


def is_one_way_request(query: str) -> bool:
    """Return true only when the user explicitly asks for a one-way journey."""
    return bool(re.search(r"\b(?:one[- ]way|single[- ]journey)\b", query or "", re.IGNORECASE))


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
