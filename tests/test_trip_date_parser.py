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


def test_infers_year_for_upcoming_month_name_dates():
    from datetime import date

    assert extract_trip_dates("Travel December 27 to December 30", reference_date=date(2026, 12, 20)) == [
        "2026-12-27", "2026-12-30"
    ]


def test_infers_year_across_new_year_in_hinglish_range():
    from datetime import date

    assert extract_trip_dates("27 december se 5 jan tak", reference_date=date(2026, 12, 20)) == [
        "2026-12-27", "2027-01-05"
    ]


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



def test_extracts_goa_to_delhi_route_from_hinglish_request():
    from travel_planner.date_parser import extract_city_route
    from tools.flight_tool import parse_route

    query = "5 din ka goa to delhi trip"
    assert extract_city_route(query) == ("goa", "delhi")
    assert parse_route(query) == ("GOI", "DEL")


def test_flight_status_results_exclude_mismatched_route(monkeypatch):
    from tools import flight_tool

    class FakeResponse:
        def json(self):
            return {
                "data": [
                    {
                        "departure": {"iata": "ZZE", "airport": "Zangilan"},
                        "arrival": {"iata": "DEL", "airport": "Delhi"},
                        "airline": {"name": "Wrong route"},
                    }
                ]
            }

    monkeypatch.setattr(flight_tool, "API_KEY", "test-key")
    monkeypatch.setattr(flight_tool.requests, "get", lambda *args, **kwargs: FakeResponse())

    result = flight_tool.search_flights("5 din ka goa to delhi trip")
    assert "GOI to DEL" in result
    assert "none matched the requested route" in result
    assert "ZZE" not in result



def test_reverse_route_is_parsed_before_natural_city_route():
    from tools.flight_tool import parse_route

    assert parse_route("Find flights to Tokyo from Pune") == ("PNQ", "NRT")


def test_natural_route_does_not_capture_generic_trip_prompt_as_origin():
    from travel_planner.date_parser import extract_city_route

    assert extract_city_route("Plan a trip to Goa") is None
    assert extract_city_route("Goa to Delhi") == ("Goa", "Delhi")
    assert extract_city_route("5 din ka Goa to Delhi trip") == ("Goa", "Delhi")



def test_extracts_route_after_date_phrase_and_hinglish_prompt_verbs():
    from travel_planner.date_parser import extract_city_route
    from tools.flight_tool import parse_route

    query = "27 december se 5 jan tak ka trip banao delhi to pune"
    assert extract_city_route(query) == ("delhi", "pune")
    assert parse_route(query) == ("DEL", "PNQ")


def test_extracts_traveler_count_with_parenthesized_plural():
    from travel_planner.date_parser import extract_traveler_count

    assert extract_traveler_count("Pune to Goa for 2 travelers") == 2
    assert extract_traveler_count("Pune to Goa | 1 traveler(s) | 4 days") == 1
    assert extract_traveler_count("Trip for 3 people") == 3


def test_route_parser_stops_at_pipe_delimited_trip_metadata():
    from travel_planner.date_parser import extract_city_route

    assert extract_city_route("Pune to Zangilan | 4 days | 2 travelers") == ("Pune", "Zangilan")
