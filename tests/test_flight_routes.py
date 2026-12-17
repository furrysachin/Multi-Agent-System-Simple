import pytest

from tools.flight_tool import parse_route, resolve_location_to_iata


@pytest.mark.parametrize(
    ("query", "expected"),
    [
        ("Find flights from Pune to Tokyo", ("PNQ", "NRT")),
        ("Plan a 4-day trip from Pune to Goa, India for 2 people", ("PNQ", "GOI")),
        ("Find flights to Tokyo from Pune", ("PNQ", "NRT")),
        ("Flights from Mumbai", ("BOM", None)),
        ("Flights to Singapore", (None, "SIN")),
        ("DAC to NRT", ("DAC", "NRT")),
        ("GOA to PNQ", ("GOA", "PNQ")),
        ("Goa to Pune", ("GOI", "PNQ")),
    ],
)
def test_parse_route(query, expected):
    assert parse_route(query) == expected


@pytest.mark.parametrize(
    ("location", "expected"),
    [
        ("Pune", "PNQ"),
        ("Goa", "GOI"),
        ("goa", "GOI"),
        ("GOA", "GOA"),
        ("Goa, India", "GOI"),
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
