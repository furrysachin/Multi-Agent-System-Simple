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



def test_concise_city_route_is_supported():
    from travel_planner.date_parser import extract_city_route

    assert extract_city_route("Pune to Goa for 2 people") == ("Pune", "Goa")


def test_instruction_phrase_is_not_mistaken_for_route_origin():
    from travel_planner.date_parser import extract_city_route

    assert extract_city_route("Plan a trip to Goa") is None


def test_reverse_city_route_is_supported():
    from travel_planner.date_parser import extract_city_route

    assert extract_city_route("Plan a trip to Goa from Pune for 2 people") == ("Pune", "Goa")
