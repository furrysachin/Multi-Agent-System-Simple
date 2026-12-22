from travel_planner.date_parser import extract_city_route, extract_trip_dates
from travel_planner.destinations import (
    destination_identity_matches,
    filter_destination_records,
    flight_record_matches_destination,
)
from tools.flight_tool import parse_route, resolve_location_to_iata


def test_goa_city_name_wins_over_ambiguous_iata_code():
    assert resolve_location_to_iata("Goa") == "GOI"
    assert resolve_location_to_iata("GOA") == "GOI"
    assert parse_route("Pune to Goa, 5 days") == ("PNQ", "GOI")
    assert parse_route("Pune to GOA for 5 days") == ("PNQ", "GOI")


def test_city_route_extraction_supports_with_and_without_from():
    assert extract_city_route("Plan a 5-day trip from Pune to Goa") == ("Pune", "Goa")
    assert extract_city_route("Pune to Goa for 5 days") == ("Pune", "Goa")


def test_genoa_italy_provider_record_is_rejected_for_goa():
    record = {"name": "Hotel Example", "address": "Genoa, Liguria, Italy", "country": "Italy"}
    assert destination_identity_matches(record, "Goa, India") is False
    accepted, rejected = filter_destination_records([record], "Goa, India")
    assert accepted == []
    assert rejected == 1


def test_goa_india_provider_record_is_accepted():
    record = {"name": "Beach Hotel", "address": "Calangute, Goa, India", "country": "India"}
    assert destination_identity_matches(record, "Goa, India") is True


def test_flight_arrival_must_match_goa_airport_candidates():
    assert flight_record_matches_destination(
        {"legs": [{"destination": {"iata": "GOI"}}]}, "GOI"
    )
    assert flight_record_matches_destination(
        {"legs": [{"arrival": {"iata": "GOX"}}]}, "GOI"
    )
    assert not flight_record_matches_destination(
        {"legs": [{"destination": {"iata": "GOA", "city": "Genoa"}}]}, "GOI"
    )
    assert not flight_record_matches_destination(
        {"legs": [{"origin": {"iata": "PNQ"}}]}, "GOI"
    )


def test_missing_destination_identity_fails_closed():
    assert destination_identity_matches({"name": "Hotel without location"}, "Goa, India") is False



def test_compact_inclusive_date_range_extracts_both_dates():
    assert extract_trip_dates("Pune to Goa, 5–10 January 2027") == ["2027-01-05", "2027-01-10"]
    assert extract_trip_dates("Goa trip Jan 5-10, 2027") == ["2027-01-05", "2027-01-10"]



def test_reverse_route_and_destination_only_prompt_are_not_misparsed():
    assert parse_route("Find flights to Tokyo from Pune") == ("PNQ", "NRT")
    assert extract_city_route("Plan a trip to Goa") is None
