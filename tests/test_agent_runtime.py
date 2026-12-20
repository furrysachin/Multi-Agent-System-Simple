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


def test_safe_node_preserves_specialist_state_fragments():
    node = safe_agent_node(
        "flight_agent",
        lambda _state: {
            "flight_results": "flight research",
            "live_provider_context": {"public_flight_fares": {"status": "no_fares_found"}},
        },
        "flight_results",
        timeout_seconds=1,
        max_attempts=1,
    )
    result = node({})
    assert result["flight_results"] == "flight research"
    assert result["live_provider_context"]["public_flight_fares"]["status"] == "no_fares_found"
    assert result["agent_statuses"]["flight_agent"]["status"] == "success"
