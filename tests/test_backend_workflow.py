"""PostgreSQL-backed smoke test for the complete LangGraph workflow.

External APIs and the model are stubbed so CI validates orchestration without
spending provider credits or depending on third-party uptime.
"""
import importlib


def test_full_travel_graph_executes_with_postgres_and_mocked_providers(monkeypatch):
    monkeypatch.setenv("FREEMODEL_API_KEY", "ci-test-key")
    monkeypatch.setenv(
        "DATABASE_URL",
        "postgresql://travel_test:travel_test@127.0.0.1:5432/travel_test",
    )

    backend = importlib.import_module("backend")

    query = (
        "Plan a 7-day trip from Mumbai to Delhi for 2 people, "
        "starting 10 January 2027."
    )
    parsed = backend.request_analyzer({"user_query": query})["request_context"]
    assert parsed["origin_iata"] == "BOM"
    assert parsed["destination_iata"] == "DEL"
    assert parsed["departure_date"] == "2027-01-10"
    assert parsed["checkout_date"] == "2027-01-16"
    assert parsed["days"] == 7
    assert parsed["travelers"] == 2

    provider_calls = []
    bus_calls = []

    def fake_collect(**kwargs):
        provider_calls.append(kwargs)
        return {
            "public_flight_fares": {"status": "not_configured"},
            "public_hotel_offers": {"status": "not_configured"},
            "indian_trains": {"status": "not_configured"},
            "weather": {"status": "unavailable"},
        }

    def fake_bus_search(origin, destination, journey_date):
        bus_calls.append((origin, destination, journey_date))
        return {"status": "no_buses_found", "provider": "BusPlease", "buses": []}

    class FakeLLM:
        def invoke(self, messages):
            days = "\n".join(
                f"### Day {day} — sample itinerary" for day in range(1, 8)
            )
            from langchain_core.messages import AIMessage
            return AIMessage(content=days)

    monkeypatch.setattr(backend, "collect_free_travel_context", fake_collect)
    monkeypatch.setattr(backend, "search_buses", fake_bus_search)
    monkeypatch.setattr(backend, "tavily_search", lambda query, max_results=5: "No verified listings returned.")
    monkeypatch.setattr(backend, "llm", FakeLLM())

    result = backend.run_travel_agent(query, thread_id="ci-full-graph-smoke-test")

    assert result["answer"].count("### Day") == 7
    assert result["llm_calls"] == 1
    assert result["verification_warnings"] == []
    assert provider_calls[0]["origin"] == "Mumbai"
    assert provider_calls[0]["destination"] in {"Delhi", "New Delhi"}
    assert provider_calls[0]["departure_date"] == "2027-01-10"
    assert provider_calls[0]["trip_days"] == 7
    assert bus_calls == [
        ("Mumbai", "New Delhi", "2027-01-10"),
        ("New Delhi", "Mumbai", "2027-01-16"),
    ]

    stream_events = list(
        backend.stream_travel_agent(query, thread_id="ci-full-graph-stream-smoke-test")
    )
    streamed_answer = "".join(
        event["content"] for event in stream_events if event["type"] == "token"
    )
    assert streamed_answer.count("### Day") == 7
    assert stream_events[-1]["type"] == "done"
