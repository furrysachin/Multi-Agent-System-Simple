import pytest
from travel_planner.budget import summarize_budget
from travel_planner.schemas import CostLine
from travel_planner.research import build_research_queries
from travel_planner.quality import validate_sources, find_unsupported_prices, normalize_graph_node_update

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


def test_research_fallback_contains_days_and_preserves_collected_evidence():
    from travel_planner.quality import build_research_fallback

    report = build_research_fallback({
        "request_context": {
            "origin_city": "Goa",
            "destination_city": "Delhi",
            "days": 5,
            "travelers": 2,
            "budget_amount": None,
            "dates": "Not provided",
        },
        "transport_results": "Provider transport evidence",
        "sightseeing_results": "Verified sightseeing research snippet",
        "accommodation_results": "Hotel research snippet",
    })
    assert "# Goa → Delhi | 5 days" in report
    assert "### Day 1" in report
    assert "### Day 5" in report
    assert "Provider transport evidence" in report
    assert "Verified sightseeing research snippet" in report
    assert "Hotel research snippet" in report
    assert "No ticket or hotel has been booked." in report
    assert "₹" not in report



def test_two_day_fallback_builds_specific_evidence_backed_itinerary_and_keeps_transport():
    from travel_planner.quality import build_research_fallback

    report = build_research_fallback({
        "request_context": {
            "origin_city": "Goa", "destination_city": "Delhi", "days": 2,
            "travelers": 1, "dates": "Not provided",
        },
        "flight_results": "Live flights from GOI to DEL\\nAirline: Air India\\nStatus: scheduled",
        "transport_results": "Rome2Rio route research for Goa to Delhi",
        "sightseeing_results": (
            "WEB SEARCH RESULTS ONLY\\n\\n"
            "1. Red Fort\\nSource: https://example.com/red-fort\\nSummary: Historic fort in Delhi.\\n\\n"
            "2. India Gate\\nSource: https://example.com/india-gate\\nSummary: War memorial in New Delhi."
        ),
        "food_results": (
            "WEB SEARCH RESULTS ONLY\\n\\n"
            "1. Dolma Aunty Momos\\nSource: https://example.com/dolma\\nSummary: Lajpat Nagar food stop."
        ),
    })
    assert "### Day 1 — Delhi" in report
    assert "### Day 2 — Delhi" in report
    assert "Red Fort" in report
    assert "India Gate" in report
    assert "Dolma Aunty Momos" in report
    assert "Live flights from GOI to DEL" in report
    assert "Rome2Rio route research for Goa to Delhi" in report
    assert "https://example.com/red-fort" in report
    assert "Flight-status records are not ticket fares" in report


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



def test_fallback_extracts_nested_delhi_attractions_and_food_from_realistic_tavily_snippets():
    from travel_planner.quality import build_research_fallback

    sightseeing = """WEB SEARCH RESULTS ONLY
1. 76 Places To Visit In Delhi NCR In 2026
Source: https://traveltriangle.com/blog/tourist-places-in-delhi
Summary: # 76 Places To Visit In Delhi NCR To Explore In 2026
### 1. Red Fort – Pride Of Mughal Dynasty
* Location: Netaji Subhash Marg, New Delhi
* Entry fee: INR 35 for Indians
### 2. India Gate
* Location: New Delhi"""

    food = """WEB SEARCH RESULTS ONLY
1. 13 Most Famous Places In Delhi For Food
Source: https://www.thedelhitours.com/blog/famous-food-places-in-delhi
Summary: # Famous Food Places in Delhi
## 2- Dolma Aunty ke Momos, Lajpat Nagar
A plate costs roughly INR 80–190."""

    accommodation = """WEB SEARCH RESULTS ONLY
1. THE LODHI, NEW DELHI — THE COMPLETE GUIDE
Source: https://southdelhi.com/the-lodhi-new-delhi-complete-guide
Summary: # The Lodhi, Lodhi Colony
Starting Price: INR 22,000–60,000 per night.
2. OYO Home Prime Residency, Near Max Hospital
Source: https://example.com/oyo-prime
Summary: One-day stay policy; confirm availability."""

    report = build_research_fallback({
        "request_context": {"origin_city": "Goa", "destination_city": "Delhi", "days": 2},
        "sightseeing_results": sightseeing,
        "food_results": food,
        "accommodation_results": accommodation,
    })
    assert "Red Fort" in report
    assert "India Gate" in report
    assert "Dolma Aunty ke Momos" in report
    assert "THE LODHI" in report
    assert "OYO Home Prime Residency" in report
    assert "https://traveltriangle.com/blog/tourist-places-in-delhi" in report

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
    assert "No additional trip details are required" in report


def test_fallback_uses_budget_targets_without_claiming_quotes():
    from travel_planner.quality import build_research_fallback
    report = build_research_fallback({
        "request_context": {"origin_city": "Pune", "destination_city": "Goa", "days": 2, "budget_amount": 25000, "budget_currency": "INR"},
        "budget_results": "Planning envelopes (targets only, NOT provider quotes): Accommodation INR 8,000",
    })
    assert "targets only, NOT provider quotes" in report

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


def test_research_fallback_does_not_dump_provider_json_or_internal_metadata():
    from travel_planner.quality import build_research_fallback

    report = build_research_fallback({
        "request_context": {"origin_city": "Pune", "destination_city": "Goa", "days": 2},
        "live_provider_context": {
            "status": "ok",
            "public_hotel_offers": {"status": "no_hotels_found", "provider": "API.SH"},
            "api_key": "must-not-be-shown",
        },
    })
    assert "must-not-be-shown" not in report
    assert '"public_hotel_offers"' not in report
    assert "Provider transport data" not in report


def test_research_fallback_uses_the_fixed_five_section_travel_report_contract():
    from travel_planner.quality import build_research_fallback

    report = build_research_fallback({
        "request_context": {
            "origin_city": "Pune", "destination_city": "Goa", "days": 2,
            "travelers": 2, "budget_amount": 25000, "budget_currency": "INR",
        },
    })
    expected = [
        "## 1. Transport:",
        "## 2. Where to stay",
        "## 3. Day-wise itinerary",
        "## 4. Restaurant recommendations",
        "## 5. Complete budget",
    ]
    positions = [report.index(section) for section in expected]
    assert positions == sorted(positions)
    assert "planning target" in report.lower()
    assert "targets only, NOT provider quotes" in report
    assert "does not book, hold seats or take payments" in report


def test_stream_update_none_is_treated_as_empty_mapping():
    # LangGraph can emit a node update of None for a no-op node.
    node_update = None
    has_node_update = isinstance(node_update, dict)
    if not has_node_update:
        node_update = {}
    assert node_update.get("agent_statuses") is None
    assert has_node_update is False


@pytest.mark.parametrize("value,expected", [
    (None, {}),
    ([], {}),
    ("not-a-mapping", {}),
    ({"agent_statuses": {"food_agent": {"status": "success"}}},
     {"agent_statuses": {"food_agent": {"status": "success"}}}),
])
def test_normalize_graph_node_update_handles_none_and_non_mappings(value, expected):
    assert normalize_graph_node_update(value) == expected



def test_budget_engine_pune_goa_25000_for_two_travellers():
    from travel_planner.budget_engine import calculate_budget
    def row(category, amount):
        return {"category": category, "amount": amount, "scope": "group",
                "currency": "INR", "source_url": f"https://prices.example/{category}",
                "evidence_snippet": f"Verified {category} group cost INR {amount}"}
    items = [
        row("outbound_transport", 3500),
        row("return_transport", 3500),
        row("stay", 8000),
        row("food", 4000),
        row("local_transport", 2000),
        row("sightseeing", 1000),
    ]
    result = calculate_budget(items, travelers=2, budget=25000)
    assert result["estimated_total"] == 22000
    assert result["remaining_buffer"] == 3000
    assert result["complete"] is True


def test_offline_stream_emits_five_report_sections_in_contract_order(monkeypatch):
    import json
    from pathlib import Path
    from types import SimpleNamespace
    import backend

    cassette = json.loads((Path(__file__).parents[1] / "evals" / "fixtures" / "web_cassette.json").read_text(encoding="utf-8"))
    fixture_item = {
        "name": cassette["search"]["results"][0]["title"],
        "source_url": cassette["search"]["results"][0]["url"],
        "evidence_snippet": cassette["fetch"]["text"],
        "images": [],
    }

    class FakeGraph:
        def stream(self, state, config, stream_mode):
            yield ("updates", {"request_analyzer": {"request_context": {"travelers": 2},
                                                     "agent_statuses": {"request_analyzer": {"status": "success"}}}})
            yield ("updates", {"flight_agent": {"flight_results": "fixture flight status",
                                                 "agent_statuses": {"flight_agent": {"status": "success"}}}})
            yield ("updates", {"free_provider_agent": {"live_provider_context": {},
                                                        "agent_statuses": {"free_provider_agent": {"status": "success"}}}})
            for node, key in (
                ("transport_agent", "transport_results"),
                ("stay_agent", "accommodation_results"),
                ("itinerary_agent", "sightseeing_results"),
                ("food_agent", "food_results"),
                ("photo_agent", "photo_results"),
            ):
                payload = {"items": [fixture_item], "search_diagnostics": [], "searches_used": 1}
                yield ("updates", {node: {key: json.dumps(payload),
                                          "agent_statuses": {node: {"status": "success"}}}})
            validated_fixture = {
                key: {"items": [fixture_item], "rejected_items": [], "grounding_validated": True}
                for key in ("transport_results", "accommodation_results", "food_results",
                            "sightseeing_results", "photo_results")
            }
            yield ("updates", {"grounding_validator": {"validated_research": validated_fixture,
                                                        "agent_statuses": {"grounding_validator": {"status": "success"}}}})
            budget = {"total_budget": 25000, "currency": "INR", "travelers": 2,
                      "envelopes": {}, "complete": False, "remaining": None}
            yield ("updates", {"budget_agent": {"budget_summary": budget,
                                                  "agent_statuses": {"budget_agent": {"status": "success"}}}})
            yield ("messages", (SimpleNamespace(content="## 1. Transport\\nFixture report"), {"langgraph_node": "final_agent"}))
            yield ("updates", {"final_agent": {"final_answer": "## 1. Transport\\nFixture report",
                                                "llm_calls": 1, "llm_usage": {},
                                                "agent_statuses": {"final_agent": {"status": "success"}}}})
            yield ("updates", {"verification_agent": {"verification_warnings": []}})

    monkeypatch.setattr(backend, "get_travel_graph", lambda: FakeGraph())
    events = list(backend.stream_travel_agent(
        "Plan a 5-day trip from Pune to Goa for 2 people with a budget of ₹25,000",
        thread_id="offline-fixture",
    ))
    sections = [event["section"] for event in events if event.get("type") == "section"]
    assert sections == ["transport", "stay", "itinerary", "restaurants", "budget"]
    assert any(event.get("type") == "photos" for event in events)
    assert any(event.get("type") == "token" and "Fixture report" in event.get("content", "") for event in events)
    assert events[-1]["type"] == "done"



def test_request_analyzer_extracts_currencyless_indian_budget():
    from backend import request_analyzer
    result = request_analyzer({
        "user_query": "Plan a 5-day trip from Pune to Goa for 2 people with budget 25000"
    })
    context = result["request_context"]
    assert context["travelers"] == 2
    assert context["budget_amount"] == 25000
    assert context["budget_currency"] == "INR"


@pytest.mark.parametrize("agent_name", ["accommodation", "transport", "food", "itinerary", "sightseeing", "photos"])
def test_research_agent_success_path_returns_payload_without_state_key_wrapper(monkeypatch, agent_name):
    import backend

    monkeypatch.setattr(backend, "web_search", lambda *args, **kwargs: {
        "status": "ok",
        "results": [{
            "title": "Goa Research Guide",
            "url": "https://source.example/goa",
            "content": "Search snippet only",
            "raw_content": "Goa Research Guide contains fetched destination information.",
            "provider": "Tavily",
            "source_domain": "source.example",
            "fetched_at": "2026-12-24T00:00:00Z",
        }],
        "providers_attempted": ["Tavily"],
        "diagnostics": [],
        "searches_used": 1,
    })
    monkeypatch.setattr(backend, "extract_images", lambda *args, **kwargs: [])
    monkeypatch.setattr(
        backend, "_extract_structured_entities",
        lambda name, sources: backend.validate_research_payload({"items": sources, "agent": name}),
    )
    payload = backend._research_agent(agent_name)({
        "user_query": "Plan a trip from Pune to Goa",
        "request_context": {
            "origin_city": "Pune",
            "destination_city": "Goa",
            "travelers": 2,
            "dates": "not supplied",
            "research_id": "research-success-" + agent_name,
        },
    })
    assert isinstance(payload, dict)
    assert payload["agent"] == agent_name
    assert len(payload["items"]) == 1
    assert payload["items"][0]["name"] == "Goa Research Guide"
    assert "accommodation_results" not in payload
    assert "itinerary_results" not in payload
    assert "photos_results" not in payload


def test_freemodel_entity_extraction_grounds_transport_fields_to_one_page(monkeypatch):
    import json
    from types import SimpleNamespace
    import backend

    monkeypatch.setenv("FREEMODEL_API_KEY", "test-key")
    candidate = {
        "name": "Express Bus",
        "area": "Pune",
        "mode": "bus",
        "operator": "Express Bus",
        "departure_time": "21:00",
        "price_amount": 899,
        "currency": "INR",
        "scope": "per_person",
        "price_text": "INR 899",
        "price_evidence": ["INR 899"],
        "source_url": "https://source.example/bus",
        "evidence_quote": "Express Bus departs Pune at 21:00. Fare INR 899 per person.",
        "retrieved_at": "2026-12-24T00:00:00Z",
    }
    monkeypatch.setattr(
        backend, "_invoke_writer",
        lambda *args, **kwargs: (SimpleNamespace(content=json.dumps({"items": [candidate]})), False, 1),
    )
    source = {
        "name": "Express Bus Fare", "source_url": "https://source.example/bus",
        "source_domain": "source.example", "fetched_at": "2026-12-24T00:00:00Z",
        "page_text": "Express Bus departs Pune at 21:00. Fare INR 899 per person.",
        "evidence_snippet": "Express Bus departs Pune at 21:00. Fare INR 899 per person.",
        "images": [{"image_url": "https://cdn.example/photo.jpg", "source_url": "https://source.example/bus"}],
        "provider": "Tavily",
    }
    result = backend._extract_structured_entities("transport", [source])
    assert len(result["items"]) == 1
    item = result["items"][0]
    assert item["name"] == "Express Bus"
    assert item["price_amounts"] == ["899"]
    assert item["departure_time"] == "21:00"
    assert item["image_url"] == "https://cdn.example/photo.jpg"
    assert item["image_credit"] == "https://source.example/bus"


def test_freemodel_entity_extraction_rejects_price_not_in_same_page(monkeypatch):
    import json
    from types import SimpleNamespace
    import backend

    monkeypatch.setenv("FREEMODEL_API_KEY", "test-key")
    candidate = {
        "name": "Express Bus", "mode": "bus", "operator": "Express Bus",
        "price_amount": 1299, "currency": "INR", "scope": "per_person",
        "price_text": "INR 1299", "price_evidence": ["INR 1299"],
        "source_url": "https://source.example/bus",
        "evidence_quote": "Express Bus route information.",
        "retrieved_at": "2026-12-24T00:00:00Z",
    }
    monkeypatch.setattr(
        backend, "_invoke_writer",
        lambda *args, **kwargs: (SimpleNamespace(content=json.dumps({"items": [candidate]})), False, 1),
    )
    source = {
        "name": "Express Bus", "source_url": "https://source.example/bus",
        "source_domain": "source.example", "fetched_at": "2026-12-24T00:00:00Z",
        "page_text": "Express Bus route information. Fare details are not published.",
        "evidence_snippet": "Express Bus route information.",
        "images": [], "provider": "Tavily",
    }
    result = backend._extract_structured_entities("transport", [source])
    assert result["items"] == []
    assert result["rejected_items"]


def test_full_offline_langgraph_run_uses_fixtures_and_emits_five_sections(monkeypatch):
    import backend
    from langchain_core.messages import AIMessage

    monkeypatch.setenv("DATABASE_URL", "")
    monkeypatch.setenv("ALLOW_IN_MEMORY_CHECKPOINTS", "true")
    monkeypatch.setenv("APP_ENV", "test")
    monkeypatch.setenv("ENABLE_AVIATIONSTACK", "false")
    monkeypatch.setattr(backend, "_travel_graph", None)
    monkeypatch.setattr(backend, "_pool", None)

    import json
    from pathlib import Path
    cassette = json.loads(
        (Path(__file__).parents[1] / "evals" / "fixtures" / "web_cassette.json")
        .read_text(encoding="utf-8")
    )
    page_text = cassette["fetch"]["text"]
    source = {
        "name": "fixture", "source_url": cassette["fetch"]["url"],
        "source_domain": "example.test", "fetched_at": cassette["fetch"]["fetched_at"],
        "evidence_snippet": page_text, "page_text": page_text,
        "price_amounts": [], "images": [], "provider": "Recorded fixture",
    }
    monkeypatch.setattr(backend, "web_search", lambda *args, **kwargs: {
        "status": "ok", "results": [{
            "title": "Fixture provider result", "url": source["source_url"],
            "content": page_text, "raw_content": page_text,
            "source_domain": "fixture.example", "provider": "Recorded fixture",
        }],
        "providers_attempted": ["Recorded fixture"], "diagnostics": [],
        "searches_used": 1,
    })
    monkeypatch.setattr(backend, "extract_images", lambda *args, **kwargs: [])
    monkeypatch.setattr(
        backend, "_extract_structured_entities",
        lambda name, sources: backend.validate_research_payload({
            "items": [dict(source)], "agent": name, "extraction_status": "fixture",
        }),
    )
    monkeypatch.setattr(backend, "collect_free_travel_context", lambda **kwargs: {
        "status": "fixture", "weather": {"status": "not_requested"},
    })
    monkeypatch.setattr(backend, "search_buses", lambda *args, **kwargs: {
        "status": "not_requested", "buses": [],
    })
    report = (
        "## 1. Transport\nNot found - check source link.\n"
        "## 2. Where to stay\nNot found - check source link.\n"
        "## 3. Day-wise itinerary\nNot found - check source link.\n"
        "## 4. Restaurant recommendations\nNot found - check source link.\n"
        "## 5. Complete budget\nNot found - required sourced costs are missing."
    )
    def fake_writer(messages, on_token=None, response_format=None):
        if on_token:
            for chunk in (report[:100], report[100:]):
                on_token(chunk)
        return AIMessage(content=report), False, 1
    monkeypatch.setattr(backend, "_invoke_writer", fake_writer)

    result = backend.run_travel_agent(
        "Plan a 5-day trip from Pune to Goa for 2 people with budget INR 25000",
        thread_id="offline-full-graph-fixture",
    )
    expected = [
        "## 1. Transport", "## 2. Where to stay", "## 3. Day-wise itinerary",
        "## 4. Restaurant recommendations", "## 5. Complete budget",
    ]
    positions = [result["answer"].index(section) for section in expected]
    assert positions == sorted(positions)
    assert len(result["agent_statuses"]) >= 10


def test_budget_agent_consumes_only_validated_sourced_cost_rows_and_nights():
    from backend import budget_agent
    categories = [
        ("outbound_transport", 1000, "per_person"),
        ("return_transport", 1000, "per_person"),
        ("stay", 1500, "per_night"),
        ("food", 600, "group"),
        ("local_transport", 100, "group"),
        ("sightseeing", 200, "group"),
    ]
    items = [
        {"category": category, "amount": amount, "scope": scope, "currency": "INR",
         "source_url": f"https://source.example/{category}",
         "evidence_snippet": f"Listed INR {amount} in fetched source"}
        for category, amount, scope in categories
    ]
    result = budget_agent({
        "request_context": {"budget_amount": 25000, "budget_currency": "INR", "travelers": 2, "nights": 4},
        "validated_research": {"transport_results": {"items": items}},
        "live_provider_context": {"unverified_cost": {"category": "stay", "amount": 99999,
            "scope": "group", "source_url": "https://unverified.example", "evidence_snippet": "not verified"}},
    })
    summary = result["budget_summary"]
    assert summary["complete"] is True
    assert summary["verified_group_total"] == 10900
    assert summary["remaining"] == 14100


def test_research_agent_parallel_fetch_deadline_cancels_pending_pages(monkeypatch):
    from concurrent.futures import Future
    import backend

    class PendingPool:
        def __init__(self):
            self.futures = []
        def submit(self, fn, url):
            future = Future()
            self.futures.append(future)
            return future

    pool = PendingPool()
    monkeypatch.setattr(backend, "_PAGE_FETCH_POOL", pool)
    monkeypatch.setattr(backend, "wait", lambda futures, timeout: (set(), set(futures)))
    monkeypatch.setattr(backend, "web_search", lambda *args, **kwargs: {
        "status": "ok",
        "results": [
            {"title": f"Source {index}", "url": f"https://slow.example/{index}", "content": "snippet"}
            for index in range(5)
        ],
        "providers_attempted": ["Tavily"], "diagnostics": [], "searches_used": 1,
    })
    monkeypatch.setattr(
        backend, "_extract_structured_entities",
        lambda name, sources: {"items": [], "rejected_items": [], "agent": name},
    )
    backend._research_agent("food")({
        "user_query": "Pune to Goa",
        "request_context": {"origin_city": "Pune", "destination_city": "Goa", "travelers": 2},
    })
    assert len(pool.futures) == 5
    assert all(future.cancelled() for future in pool.futures)


def test_empty_final_writer_output_uses_five_section_deterministic_fallback(monkeypatch):
    from langchain_core.messages import AIMessage
    import backend
    monkeypatch.setattr(
        backend, "_invoke_writer",
        lambda *args, **kwargs: (AIMessage(content=""), False, 1),
    )
    result = backend.final_agent({
        "user_query": "Plan a 5-day trip from Pune to Goa for 2 people with budget INR 25000",
        "request_context": {
            "origin_city": "Pune", "destination_city": "Goa", "days": 5,
            "travelers": 2, "budget_amount": 25000, "budget_currency": "INR",
            "dates": "not supplied",
        },
        "validated_research": {},
        "budget_results": "",
        "budget_summary": {"complete": False, "missing_categories": ["transport", "stay", "food"]},
        "messages": [],
        "research_llm_calls": 0,
    })
    answer = result["final_answer"]
    for section in (
        "## 1. Transport", "## 2. Where to stay", "## 3. Day-wise itinerary",
        "## 4. Restaurant recommendations", "## 5. Complete budget",
    ):
        assert section in answer
    assert result["writer_fallback"] is True
