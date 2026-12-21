"""Consistent parsing for ISO and Indian day-first travel dates."""
from __future__ import annotations

import pandas as pd


def parse_travel_dates(values: pd.Series) -> pd.Series:
    """Parse ISO year-first dates first, then fall back to Indian day-first dates."""
    source = values if isinstance(values, pd.Series) else pd.Series(values)
    text = source.astype("string").str.strip()
    parsed = pd.Series(pd.NaT, index=source.index, dtype="datetime64[ns, UTC]")

    year_first = text.str.match(r"^\d{4}[-/]\d{1,2}[-/]\d{1,2}", na=False)
    if year_first.any():
        parsed.loc[year_first] = pd.to_datetime(
            source.loc[year_first], errors="coerce", format="mixed", yearfirst=True, utc=True
        )
    day_first = ~year_first & text.notna() & text.ne("")
    if day_first.any():
        parsed.loc[day_first] = pd.to_datetime(
            source.loc[day_first], errors="coerce", format="mixed", dayfirst=True, utc=True
        )
    return parsed
