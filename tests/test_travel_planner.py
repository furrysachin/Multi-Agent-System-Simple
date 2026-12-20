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


def test_evidence_to_text_handles_strings_dicts_lists_and_none():
    from travel_planner.quality import evidence_to_text

    assert evidence_to_text("plain evidence") == "plain evidence"
    assert '"fare": 1200' in evidence_to_text({"fare": 1200})
    assert '"name": "Goa"' in evidence_to_text([{"name": "Goa"}])
    assert evidence_to_text(None) == ""


def test_verification_evidence_serialization_preserves_price_searchability():
    from travel_planner.quality import evidence_to_text

    evidence = evidence_to_text({"provider": "Example", "fare": "₹1,200"})
    assert "₹1,200" in evidence
    assert find_unsupported_prices("Bus fare ₹1,200", evidence) == []


def test_research_agent_prompts_enforce_single_responsibility():
    queries = build_research_queries("Pune", "Goa", "2027-01-05 to 2027-01-10", 2)
    assert "OUT OF SCOPE / FORBIDDEN" in queries["food"]
    assert "invented dish or menu prices" in queries["food"]
    assert "hotel rates" in queries["transport"]
    assert "restaurant menus" in queries["sightseeing"]


# Regression coverage for the Goa (India) / GOA (Genoa, Italy) homonym.
def test_natural_language_pune_to_goa_resolves_indian_airports():
    from tools.flight_tool import parse_route
    from travel_planner.date_parser import extract_city_route

    query = "Plan a 5-day trip from Pune to Goa for 2 people with budget ₹25,000"
    assert extract_city_route(query) == ("Pune", "Goa")
    assert parse_route(query) == ("PNQ", "GOI")


def test_goa_airport_code_is_not_used_for_explicit_goa_india_destination():
    from tools.flight_tool import parse_route

    # Uppercase destination wording must still select Goa's Indian airport,
    # never GOA (Genoa, Italy).
    assert parse_route("Flights from Pune to GOA in India") == ("PNQ", "GOI")
