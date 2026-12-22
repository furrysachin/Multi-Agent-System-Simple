from fastapi.testclient import TestClient

from app import app


client = TestClient(app)


def test_health_endpoint_is_liveness_only():
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"


def test_chat_rejects_blank_message():
    response = client.post("/chat", json={"message": "   "})
    assert response.status_code == 422


def test_chat_rejects_oversized_message():
    response = client.post("/chat", json={"message": "x" * 4001})
    assert response.status_code == 422


def test_chat_route_delegates_to_agent_runtime(monkeypatch):
    import sys
    from types import ModuleType

    fake_backend = ModuleType("backend")
    fake_backend.run_travel_agent = lambda message, thread_id: {
        "thread_id": thread_id,
        "answer": f"Planned from: {message}",
        "agent_statuses": {"flight_agent": {"status": "success"}},
    }
    monkeypatch.setitem(sys.modules, "backend", fake_backend)

    response = client.post(
        "/chat",
        json={"message": "Plan Pune to Goa", "thread_id": "ci-thread"},
    )

    assert response.status_code == 200
    payload = response.json()
    assert payload["thread_id"] == "ci-thread"
    assert "Pune to Goa" in payload["answer"]
    assert payload["agent_statuses"]["flight_agent"]["status"] == "success"


def test_streaming_route_emits_status_token_and_done_events(monkeypatch):
    import sys
    from types import ModuleType

    fake_backend = ModuleType("backend")
    fake_backend.stream_travel_agent = lambda message, thread_id: iter([
        {"type": "status", "stage": "research", "agent": "hotel_api_agent",
         "status": "success", "content": "Hotel API completed."},
        {"type": "token", "content": "Your trip plan"},
        {"type": "done", "thread_id": thread_id, "hotel_cards": [], "place_cards": []},
    ])
    monkeypatch.setitem(sys.modules, "backend", fake_backend)

    response = client.post(
        "/chat/stream",
        json={"message": "Plan Pune to Goa", "thread_id": "ci-stream"},
    )

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/event-stream")
    assert '"agent": "hotel_api_agent"' in response.text
    assert '"type": "token"' in response.text
    assert '"type": "done"' in response.text
