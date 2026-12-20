import pytest

from tools.flight_tool import parse_route, resolve_location_to_iata


@pytest.mark.parametrize(
    ("query", "expected"),
    [
        ("Find flights from Pune to Tokyo", ("PNQ", "NRT")),
        ("Find flights to Tokyo from Pune", ("PNQ", "NRT")),
        ("Flights from Mumbai", ("BOM", None)),
        ("Flights to Singapore", (None, "SIN")),
        ("DAC to NRT", ("DAC", "NRT")),
    ],
)
def test_parse_route(query, expected):
    assert parse_route(query) == expected


@pytest.mark.parametrize(
    ("location", "expected"),
    [
        ("Pune", "PNQ"),
        ("Bhopal", "BHO"),
        ("Hyderabad", "HYD"),
        ("Tokyo", "NRT"),
        ("Japan", "NRT"),
    ],
)
def test_resolve_location(location, expected):
    assert resolve_location_to_iata(location) == expected


def test_destination_only_does_not_silently_assume_origin(monkeypatch):
    import tools.flight_tool as flight_tool

    monkeypatch.setattr(flight_tool, "API_KEY", "test-key")
    monkeypatch.setattr(flight_tool, "DEFAULT_ORIGIN_IATA", None)

    result = flight_tool.search_flights("Plan a 5-day trip to Japan")
    assert "specify your departure city" in result.lower()
    assert "No default origin is configured" in result


def test_goa_city_name_does_not_resolve_to_genoa_airport_code():
    assert parse_route("Find flights from PNQ to GOA for Goa, India") == ("PNQ", "GOI")


def test_explicit_genoa_is_not_rewritten_to_goa_india():
    assert parse_route("Find flights from PNQ to GOA in Genoa, Italy") == ("PNQ", "GOA")


def test_goa_india_with_country_name_resolves_to_goi():
    assert parse_route("Find flights from Pune to Goa, India") == ("PNQ", "GOI")
    assert resolve_location_to_iata("Goa, India") == "GOI"


def test_genoa_italy_resolves_to_genoa_airport():
    assert resolve_location_to_iata("Genoa, Italy") == "GOA"
