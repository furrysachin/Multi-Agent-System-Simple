import time

from travel_planner.agent_runtime import run_agent_safely, safe_agent_node


def test_agent_success_reports_status():
    result, status = run_agent_safely(
        "sample", lambda state: {"value": state["value"]}, {"value": 7},
        timeout_seconds=1,
    )
    assert result == {"value": 7}
    assert status["status"] == "success"
    assert status["attempts"] == 1


def test_agent_exception_retries_then_returns_error():
    calls = {"count": 0}

    def broken(_state):
        calls["count"] += 1
        raise RuntimeError("provider unavailable")

    result, status = run_agent_safely(
        "sample", broken, {}, timeout_seconds=1, max_attempts=2,
    )
    assert result is None
    assert calls["count"] == 2
    assert status["status"] == "error"
    assert status["attempts"] == 2
    assert status["error"] == "RuntimeError"


def test_agent_timeout_returns_without_waiting_for_worker():
    def slow(_state):
        time.sleep(0.25)
        return "late"

    started = time.perf_counter()
    result, status = run_agent_safely(
        "slow", slow, {}, timeout_seconds=0.03, max_attempts=2,
    )
    elapsed = time.perf_counter() - started
    assert result is None
    assert status["status"] == "timeout"
    assert elapsed < 0.2


def test_safe_node_returns_fallback_and_status():
    node = safe_agent_node(
        "places", lambda _state: (_ for _ in ()).throw(ValueError("bad")),
        "places_results", timeout_seconds=1, max_attempts=1,
        fallback={"status": "unavailable"},
    )
    result = node({})
    assert result["places_results"] == {"status": "unavailable"}
    assert result["agent_statuses"]["places"]["status"] == "error"



def test_safe_mapping_node_preserves_partial_state_and_status():
    from travel_planner.agent_runtime import safe_mapping_agent_node
    node = safe_mapping_agent_node(
        "mapping", lambda _state: {"partial": "available"},
        fallback={"partial": "fallback"}, timeout_seconds=1,
    )
    result = node({})
    assert result["partial"] == "available"
    assert result["agent_statuses"]["mapping"]["status"] == "success"


def test_safe_mapping_node_returns_fallback_after_failure():
    from travel_planner.agent_runtime import safe_mapping_agent_node
    node = safe_mapping_agent_node(
        "mapping", lambda _state: (_ for _ in ()).throw(ValueError("failed")),
        fallback={"partial": "fallback"}, timeout_seconds=1,
    )
    result = node({})
    assert result["partial"] == "fallback"
    assert result["agent_statuses"]["mapping"]["status"] == "error"


def test_safe_agent_node_flattens_worker_state_mapping():
    node = safe_agent_node(
        "budget", lambda _state: {"budget_results": "ok", "budget_summary": {"complete": True}},
        "budget_results", timeout_seconds=1,
    )
    result = node({})
    assert result["budget_results"] == "ok"
    assert result["budget_summary"] == {"complete": True}


def test_zero_item_research_is_degraded_not_success():
    node = safe_agent_node(
        "food", lambda _state: {"items": [], "rejected_items": []},
        "food_results", timeout_seconds=1,
    )
    result = node({})
    assert result["food_results"]["items"] == []
    assert result["agent_statuses"]["food"]["status"] == "degraded/no_evidence"


def test_worker_exception_status_has_safe_traceback_reference():
    def broken(_state):
        raise RuntimeError("api_key=do-not-log")
    result, status = run_agent_safely("sample", broken, {}, timeout_seconds=1, max_attempts=1)
    assert result is None
    assert status["error_type"] == "RuntimeError"
    assert status["traceback_id"]
    assert "do-not-log" not in status["message"]


def test_disabled_flight_provider_is_not_reported_as_research_success():
    node = safe_agent_node(
        "flight_agent",
        lambda _state: {"flight_results": "Flight provider disabled by default."},
        "flight_results", timeout_seconds=1,
    )
    result = node({})
    status = result["agent_statuses"]["flight_agent"]
    assert status["execution_status"] == "success"
    assert status["research_status"] == "degraded/no_evidence"
    assert status["status"] == "degraded/no_evidence"


def test_incomplete_budget_is_execution_success_but_research_degraded():
    node = safe_agent_node(
        "budget_agent",
        lambda _state: {"budget_results": "Incomplete", "budget_summary": {"complete": False}},
        "budget_results", timeout_seconds=1,
    )
    result = node({})
    status = result["agent_statuses"]["budget_agent"]
    assert status["execution_status"] == "success"
    assert status["research_status"] == "degraded/no_evidence"


def test_free_provider_success_requires_actual_result_rows():
    node = safe_agent_node(
        "free_provider_agent",
        lambda _state: {"live_provider_context": {
            "bus_results": {"status": "ok", "buses": [{"operator": "Listed Bus"}]},
        }},
        "live_provider_context", timeout_seconds=1,
    )
    result = node({})
    assert result["agent_statuses"]["free_provider_agent"]["research_status"] == "success"


def test_free_provider_empty_payload_is_degraded():
    node = safe_agent_node(
        "free_provider_agent",
        lambda _state: {"live_provider_context": {
            "bus_results": {"status": "unavailable", "buses": []},
        }},
        "live_provider_context", timeout_seconds=1,
    )
    result = node({})
    assert result["agent_statuses"]["free_provider_agent"]["status"] == "degraded/no_evidence"


def test_empty_grounding_validator_mapping_is_degraded():
    from travel_planner.agent_runtime import safe_mapping_agent_node
    node = safe_mapping_agent_node(
        "grounding_validator",
        lambda _state: {"validated_research": {
            "transport_results": {"items": [], "rejected_items": []},
            "food_results": {"items": [], "rejected_items": []},
        }},
        timeout_seconds=1,
    )
    result = node({})
    status = result["agent_statuses"]["grounding_validator"]
    assert status["execution_status"] == "success"
    assert status["status"] == "degraded/no_evidence"
    assert status["grounded_items"] == 0
