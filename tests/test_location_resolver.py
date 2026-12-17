from travel_planner.location_resolver import select_geocoding_result, split_location_query
from travel_planner.date_parser import extract_city_route


def test_goa_prefers_india_over_genoa():
    rows = [
        {"name": "Genova", "admin1": "Liguria", "country": "Italy", "country_code": "IT", "latitude": 44.4, "longitude": 8.9},
        {"name": "Goa", "admin1": "Goa", "country": "India", "country_code": "IN", "latitude": 15.3, "longitude": 74.1},
    ]
    result = select_geocoding_result("Goa", rows)
    assert result is not None
    assert result["country_code"] == "IN"


def test_explicit_country_wins_over_default_india_preference():
    rows = [
        {"name": "Goa", "admin1": "Goa", "country": "India", "country_code": "IN"},
        {"name": "Goa", "admin1": "Somewhere", "country": "Italy", "country_code": "IT"},
    ]
    result = select_geocoding_result("Goa, Italy", rows)
    assert result is not None
    assert result["country_code"] == "IT"


def test_state_qualifier_disambiguates_city():
    rows = [
        {"name": "Aurangabad", "admin1": "Bihar", "country": "India", "country_code": "IN"},
        {"name": "Aurangabad", "admin1": "Maharashtra", "country": "India", "country_code": "IN"},
    ]
    result = select_geocoding_result("Aurangabad, Maharashtra, India", rows)
    assert result is not None
    assert result["admin1"] == "Maharashtra"


def test_split_location_query_keeps_place_and_qualifiers():
    assert split_location_query("Pune, Maharashtra, India") == ("Pune", "IN", "maharashtra")



def test_city_route_supports_concise_city_to_city_prompt():
    assert extract_city_route("Pune to Goa for 2 people") == ("Pune", "Goa")


def test_city_route_supports_reverse_to_from_prompt():
    assert extract_city_route("Plan a trip to Goa from Pune for 2 people") == ("Pune", "Goa")
