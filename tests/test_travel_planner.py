import pytest
from travel_planner.budget import summarize_budget
from travel_planner.schemas import CostLine
from travel_planner.research import build_research_queries
from travel_planner.quality import validate_sources, find_unsupported_prices

def test_group_and_per_person_budget_are_normalized():
    items = [
        CostLine(category="outbound_transport", description="bus", amount=1000, scope="per_person"),
        CostLine(category="return_transport", description="bus", amount=1000, scope="per_person"),
        CostLine(category="stay", description="room", amount=6000, scope="group"),
        CostLine(category="food", description="meals", amount=3000, scope="per_person"),
        CostLine(category="local_transport", description="metro", amount=500, scope="per_person"),
        CostLine(category="activities", description="tickets", amount=1000, scope="group"),
    ]
    result = summarize_budget(items, travelers=3, currency="INR", total_budget=25000)
    assert result.group_total == 23500
    assert result.per_person == pytest.approx(7833.33, abs=0.01)
    assert result.remaining == 1500
    assert result.complete is True

def test_missing_costs_do_not_fake_remaining_budget():
    result = summarize_budget([], travelers=2, currency="INR", total_budget=50000)
    assert result.group_total is None
    assert result.remaining is None
    assert result.complete is False
    assert "stay" in result.missing_categories

def test_research_queries_are_specialized():
    queries = build_research_queries("Delhi", "Goa", "2027-01-10 to 2027-01-15", 3)
    assert set(queries) == {"accommodation", "transport", "food", "sightseeing"}
    assert "Delhi" in queries["transport"]
    assert "Goa" in queries["food"]
    assert all("India" in query for query in queries.values())

def test_sources_deduplicate_and_require_http_url():
    result = validate_sources([
        {"title": "official", "url": "https://example.com"},
        {"title": "duplicate", "url": "https://example.com"},
        {"title": "invalid", "url": "javascript:alert(1)"},
    ])
    assert len(result) == 1
    assert result[0]["evidence_type"] == "web_research"

def test_price_guard_detects_unbacked_price():
    assert find_unsupported_prices("Hotel costs ₹5,000", "Some hotel info") == ["₹5,000"]


def test_evidence_normalization_accepts_mixed_provider_shapes():
    from travel_planner.quality import build_evidence_text

    evidence = build_evidence_text(
        "flight source",
        {"hotel": {"price": "INR 4200"}},
        [{"train": "express"}],
        None,
    )
    assert "flight source" in evidence
    assert '"price": "INR 4200"' in evidence
    assert '"train": "express"' in evidence


def test_compact_evidence_bounds_prompt_size_and_marks_truncation():
    from travel_planner.quality import compact_evidence

    result = compact_evidence({"payload": "x" * 5000}, max_chars=100)
    assert len(result) < 250
    assert "truncated" in result
    assert "full evidence retained for verification" in result


def test_price_verifier_uses_normalized_dict_evidence():
    from travel_planner.quality import build_evidence_text

    evidence = build_evidence_text({"hotel": {"displayed_price": "₹4,200"}})
    assert find_unsupported_prices("Hotel price ₹4,200", evidence) == []


def test_budget_extracts_cheapest_numeric_provider_quotes_without_summing_options():
    from travel_planner.budget import extract_provider_cost_lines

    context = {
        "busplease_buses": {
            "status": "bus_results",
            "buses": [
                {"operator": "Bus A", "fare_inr": 650, "book_url": "https://example.com/a"},
                {"operator": "Bus B", "fare_inr": 550, "book_url": "https://example.com/b"},
            ],
        },
        "busplease_return_buses": {
            "status": "bus_results",
            "buses": [{"operator": "Bus C", "fare_inr": 700}],
        },
        "indian_trains": {
            "status": "schedule_results",
            "trains": [{"name": "Train A", "fare": "₹400"}],
        },
        "public_hotel_offers": {
            "status": "public_hotel_results",
            "hotels": [
                {"name": "Hotel A", "price": {"amount": 8000, "currency": "INR"}},
                {"name": "Hotel B", "price": {"amount": 7000, "currency": "INR"}},
            ],
        },
        "restaurants": {
            "status": "place_results",
            "places": [{"name": "Cafe", "price_level": 2}],
        },
    }

    lines = extract_provider_cost_lines(context)
    by_category = {line.category: line for line in lines}
    assert by_category["outbound_transport"].amount == 400
    assert by_category["return_transport"].amount == 700
    assert by_category["stay"].amount == 7000
    assert by_category["stay"].scope == "group"
    assert "food" not in by_category


def test_budget_counts_one_way_flight_group_quote_but_not_unsplittable_round_trip():
    from travel_planner.budget import extract_provider_cost_lines

    one_way = extract_provider_cost_lines({
        "public_flight_fares": {
            "status": "public_fare_results",
            "return_date": None,
            "flights": [{"airline": "Example Air", "price": {"raw": 5200, "currency": "INR"}}],
        }
    })
    assert len(one_way) == 1
    assert one_way[0].category == "outbound_transport"
    assert one_way[0].scope == "group"
    assert one_way[0].amount == 5200

    round_trip = extract_provider_cost_lines({
        "public_flight_fares": {
            "status": "public_fare_results",
            "return_date": "2027-01-10",
            "flights": [{"airline": "Example Air", "price": {"raw": 8200, "currency": "INR"}}],
        }
    })
    assert round_trip == []


def test_provider_failure_does_not_discard_other_provider_results(monkeypatch):
    from travel_planner import providers

    def fail(*args, **kwargs):
        raise RuntimeError("flight provider temporarily unavailable")

    monkeypatch.setattr(providers, "search_public_flight_fares", fail)
    monkeypatch.setattr(
        providers, "search_public_hotel_offers",
        lambda *args, **kwargs: {"status": "public_hotel_results", "hotels": [{"name": "Beach Hotel"}]},
    )
    monkeypatch.setattr(providers, "search_indian_trains", lambda *args, **kwargs: {"status": "no_trains_found"})
    monkeypatch.setattr(providers, "get_weather", lambda *args, **kwargs: {"status": "unavailable"})
    monkeypatch.setattr(providers, "get_road_route", lambda *args, **kwargs: {"status": "unavailable"})
    monkeypatch.setattr(providers, "get_google_maps_route", lambda *args, **kwargs: {"status": "unavailable"})
    monkeypatch.setattr(providers, "search_google_maps_places", lambda *args, **kwargs: {"status": "no_places_found"})
    monkeypatch.setattr(providers, "get_places", lambda *args, **kwargs: {"status": "not_configured"})
    monkeypatch.setattr(providers, "search_amadeus_test_fares", lambda *args, **kwargs: {"status": "not_configured"})
    monkeypatch.setattr(providers, "search_amadeus_test_hotels", lambda *args, **kwargs: {"status": "not_configured"})

    result = providers.collect_free_travel_context(
        origin="Pune", destination="Goa, India", departure_date="2027-01-05",
        travelers=2, origin_iata="PNQ", destination_iata="GOI",
        return_date="2027-01-10",
    )

    assert result["public_flight_fares"]["status"] == "provider_error"
    assert result["public_hotel_offers"]["status"] == "public_hotel_results"


def test_budget_counts_only_explicit_date_specific_booking_total_price():
    from travel_planner.budget import extract_provider_cost_lines

    lines = extract_provider_cost_lines({
        "booking_rapidapi_hotels": {
            "status": "booking_hotel_results",
            "check_in": "2027-01-10",
            "check_out": "2027-01-13",
            "adults": 2,
            "rooms": 1,
            "currency": "INR",
            "hotels": [
                {"name": "Goa Beach Hotel", "total_price": 9000, "currency": "INR"},
                {"name": "Second Hotel", "total_price": 11000, "currency": "INR"},
            ],
        },
        "tripadvisor_rapidapi_hotels": {
            "status": "tripadvisor_hotel_results",
            "hotels": [{"name": "Ambiguous Offer", "price_range": "₹5,000-₹8,000"}],
        },
    })
    stay = next(item for item in lines if item.category == "stay")
    assert stay.amount == 9000
    assert stay.scope == "group"
    assert "Booking.com" in stay.description


def test_budget_never_counts_web_search_price_snippets():
    from travel_planner.budget import extract_provider_cost_lines

    result = extract_provider_cost_lines({
        "web_research_fallback": {
            "hotel_api_agent": {
                "status": "web_results",
                "results": [{"title": "Hotel", "snippet": "₹3,500 per night"}],
            }
        }
    })
    assert result == []


def test_budget_extracts_return_train_fare_as_return_transport():
    from travel_planner.budget import extract_provider_cost_lines

    result = extract_provider_cost_lines({
        "indian_return_trains": {
            "status": "schedule_results",
            "trains": [{"name": "Return Express", "fare": "₹650"}],
        }
    })
    assert len(result) == 1
    assert result[0].category == "return_transport"
    assert result[0].amount == 650


def test_budget_preserves_booking_provider_currency_instead_of_assuming_inr():
    from travel_planner.budget import extract_provider_cost_lines, summarize_budget

    lines = extract_provider_cost_lines({
        "booking_rapidapi_hotels": {
            "status": "booking_hotel_results",
            "currency": "USD",
            "hotels": [{"name": "Hotel", "total_price": 100, "currency": "USD"}],
        }
    })
    stay = next(item for item in lines if item.category == "stay")
    assert stay.currency == "USD"
    summary = summarize_budget(lines, travelers=2, currency="INR", total_budget=20000)
    assert summary.remaining is None
    assert "stay" in summary.missing_categories


def test_specialist_fallback_skips_search_when_structured_apis_are_complete():
    from travel_planner.research import specialist_missing_categories

    provider = {
        "public_hotel_offers": {"status": "public_hotel_results"},
        "public_flight_fares": {"status": "public_fare_results"},
        "indian_trains": {"status": "schedule_results"},
        "indian_return_trains": {"status": "schedule_results"},
        "busplease_buses": {"status": "bus_results"},
        "busplease_return_buses": {"status": "bus_results"},
        "restaurants": {"status": "place_results"},
        "cafes": {"status": "place_results"},
        "attractions": {"status": "place_results"},
    }
    for agent in ("accommodation", "transport", "food", "sightseeing"):
        assert specialist_missing_categories(agent, provider, "2027-01-13") == []


def test_specialist_fallback_searches_only_missing_transport_directions():
    from travel_planner.research import specialist_missing_categories

    provider = {
        "public_flight_fares": {"status": "public_fare_results"},
        "indian_trains": {"status": "schedule_results"},
        "busplease_buses": {"status": "bus_results"},
        "indian_return_trains": {"status": "not_configured"},
        "busplease_return_buses": {"status": "provider_error"},
    }
    missing = specialist_missing_categories("transport", provider, "2027-01-13")
    assert missing == [
        "return Indian Railways schedules and indicative fares",
        "return intercity bus schedules and provider-listed fares",
    ]


def test_specialist_fallback_searches_only_missing_food_category():
    from travel_planner.research import specialist_missing_categories

    missing = specialist_missing_categories("food", {
        "restaurants": {"status": "place_results"},
        "cafes": {"status": "not_configured"},
    })
    assert missing == ["cafes"]



def test_missing_itinerary_days_detects_every_omitted_day():
    from travel_planner.quality import missing_itinerary_days

    draft = "## 1. Snapshot\\n\\n### Day 1 — arrival\\nPlan\\n\\n### Day 3 — beaches\\nPlan"
    assert missing_itinerary_days(draft, 5) == [2, 4, 5]


def test_missing_itinerary_days_accepts_complete_five_day_report():
    from travel_planner.quality import missing_itinerary_days

    draft = "\\n".join(f"### Day {day} — date not provided — Goa" for day in range(1, 6))
    assert missing_itinerary_days(draft, 5) == []
