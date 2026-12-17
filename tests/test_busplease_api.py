from fastapi.testclient import TestClient

from app import app

client = TestClient(app)


def test_bus_search_endpoint_calls_busplease(monkeypatch):
    monkeypatch.setattr(
        "travel_planner.busplease.search_buses",
        lambda source, destination, journey_date: {
            "status": "bus_results",
            "origin": source,
            "destination": destination,
            "journey_date": journey_date,
            "buses": [{"seats_left": 3}],
        },
    )
    response = client.post(
        "/api/bus/search",
        json={
            "source_city": "Pune",
            "destination_city": "Mumbai",
            "journey_date": "2027-01-10",
        },
    )
    assert response.status_code == 200
    assert response.json()["provider"] == "BusPlease"
    assert response.json()["buses"][0]["seats_left"] == 3


def test_bus_search_endpoint_rejects_same_city():
    response = client.post(
        "/api/bus/search",
        json={
            "source_city": "Pune",
            "destination_city": "Pune",
            "journey_date": "2027-01-10",
        },
    )
    assert response.status_code == 422


def test_bus_search_endpoint_validates_required_fields():
    response = client.post("/api/bus/search", json={"source_city": "Pune"})
    assert response.status_code == 422
