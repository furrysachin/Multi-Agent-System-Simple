import pandas as pd

from travel_planner.date_utils import parse_travel_dates


def test_iso_and_indian_day_first_dates_parse_without_ambiguity():
    values = pd.Series(["2026-01-05", "05/01/2027", "2027/02/06", None])
    parsed = parse_travel_dates(values)

    assert parsed.iloc[0].date().isoformat() == "2026-01-05"
    assert parsed.iloc[1].date().isoformat() == "2027-01-05"
    assert parsed.iloc[2].date().isoformat() == "2027-02-06"
    assert pd.isna(parsed.iloc[3])


def test_invalid_travel_date_is_not_silently_coerced_to_another_day():
    values = pd.Series(["2026-13-01", "31/02/2027"])
    parsed = parse_travel_dates(values)
    assert parsed.isna().all()
