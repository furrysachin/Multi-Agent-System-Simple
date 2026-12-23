from fastapi.testclient import TestClient

from app import app


client = TestClient(app)


def test_health_endpoint_reports_database_ok(monkeypatch):
    import backend
    monkeypatch.setattr(backend, "database_health", lambda: {"status": "ok", "host": "test-db"})
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json()["database"]["status"] == "ok"


def test_health_endpoint_degrades_when_database_is_down(monkeypatch):
    import backend
    monkeypatch.setattr(backend, "database_health", lambda: {"status": "down", "host": "db", "error": "OperationalError"})
    response = client.get("/health")
    assert response.status_code == 503
    assert response.json()["status"] == "degraded"


def test_chat_rejects_blank_message():
    response = client.post("/chat", json={"message": "   "})
    assert response.status_code == 422


def test_chat_rejects_oversized_message():
    response = client.post("/chat", json={"message": "x" * 4001})
    assert response.status_code == 422
