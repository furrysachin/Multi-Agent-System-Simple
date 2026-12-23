from travel_planner.date_parser import extract_city_route, extract_trip_dates
from travel_planner.destinations import (
    destination_identity_matches,
    filter_destination_records,
    flight_record_matches_destination,
    route_identity_matches,
    station_identity_matches,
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
    assert flight_record_matches_destination(
        {"legs": [{"destination": {"name": "Goa", "country": "India"}}]}, "GOI"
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



def test_skyscanner_flight_adapter_rejects_wrong_arrival_airport(monkeypatch):
    from travel_planner import providers

    monkeypatch.setenv("APISH_API_KEY", "test-key")
    monkeypatch.setattr(providers, "_apish_get", lambda *args, **kwargs: {
        "itineraries": [
            {"legs": [{"destination": {"iata": "GOA", "city": "Genoa"}}]},
            {"legs": [{"destination": {"iata": "GOI", "city": "Goa"}}]},
        ],
        "currency": "INR",
    })
    result = providers.search_public_flight_fares("PNQ", "GOI", "2027-01-05", None, 2)
    assert result["status"] == "public_fare_results"
    assert len(result["flights"]) == 1
    assert result["flights"][0]["legs"][0]["destination"]["iata"] == "GOI"
    assert result["rejected_destination_records"] == 1


def test_hotel_adapter_rejects_genoa_address(monkeypatch):
    from travel_planner import providers

    monkeypatch.setenv("APISH_API_KEY", "test-key")
    monkeypatch.setattr(providers, "_apish_get", lambda *args, **kwargs: {
        "hotels": [
            {"name": "Wrong Hotel", "address": "Genoa, Liguria, Italy"},
            {"name": "Goa Hotel", "address": "Calangute, Goa, India"},
        ],
        "currency": "INR",
    })
    result = providers.search_public_hotel_offers("Goa", "2027-01-05", "2027-01-10", 2)
    assert result["status"] == "public_hotel_results"
    assert [hotel["name"] for hotel in result["hotels"]] == ["Goa Hotel"]
    assert result["rejected_destination_records"] == 1


def test_goa_geocoding_is_constrained_to_india(monkeypatch):
    from travel_planner import providers

    captured = {}

    def fake_get(url, params):
        captured.update(params)
        return {"results": [
            {"name": "Genoa", "country": "Italy", "country_code": "IT", "latitude": 44.4, "longitude": 8.9},
            {"name": "Goa", "country": "India", "country_code": "IN", "latitude": 15.5, "longitude": 73.8},
        ]}

    monkeypatch.setattr(providers, "_get", fake_get)
    providers.geocode_city.cache_clear()
    location = providers.geocode_city("Goa")
    providers.geocode_city.cache_clear()
    assert captured["countryCode"] == "IN"
    assert location is not None
    assert "Goa" in location[2]



def test_goa_train_station_names_are_accepted_but_genoa_is_rejected():
    assert station_identity_matches({"name": "Madgaon Junction", "state": "Goa"}, "Goa, India")
    assert station_identity_matches({"name": "Vasco Da Gama", "country": "India"}, "Goa, India")
    assert not station_identity_matches({"name": "Genoa Piazza Principe", "country": "Italy"}, "Goa, India")


def test_bus_route_identity_rejects_genoa_as_goa():
    assert route_identity_matches("Pune", "Goa, India", "Pune", "Goa")
    assert not route_identity_matches("Pune", "Goa, India", "Pune", "Genoa, Italy")
    assert not route_identity_matches("Pune", "Goa, India", "Pune", "Goa, Italy")



def test_google_places_adapter_discards_foreign_destination_records(monkeypatch):
    from travel_planner import providers

    monkeypatch.setenv("APISH_API_KEY", "test-key")
    monkeypatch.setattr(providers, "_apish_get", lambda *args, **kwargs: {
        "places": [
            {"name": "Wrong Restaurant", "address": "Genoa, Italy"},
            {"name": "Goa Restaurant", "address": "Panaji, Goa, India"},
        ]
    })
    result = providers.search_google_maps_places("Goa", "restaurants")
    assert result["status"] == "place_results"
    assert [place["name"] for place in result["places"]] == ["Goa Restaurant"]
    assert result["rejected_destination_records"] == 1



def test_goa_flight_search_falls_back_to_goa_mopa_airport(monkeypatch):
    from travel_planner import providers

    calls = []
    monkeypatch.setenv("APISH_API_KEY", "test-key")

    def fake_get(path, params):
        calls.append(dict(params))
        if params["destination"] == "GOI":
            return {"itineraries": [], "credits_used": 1}
        return {
            "itineraries": [{"legs": [{"destination": {"iata": "GOX"}}]}],
            "credits_used": 2,
            "currency": "INR",
        }

    monkeypatch.setattr(providers, "_apish_get", fake_get)
    result = providers.search_public_flight_fares("PNQ", "GOI", "2027-01-05", None, 2)
    assert [call["destination"] for call in calls] == ["GOI", "GOX"]
    assert result["status"] == "public_fare_results"
    assert result["searched_destination"] == "GOX"
    assert result["api_calls"] == 2
    assert result["credits_used"] == 3


def test_india_destination_requires_country_or_indian_domain_evidence():
    from travel_planner.destinations import destination_identity_matches

    assert destination_identity_matches(
        {"name": "Pune Hotel", "country_code": "IN"}, "Pune, India"
    )
    assert destination_identity_matches(
        {"name": "Pune Hotel", "url": "https://example.in/hotel"}, "Pune, India"
    )
    assert not destination_identity_matches(
        {"name": "Pune Hotel", "country": "USA"}, "Pune, India"
    )
