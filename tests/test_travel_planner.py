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


def test_evidence_to_text_accepts_mixed_provider_payloads():
    from travel_planner.quality import evidence_to_text

    evidence = evidence_to_text("flight research", {"status": "ok", "fare": 1200}, None)
    assert "flight research" in evidence
    assert "'fare': 1200" in evidence


def test_writer_error_diagnostic_includes_status_without_dumping_body():
    from travel_planner.quality import describe_writer_error

    class FakeAPIError(Exception):
        status_code = 429
        body = {"error": {"code": "rate_limit_exceeded", "message": "private request details"}}

    diagnostic = describe_writer_error(FakeAPIError())
    assert "HTTP 429" in diagnostic
    assert "code=rate_limit_exceeded" in diagnostic
    assert "private request details" not in diagnostic


def test_compact_writer_input_caps_large_evidence_and_marks_truncation():
    from travel_planner.quality import compact_writer_input

    compact = compact_writer_input({"payload": "x" * 5000}, max_chars=200)
    assert len(compact) == 200
    assert compact.endswith("…[truncated]")


def test_compact_writer_input_preserves_small_structured_evidence():
    from travel_planner.quality import compact_writer_input

    compact = compact_writer_input({"status": "ok", "fare": 1200}, max_chars=200)
    assert '"status":"ok"' in compact
    assert '"fare":1200' in compact


def test_extract_writer_text_accepts_text_and_rejects_empty_content():
    from travel_planner.quality import extract_writer_text

    assert extract_writer_text("  Itinerary ready  ") == "Itinerary ready"
    assert extract_writer_text([{"type": "text", "text": "Day 1"}, {"type": "text", "text": "Day 2"}]) == "Day 1\nDay 2"
    assert extract_writer_text("") == ""
    assert extract_writer_text([]) == ""


def test_writer_model_candidates_are_unique_and_skip_primary():
    from travel_planner.quality import writer_model_candidates

    assert writer_model_candidates("deepseek-v4.1-flash-1017", "deepseek-v4.1-flash-1017,claude-haiku-5.5,claude-haiku-5.5, glm-5.3-flash,grok-4.7") == [
        "claude-haiku-5.5",
        "glm-5.3-flash",
        "grok-4.7",
    ]


def test_writer_model_candidates_do_not_invent_non_freemodel_fallbacks():
    from travel_planner.quality import writer_model_candidates

    assert writer_model_candidates("deepseek-v4.1-flash-1017") == []



def test_writer_model_candidates_blank_setting_keeps_only_configured_primary():
    from travel_planner.quality import writer_model_candidates

    assert writer_model_candidates("deepseek-v4.1-flash-1017", "") == []


def test_writer_error_diagnostic_exposes_safe_model_failure_summary():
    from travel_planner.quality import describe_writer_error

    error = RuntimeError(
        "All itinerary writer models failed "
        "(deepseek-v4.1-flash-1017: APITimeoutError, "
        "claude-haiku-5.5: RateLimitError, glm-5.3-flash: APITimeoutError)."
    )
    diagnostic = describe_writer_error(error)
    assert "deepseek-v4.1-flash-1017: APITimeoutError" in diagnostic
    assert "claude-haiku-5.5: RateLimitError" in diagnostic


def test_writer_error_diagnostic_does_not_expose_arbitrary_runtime_message():
    from travel_planner.quality import describe_writer_error

    diagnostic = describe_writer_error(RuntimeError("sensitive prompt content"))
    assert "sensitive prompt content" not in diagnostic
    assert diagnostic == "RuntimeError"

def test_writer_value_error_diagnostic_is_actionable_and_redacts_credentials():
    from travel_planner.quality import describe_writer_error

    diagnostic = describe_writer_error(
        ValueError("Unsupported model parameter; api_key=secret123 Bearer token123")
    )
    assert "ValueError" in diagnostic
    assert "Unsupported model parameter" in diagnostic
    assert "secret123" not in diagnostic
    assert "token123" not in diagnostic
    assert "[REDACTED]" in diagnostic



def test_research_fallback_uses_structured_evidence_without_raw_payloads():
    from travel_planner.quality import build_research_fallback

    report = build_research_fallback({
        "request_context": {
            "origin_city": "Pune", "destination_city": "Goa",
            "departure_date": "2027-01-05", "return_date": "2027-01-07",
            "days": 3, "nights": 2, "travelers": 2,
        },
        "live_provider_context": {
            "attractions": {"status": "place_results", "provider": "Maps",
                            "places": [{"name": "Fort Aguada", "address": "Candolim, Goa"}]},
            "restaurants": {"status": "place_results", "provider": "Maps",
                            "places": [{"name": "Fisherman's Wharf", "address": "Cavelossim, Goa"}]},
        },
        "flight_results": {"status": "no_fares_found", "provider": "Skyscanner"},
        "transport_results": '{"transport_results":"raw JSON must never be shown"}',
    })
    assert "# Pune → Goa" in report
    assert "### Day 1 — Goa — 2027-01-05" in report
    assert "### Day 3 — Goa — 2027-01-07" in report
    assert "Fort Aguada" in report
    assert "Fisherman's Wharf" in report
    assert "## 11. Sources and Verification" in report
    assert "raw JSON must never be shown" not in report
    assert "https://" not in report
    assert "Not available" not in report



def test_fallback_renders_structured_transport_without_status_feed_or_urls():
    from travel_planner.quality import build_research_fallback

    report = build_research_fallback({
        "request_context": {
            "origin_city": "Pune", "destination_city": "Goa", "days": 2,
            "travelers": 1, "departure_date": "2027-01-05",
            "return_date": "2027-01-06", "nights": 1,
        },
        "flight_results": {
            "status": "public_fare_results", "provider": "Skyscanner",
            "origin": "PNQ", "destination": "GOI",
            "flights": [{"airline": "Example Air", "departure_time": "08:00",
                         "arrival_time": "09:15", "price": 4200, "currency": "INR",
                         "booking_url": "https://example.com/book"}],
        },
        "live_provider_context": {
            "busplease_return_buses": {"status": "bus_results", "provider": "BusPlease",
                                       "origin": "Goa", "destination": "Pune",
                                       "journey_date": "2027-01-06",
                                       "buses": [{"operator": "Example Bus", "departure_time": "20:00",
                                                  "arrival_time": "06:00", "fare": 900}]}
        },
    })
    assert "Example Air" in report
    assert "Example Bus" in report
    assert "Flight-status records" not in report
    assert "https://example.com/book" not in report
    assert "raw JSON" not in report


def test_fallback_uses_provider_places_when_available():
    from travel_planner.quality import build_research_fallback

    report = build_research_fallback({
        "request_context": {"origin_city": "Pune", "destination_city": "Jaipur", "days": 2},
        "live_provider_context": {
            "attractions": {"status": "place_results", "places": [{"name": "Hawa Mahal", "address": "Jaipur, Rajasthan"}]},
            "restaurants": {"status": "place_results", "places": [{"name": "Lassiwala", "address": "MI Road, Jaipur"}]},
        },
    })
    assert "Hawa Mahal" in report
    assert "Lassiwala" in report




def test_fallback_does_not_promote_generic_web_articles_to_places_or_hotels():
    from travel_planner.quality import build_research_fallback

    report = build_research_fallback({
        "request_context": {
            "origin_city": "Pune", "destination_city": "Delhi", "days": 2,
            "departure_date": "2027-01-05", "return_date": "2027-01-06",
            "nights": 1, "travelers": 1,
        },
        "sightseeing_results": "1. Google directions API documentation\nSource: https://example.com/docs",
        "food_results": "1. Restaurant menu guide\nSource: https://example.com/menu",
        "accommodation_results": "1. Booking API documentation\nSource: https://example.com/hotels",
    })
    assert "Google directions API documentation" not in report
    assert "Restaurant menu guide" not in report
    assert "Booking API documentation" not in report
    assert "https://" not in report


def test_planning_envelopes_are_targets_and_sum_to_group_budget():
    from travel_planner.budget import planning_envelopes
    targets = planning_envelopes(25000, "INR")
    assert sum(targets.values()) == 25000
    assert targets["Transport (round trip)"] == 7000
    assert targets["Accommodation"] == 8000
    assert targets["Emergency buffer"] == 1000


def test_planning_envelopes_reject_non_positive_budget():
    from travel_planner.budget import planning_envelopes
    with pytest.raises(ValueError):
        planning_envelopes(0)


def test_fallback_includes_all_inclusive_calendar_days_and_dates():
    from travel_planner.quality import build_research_fallback
    report = build_research_fallback({
        "request_context": {
            "origin_city": "Pune", "destination_city": "Goa", "days": 6,
            "declared_days": 5, "nights": 5, "travelers": 2,
            "departure_date": "2027-01-05", "return_date": "2027-01-10",
            "dates": "2027-01-05 to 2027-01-10",
            "duration_warning": "User wrote 5 days, but date range spans 6 calendar days and 5 nights.",
        },
    })
    assert "# Pune → Goa | 6 days / 5 nights" in report
    assert "### Day 6 — Goa — 2027-01-10" in report
    assert "Date/duration validation" in report
    assert "Baga and Calangute are in North Goa" in report



def test_fallback_shows_user_budget_without_inventing_cost_allocations():
    from travel_planner.quality import build_research_fallback

    report = build_research_fallback({
        "request_context": {
            "origin_city": "Pune", "destination_city": "Goa", "days": 2,
            "departure_date": "2027-01-05", "return_date": "2027-01-06",
            "nights": 1, "travelers": 2, "budget_amount": 25000,
            "budget_currency": "INR",
        },
        "budget_summary": {"verified_group_total": None, "remaining": None, "complete": False},
    })
    assert "Group budget: INR 25,000" in report
    assert "Budget per person: INR 12,500" in report
    assert "Transport (round trip)" not in report
    assert "remaining budget" not in report.casefold()


def test_duration_only_derives_checkout_after_calendar_days_minus_one():
    from datetime import date
    start = date(2027, 1, 5)
    checkout = start + __import__("datetime").timedelta(days=5 - 1)
    assert checkout.isoformat() == "2027-01-09"


def test_budget_planning_envelopes_are_not_added_to_verified_cost_totals():
    from travel_planner.budget import planning_envelopes
    targets = planning_envelopes(25000)
    result = summarize_budget([], travelers=2, currency="INR", total_budget=25000)
    assert sum(targets.values()) == 25000
    assert result.group_total is None
    assert result.remaining is None
    assert result.complete is False


def test_unsupported_sightseeing_distance_claim_is_flagged():
    from travel_planner.quality import find_unsupported_route_claims

    answer = "Cabo de Rama Fort is a 20-minute drive from Dabolim."
    provider_context = {
        "sightseeing_routes": {
            "routes": [{
                "place_name": "Cabo de Rama Fort",
                "status": "route_estimate",
                "distance": "50.2 km",
                "duration": "54 min",
                "origin": "Goa International Airport",
            }]
        }
    }
    assert find_unsupported_route_claims(answer, "", provider_context) == ["20 minute"]


def test_sightseeing_distance_and_duration_are_accepted_when_matching_route_evidence():
    from travel_planner.quality import find_unsupported_route_claims

    answer = "Cabo de Rama Fort is 50.2 km away and takes 54 min by car."
    provider_context = {
        "sightseeing_routes": {
            "routes": [{
                "place_name": "Cabo de Rama Fort",
                "status": "route_estimate",
                "distance": "50.2 km",
                "duration": "54 min",
            }]
        }
    }
    assert find_unsupported_route_claims(answer, "", provider_context) == []


def test_sightseeing_claim_needs_matching_named_place_and_value():
    from travel_planner.quality import find_unsupported_route_claims

    answer = "Cabo de Rama Fort is 50.2 km away."
    provider_context = {
        "sightseeing_routes": {
            "routes": [{
                "place_name": "Palolem Beach",
                "status": "route_estimate",
                "distance": "50.2 km",
                "duration": "54 min",
            }]
        }
    }
    assert find_unsupported_route_claims(answer, "", provider_context) == ["50.2 km"]


def test_budget_reconcile_agent_initializes_provider_from_langgraph_state():
    import ast
    from pathlib import Path

    module = ast.parse(Path("backend.py").read_text(encoding="utf-8"))
    function = next(
        node for node in module.body
        if isinstance(node, ast.FunctionDef) and node.name == "budget_reconcile_agent"
    )
    provider_assignment = next(
        node for node in function.body
        if isinstance(node, ast.Assign)
        and any(isinstance(target, ast.Name) and target.id == "provider" for target in node.targets)
    )
    value = provider_assignment.value
    assert isinstance(value, ast.Call)
    assert isinstance(value.func, ast.Attribute)
    assert isinstance(value.func.value, ast.Name) and value.func.value.id == "state"
    assert value.func.attr == "get"
    assert value.args[0].value == "live_provider_context"

    provider_reads = [
        node for node in ast.walk(function)
        if isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and isinstance(node.func.value, ast.Name)
        and node.func.value.id == "provider"
        and node.func.attr == "get"
    ]
    assert provider_reads
    assert all(node.lineno > provider_assignment.lineno for node in provider_reads)

def test_extract_city_route_supports_arrow_separators():
    from travel_planner.date_parser import extract_city_route

    assert extract_city_route("Pune → Goa") == ("Pune", "Goa")
    assert extract_city_route("Pune -> Goa | 5 days") == ("Pune", "Goa")
    assert extract_city_route("Plan a 4 day trip from Pune → Zangilan") == ("Pune", "Zangilan")


def test_extract_city_route_does_not_capture_prompt_prefix_for_arrow_route():
    from travel_planner.date_parser import extract_city_route

    assert extract_city_route("Plan a trip from New Delhi → Goa for 2 people") == ("New Delhi", "Goa")


def test_price_guard_matches_provider_numeric_fields_with_formatted_currency():
    from travel_planner.quality import find_unsupported_prices

    evidence = "{'price': 4200, 'currency': 'INR', 'budget_amount': 25000}"
    assert find_unsupported_prices("Flight fare INR 4,200; group budget INR 25,000", evidence) == []
    assert find_unsupported_prices("Hotel costs INR 5,000", evidence) == ["INR 5,000"]


def test_flight_route_parser_does_not_swap_partial_arrow_route():
    from tools.flight_tool import parse_route

    assert parse_route("Pune → Goa") == ("PNQ", "GOI")
    assert parse_route("Pune → Zangilan") == ("PNQ", None)
    assert parse_route("PNQ → GOA") == ("PNQ", None)
    assert parse_route("Pune → Goa") == ("PNQ", "GOI")
    assert parse_route("Plan a 5-day trip from Pune to Goa 5 Jan 2027 to 10 Jan 2027") == ("PNQ", "GOI")


def test_legacy_provider_budget_helpers_are_not_used_by_runtime_graph():
    from pathlib import Path

    backend_source = Path("backend.py").read_text(encoding="utf-8")
    assert "reconcile_provider_costs" not in backend_source
    assert "search_public_flight_fares" not in backend_source


def test_report_sanitizer_removes_raw_payloads_missing_fields_and_naked_urls():
    from travel_planner.quality import sanitize_report_text

    report = sanitize_report_text(
        '## 4. Hotel Options\n'
        'Hotel dates not provided.\n'
        'See https://example.com/raw.\n'
        '{"transport_results": {"raw": true}}\n'
        '![hotel](https://example.com/photo.jpg)\n'
        '[Exact Hotel](https://booking.example/hotel)'
    )

    assert "not provided" not in report.casefold()
    assert "https://example.com/raw" not in report
    assert "transport_results" not in report
    assert "![hotel]" not in report
    assert "[Exact Hotel](https://booking.example/hotel)" in report


def test_round_trip_flight_quote_covers_both_transport_categories():
    from travel_planner.budget import reconcile_provider_costs

    summary = reconcile_provider_costs(
        {},
        travelers=2,
        currency="INR",
        total_budget=10000,
        flight_results={
            "status": "public_fare_results",
            "adults": 2,
            "origin": "PNQ",
            "destination": "GOI",
            "departure_date": "2027-01-05",
            "return_date": "2027-01-10",
            "currency": "INR",
            "itineraries": [{
                "price": 5000,
                "legs": [{}, {}],
                "offers": [{"url": "https://seller.example/round-trip"}],
            }],
        },
    )

    assert summary.group_total == 5000
    assert summary.items[0].category == "round_trip_transport"
    assert "outbound_transport" not in summary.missing_categories
    assert "return_transport" not in summary.missing_categories
    assert summary.remaining is None


def test_one_way_flight_quote_covers_only_outbound_transport():
    from travel_planner.budget import reconcile_provider_costs

    summary = reconcile_provider_costs(
        {},
        travelers=1,
        currency="INR",
        return_required=False,
        flight_results={
            "status": "public_fare_results",
            "adults": 1,
            "origin": "PNQ",
            "destination": "GOI",
            "departure_date": "2027-01-05",
            "currency": "INR",
            "itineraries": [{"price": 1200, "legs": [{}]}],
        },
    )

    assert summary.group_total == 1200
    assert summary.items[0].category == "outbound_transport"
    assert "outbound_transport" not in summary.missing_categories
    assert "return_transport" not in summary.missing_categories


def test_pre_tax_hotel_total_is_counted_but_prevents_remaining_budget_claim():
    from travel_planner.budget import reconcile_provider_costs

    summary = reconcile_provider_costs(
        {
            "bookingcom_hotels": {
                "status": "hotel_results",
                "check_in": "2027-01-05",
                "check_out": "2027-01-10",
                "currency": "INR",
                "hotels": [{
                    "name": "Example Hotel",
                    "url": "https://www.booking.com/hotel/in/example.html",
                    "room_rate_status": "available",
                    "best_room_offer": {
                        "price": 6000,
                        "currency": "INR",
                        "tax_inclusive": False,
                    },
                }],
            }
        },
        travelers=2,
        currency="INR",
        total_budget=25000,
    )

    assert summary.group_total == 6000
    assert "taxes_and_fees" in summary.missing_categories
    assert summary.complete is False
    assert summary.remaining is None


def test_budget_selects_one_cheapest_round_trip_mode_without_double_counting():
    from travel_planner.budget import reconcile_provider_costs

    summary = reconcile_provider_costs(
        {
            "busplease_buses": {
                "status": "bus_results",
                "buses": [{"operator": "Bus A", "fare": 600}],
            },
            "busplease_return_buses": {
                "status": "bus_results",
                "date": "2027-01-10",
                "buses": [{"operator": "Bus B", "fare": 600}],
            },
            "indian_trains": {
                "status": "schedule_results",
                "date": "2027-01-05",
                "trains": [{"name": "Train Out", "fares": {"SL": {"adult": 400}}}],
            },
            "indian_return_trains": {
                "status": "schedule_results",
                "date": "2027-01-10",
                "trains": [{"name": "Train Back", "fares": {"SL": {"adult": 500}}}],
            },
        },
        travelers=2,
        currency="INR",
        flight_results={
            "status": "public_fare_results",
            "adults": 2,
            "return_date": "2027-01-10",
            "currency": "INR",
            "flights": [{"price": 8200, "legs": [{}, {}]}],
        },
    )

    assert summary.group_total == 1800
    assert len(summary.items) == 1
    assert summary.items[0].category == "round_trip_transport"
    assert "Indian Railways round trip" in summary.items[0].description


def test_dataset_fallback_renders_normalized_local_records():
    from travel_planner.quality import build_research_fallback

    report = build_research_fallback({
        "request_context": {
            "origin_city": "Pune", "destination_city": "Goa",
            "departure_date": "2027-01-05", "return_date": "2027-01-06",
            "days": 2, "nights": 1, "travelers": 2, "budget_amount": 25000,
        },
        "live_provider_context": {
            "datasets": {
                "hotels": {"items": [{"name": "Goa Beach Stay", "city": "Goa", "location": "Baga", "price": 2200, "rating": 4.2}]},
                "sightseeing": {"items": [{"name": "Fort Aguada", "city": "Goa", "latitude": 15.492, "longitude": 73.773}]},
                "food": {"items": [{"name": "Cafe Example", "city": "Goa", "price": 500}]},
                "trains": {"items": [{"name": "Deccan Express", "origin": "Pune", "destination": "Mumbai", "price": 450}]},
                "buses": {"items": [{"name": "Sample Bus", "origin": "Pune", "destination": "Goa", "price": 900, "fare_max": 1200}]},
                "cabs": {"items": [{"name": "Sedan", "origin": "Goa Airport", "destination": "Baga", "price": 700}]},
            }
        },
    })

    assert "Goa Beach Stay" in report
    assert "Fort Aguada" in report
    assert "Cafe Example" in report
    assert "Deccan Express" in report
    assert "Sample Bus" in report
    assert "Sedan" in report
    assert "historical snapshots" in report
    assert "Local downloaded Indian travel datasets" in report
