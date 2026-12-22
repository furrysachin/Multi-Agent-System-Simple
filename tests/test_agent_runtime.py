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


def test_safe_node_merges_worker_state_update_without_nesting():
    node = safe_agent_node(
        "hotel_agent",
        lambda _state: {
            "hotel_results": {"status": "public_hotel_results", "hotels": [{"name": "Example"}]},
            "agent_statuses": {"hotel_api_agent": {"status": "success"}},
        },
        "hotel_results",
        timeout_seconds=1,
        max_attempts=1,
    )
    result = node({})
    assert result["hotel_results"]["status"] == "public_hotel_results"
    assert result["hotel_results"]["hotels"][0]["name"] == "Example"
    assert result["agent_statuses"]["hotel_api_agent"]["status"] == "success"
    assert result["agent_statuses"]["hotel_agent"]["status"] == "success"


def test_safe_node_wraps_plain_worker_result_once():
    node = safe_agent_node(
        "places_agent", lambda _state: {"status": "place_results"},
        "places_results", timeout_seconds=1, max_attempts=1,
    )
    result = node({})
    assert result["places_results"] == {"status": "place_results"}
