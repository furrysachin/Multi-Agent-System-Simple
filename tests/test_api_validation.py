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
