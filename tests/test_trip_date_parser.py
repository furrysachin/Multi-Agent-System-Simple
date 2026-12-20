from travel_planner.date_parser import extract_trip_dates


def test_extracts_iso_round_trip_dates():
    assert extract_trip_dates("Travel from Delhi to Goa 2026-12-17 to 2026-12-21") == [
        "2026-12-17", "2026-12-21"
    ]


def test_extracts_indian_numeric_dates_day_first():
    assert extract_trip_dates("Trip dates 17/12/2026 and 21/12/2026") == [
        "2026-12-17", "2026-12-21"
    ]


def test_extracts_month_name_dates():
    assert extract_trip_dates("Arrive Dec 17, 2026 and leave 21 December 2026") == [
        "2026-12-17", "2026-12-21"
    ]


def test_ignores_dates_without_year_instead_of_guessing():
    assert extract_trip_dates("Travel December 17 to December 21") == []


def test_ignores_invalid_calendar_date():
    assert extract_trip_dates("Depart 2026-02-30 and return 2026-03-02") == [
        "2026-03-02"
    ]



def test_extracts_non_airport_city_route_for_bus_search():
    from travel_planner.date_parser import extract_city_route

    assert extract_city_route("Find buses from Achanta to Addanki on 2027-01-10") == (
        "Achanta", "Addanki"
    )


def test_city_route_is_optional_when_no_from_to_phrase():
    from travel_planner.date_parser import extract_city_route

    assert extract_city_route("Plan a trip to Goa") is None


from datetime import date
import pytest

from travel_planner.date_parser import resolve_trip_window


def test_five_days_starting_on_fifth_returns_on_tenth():
    window = resolve_trip_window("Plan a 5-day trip from Pune to Goa from 5th for 5 days", today=date(2027, 1, 1))
    assert window["departure_date"] == "2027-01-05"
    assert window["return_date"] == "2027-01-10"
    assert window["days"] == 5
    assert window["nights"] == 5


def test_yearless_day_rolls_forward_to_next_month():
    window = resolve_trip_window("Trip from 5th for 5 days", today=date(2027, 1, 20))
    assert window["departure_date"] == "2027-02-05"
    assert window["return_date"] == "2027-02-10"


def test_month_name_without_year_resolves_next_occurrence():
    window = resolve_trip_window("Start 5 January for 5 days", today=date(2026, 12, 20))
    assert window["departure_date"] == "2027-01-05"
    assert window["return_date"] == "2027-01-10"


def test_explicit_start_and_return_dates_determine_duration():
    window = resolve_trip_window("Travel 2027-01-05 to 2027-01-10", today=date(2026, 12, 20))
    assert window["days"] == 5
    assert window["return_date"] == "2027-01-10"


def test_rejects_return_date_before_or_equal_to_departure():
    with pytest.raises(ValueError):
        resolve_trip_window("Travel 2027-01-10 to 2027-01-05", today=date(2026, 12, 20))


def test_duration_without_start_does_not_guess_a_date():
    window = resolve_trip_window("Plan a 5-day trip from Pune to Goa", today=date(2026, 12, 20))
    assert window["departure_date"] is None
    assert window["return_date"] is None
    assert window["days"] == 5


def test_hindi_day_of_month_phrase_is_supported():
    window = resolve_trip_window("5 tareekh se 5 din ka trip", today=date(2027, 1, 1))
    assert window["departure_date"] == "2027-01-05"
    assert window["return_date"] == "2027-01-10"


def test_month_first_yearless_date_resolves_next_year():
    window = resolve_trip_window("January 5 for 5 days", today=date(2026, 12, 20))
    assert window["departure_date"] == "2027-01-05"
    assert window["return_date"] == "2027-01-10"


def test_february_29_resolves_to_next_leap_year():
    window = resolve_trip_window("29 February for 2 days", today=date(2027, 3, 1))
    assert window["departure_date"] == "2028-02-29"
    assert window["return_date"] == "2028-03-02"
