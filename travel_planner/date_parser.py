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


def extract_city_route(query: str) -> tuple[str, str] | None:
    """Extract explicit 'from CITY to CITY' names, including non-airport bus towns."""
    match = _ROUTE_PATTERN.search(query or "")
    if not match:
        return None
    origin, destination = (part.strip(" ,.") for part in match.groups())
    if not origin or not destination or origin.casefold() == destination.casefold():
        return None
    return origin, destination


_MONTHS = {
    "jan": 1, "january": 1, "feb": 2, "february": 2, "mar": 3, "march": 3,
    "apr": 4, "april": 4, "may": 5, "jun": 6, "june": 6, "jul": 7,
    "july": 7, "aug": 8, "august": 8, "sep": 9, "sept": 9, "september": 9,
    "oct": 10, "october": 10, "nov": 11, "november": 11, "dec": 12, "december": 12,
}


def _next_day_occurrence(day: int, today: date, month: int | None = None) -> date:
    """Resolve a yearless calendar day to its next valid occurrence on/after today."""
    if not 1 <= day <= 31:
        raise ValueError("day must be between 1 and 31")
    if month is not None:
        for year_offset in range(8):
            try:
                candidate = date(today.year + year_offset, month, day)
            except ValueError:
                continue
            if candidate >= today:
                return candidate
        raise ValueError("could not resolve day/month in the next eight years")
    year, candidate_month = today.year, today.month
    for _ in range(24):
        try:
            candidate = date(year, candidate_month, day)
        except ValueError:
            candidate = None
        if candidate is not None and candidate >= today:
            return candidate
        candidate_month += 1
        if candidate_month == 13:
            candidate_month, year = 1, year + 1
    raise ValueError("could not resolve day in the next 24 months")


def resolve_trip_window(query: str, today: date | None = None) -> dict:
    """Resolve a trip start/end window and duration without off-by-one errors.

    A trip of N days starting on date D occupies D through D+N-1 and returns/
    checks out on D+N. Thus a 5-day trip starting on the 5th returns on the 10th.
    Dates without a year are resolved to the next occurrence relative to today.
    """
    reference = today or date.today()
    text = query or ""
    explicit = extract_trip_dates(text)
    start: date | None = date.fromisoformat(explicit[0]) if explicit else None
    end: date | None = date.fromisoformat(explicit[1]) if len(explicit) > 1 else None

    duration_match = re.search(
        r"\b(\d{1,2})\s*[-]?\s*(?:days?|d|din|दिन|दिवस)\b", text, re.IGNORECASE
    )
    duration = int(duration_match.group(1)) if duration_match else None

    if start is None:
        month_pattern = r"(?:from\s+)?(\d{1,2})(?:st|nd|rd|th)?\s+(?:of\s+)?(" + "|".join(_MONTHS) + r")\b"
        month_match = re.search(month_pattern, text, re.IGNORECASE)
        if month_match:
            start = _next_day_occurrence(
                int(month_match.group(1)), reference, _MONTHS[month_match.group(2).casefold()]
            )
        else:
            month_first_pattern = r"\b(" + "|".join(_MONTHS) + r")\s+(\d{1,2})(?:st|nd|rd|th)?\b"
            month_first_match = re.search(month_first_pattern, text, re.IGNORECASE)
            if month_first_match:
                start = _next_day_occurrence(
                    int(month_first_match.group(2)),
                    reference,
                    _MONTHS[month_first_match.group(1).casefold()],
                )
            else:
                day_match = re.search(
                    r"\b(?:from\s+)?(\d{1,2})(?:st|nd|rd|th)?(?:\s+(?:tareekh|tarikh|तारीख))?\s+(?:for|to|se|starting(?:\s+from)?)\s+\d{1,2}\s*(?:days?|d|din|दिन|दिवस)\b",
                    text,
                    re.IGNORECASE,
                )
                if day_match:
                    start = _next_day_occurrence(int(day_match.group(1)), reference)

    if start is not None and end is None and duration is not None:
        end = start + timedelta(days=duration)
    if start is not None and end is not None and end <= start:
        raise ValueError("return date must be after departure date")
    resolved_days = (end - start).days if start is not None and end is not None else duration
    return {
        "departure_date": start.isoformat() if start else None,
        "return_date": end.isoformat() if end else None,
        "days": resolved_days,
        "nights": (end - start).days if start is not None and end is not None else None,
        "date_basis": (
            "explicit_dates" if len(explicit) > 1 else
            "explicit_start_and_duration" if start and duration else
            "resolved_yearless_date" if start else "not_available"
        ),
    }
