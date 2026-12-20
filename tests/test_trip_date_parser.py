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


def test_extracts_hyphenated_trip_duration():
    from travel_planner.date_parser import extract_trip_days

    assert extract_trip_days("Plan a 3-day trip from Pune to Goa") == 3
    assert extract_trip_days("Plan a 4 days trip") == 4
    assert extract_trip_days("3 दिन की यात्रा") == 3


def test_rejects_invalid_or_missing_trip_duration():
    from travel_planner.date_parser import extract_trip_days

    assert extract_trip_days("Plan a 0-day trip") is None
    assert extract_trip_days("Plan a 90-day trip") is None
    assert extract_trip_days("Plan a trip to Goa") is None

def test_extracts_duration_from_goa_to_delhi_chat_request():
    from travel_planner.date_parser import extract_trip_days

    assert extract_trip_days("5 din ka goa to delhi trip") == 5
