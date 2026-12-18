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
