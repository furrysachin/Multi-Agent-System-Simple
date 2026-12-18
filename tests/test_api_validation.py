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



def test_live_health_is_available_without_backend(monkeypatch):
    import sys
    sys.modules.pop("backend", None)
    response = client.get("/health/live")
    assert response.status_code == 200
    assert response.json()["check"] == "live"


def test_ready_health_checks_database_connection(monkeypatch):
    import sys
    from types import SimpleNamespace

    class FakeCursor:
        def fetchone(self):
            return (1,)

    class FakeConnection:
        def execute(self, query):
            assert query == "SELECT 1"
            return FakeCursor()

    monkeypatch.setitem(sys.modules, "backend", SimpleNamespace(_conn=FakeConnection()))
    response = client.get("/health/ready")
    assert response.status_code == 200
    assert response.json()["database"] == "reachable"


def test_ready_health_returns_503_when_database_is_unavailable(monkeypatch):
    import sys
    from types import SimpleNamespace

    class BrokenConnection:
        def execute(self, query):
            raise RuntimeError("database offline")

    monkeypatch.setitem(sys.modules, "backend", SimpleNamespace(_conn=BrokenConnection()))
    response = client.get("/health/ready")
    assert response.status_code == 503



def test_saved_trip_api_requires_authentication():
    assert client.get("/api/trips").status_code == 401
    assert client.get("/api/auth/me").status_code == 401
    assert client.post("/api/trips", json={
        "request_text": "Plan Pune to Goa",
        "answer": "Draft itinerary",
    }).status_code == 401


def test_registration_fails_closed_without_auth_secret(monkeypatch):
    monkeypatch.delenv("AUTH_SECRET_KEY", raising=False)
    response = client.post("/api/auth/register", json={
        "email": "traveler@example.com",
        "password": "a-long-enough-password",
    })
    assert response.status_code == 503



def test_security_headers_are_present():
    response = client.get("/health/live")
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["x-frame-options"] == "DENY"
    assert "frame-ancestors 'none'" in response.headers["content-security-policy"]



def test_saved_trip_routes_scope_every_operation_to_authenticated_user(monkeypatch):
    from travel_planner import accounts

    monkeypatch.setenv("AUTH_SECRET_KEY", "test-secret-key-that-is-at-least-32-characters")
    user = {"id": "user-42", "email": "traveler@example.com"}
    monkeypatch.setattr(accounts, "get_user", lambda user_id: user if user_id == "user-42" else None)
    calls = {}
    monkeypatch.setattr(accounts, "save_trip", lambda user_id, request_text, answer, dashboard, title: (
        calls.update({"save_user": user_id}) or {"id": "trip-1", "title": title or "Trip"}
    ))
    monkeypatch.setattr(accounts, "list_trips", lambda user_id: (
        calls.update({"list_user": user_id}) or [{"id": "trip-1"}]
    ))
    monkeypatch.setattr(accounts, "get_trip", lambda user_id, trip_id: (
        calls.update({"read_user": user_id, "read_trip": trip_id}) or {"id": trip_id}
    ))
    monkeypatch.setattr(accounts, "delete_trip", lambda user_id, trip_id: (
        calls.update({"delete_user": user_id, "delete_trip": trip_id}) or True
    ))
    token = accounts.create_access_token("user-42")
    headers = {"Authorization": "Bearer " + token}

    created = client.post("/api/trips", headers=headers, json={
        "request_text": "Plan Pune to Goa",
        "answer": "Five-day itinerary",
        "dashboard": {"budget": {"currency": "INR"}},
    })
    assert created.status_code == 201
    assert created.json()["id"] == "trip-1"
    assert client.get("/api/trips", headers=headers).json()["trips"] == [{"id": "trip-1"}]
    assert client.get("/api/trips/trip-1", headers=headers).json()["id"] == "trip-1"
    assert client.delete("/api/trips/trip-1", headers=headers).status_code == 204
    assert set(calls.values()) == {"user-42", "trip-1"}
