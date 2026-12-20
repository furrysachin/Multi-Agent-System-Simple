import pytest

from travel_planner.budget import extract_provider_cost_lines, summarize_budget, normalize_currency


def test_extracts_cheapest_bus_options_without_summing_alternatives():
    context = {
        "busplease_buses": {
            "status": "bus_results",
            "provider": "BusPlease",
            "origin": "Pune",
            "destination": "Goa",
            "retrieved_at": "2026-12-18T10:00:00Z",
            "search_url": "https://busplease.com/buses/pune/goa",
            "buses": [
                {"operator": "A", "fare_inr": 1200, "book_url": "https://example.com/a"},
                {"operator": "B", "fare_inr": 900, "book_url": "https://example.com/b"},
            ],
        },
        "busplease_return_buses": {
            "status": "bus_results",
            "origin": "Goa",
            "destination": "Pune",
            "buses": [{"operator": "C", "fare_inr": 1000}],
        },
    }

    lines = extract_provider_cost_lines(context)

    assert [line.category for line in lines] == ["outbound_transport", "return_transport"]
    assert [line.amount for line in lines] == [900, 1000]
    assert all(line.scope == "per_person" for line in lines)
    assert lines[0].source_url == "https://example.com/b"
    assert lines[0].provider == "BusPlease"


def test_hotel_extraction_requires_explicit_total_stay_price():
    context = {
        "public_hotel_offers": {
            "status": "public_hotel_results",
            "currency": "INR",
            "retrieved_at": "2026-12-18T10:00:00Z",
            "hotels": [
                {"name": "Nightly only", "price_per_night": 1500},
                {"name": "Option A", "total_price": {"amount": 8000, "currency": "INR"}},
                {"name": "Option B", "total_amount": 7000},
            ],
        }
    }

    lines = extract_provider_cost_lines(context)

    assert len(lines) == 1
    assert lines[0].category == "stay"
    assert lines[0].amount == 7000
    assert lines[0].scope == "group"
    assert lines[0].description.endswith("Option B")


def test_budget_multiplies_per_person_quotes_and_never_fakes_remaining():
    context = {
        "busplease_buses": {
            "status": "bus_results",
            "origin": "Pune",
            "destination": "Goa",
            "buses": [{"fare_inr": 900}],
        },
        "busplease_return_buses": {
            "status": "bus_results",
            "origin": "Goa",
            "destination": "Pune",
            "buses": [{"fare_inr": 1000}],
        },
        "public_hotel_offers": {
            "status": "public_hotel_results",
            "hotels": [{"name": "Stay", "total_price": 7000}],
        },
    }

    lines = extract_provider_cost_lines(context)
    result = summarize_budget(lines, travelers=2, currency="INR", total_budget=20000)

    assert result.group_total == 10800
    assert result.per_person == 5400
    assert result.remaining is None
    assert result.complete is False
    assert set(result.missing_categories) == {"activities", "food", "local_transport"}


def test_ignores_non_live_or_ambiguous_provider_prices():
    context = {
        "busplease_buses": {
            "status": "provider_error",
            "buses": [{"fare_inr": 500}],
        },
        "public_hotel_offers": {
            "status": "public_hotel_results",
            "hotels": [{"name": "Ambiguous", "price": 1500, "price_per_night": 1000}],
        },
    }

    assert extract_provider_cost_lines(context) == []



@pytest.mark.parametrize(
    ("symbol", "expected"),
    [("₹", "INR"), ("$", "USD"), ("€", "EUR"), ("¥", "JPY"), ("inr", "INR")],
)
def test_currency_symbols_are_normalized(symbol, expected):
    assert normalize_currency(symbol) == expected


def test_flight_quote_is_displayed_but_not_summed_when_scope_is_ambiguous():
    context = {
        "public_flight_fares": {
            "status": "public_fare_results",
            "currency": "INR",
            "return_date": "2027-01-10",
            "retrieved_at": "2026-12-20T10:00:00Z",
            "flights": [
                {"price": 5200, "offers": [{"url": "https://example.com/flight"}]},
                {"price": 6100, "offers": []},
            ],
        }
    }
    lines = extract_provider_cost_lines(context)
    assert len(lines) == 1
    assert lines[0].category == "round_trip_transport"
    assert lines[0].amount == 5200
    assert lines[0].scope == "unknown"
    summary = summarize_budget(lines, travelers=2, currency="INR", total_budget=25000)
    assert summary.group_total is None
    assert summary.remaining is None
    assert "outbound_transport" in summary.missing_categories
    assert "return_transport" in summary.missing_categories
    assert "round_trip_transport" not in summary.missing_categories
