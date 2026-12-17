from fastapi.testclient import TestClient

import app as app_module
from app import app

client = TestClient(app)


def test_bus_stations_endpoint_returns_provider_status(monkeypatch):
    monkeypatch.setattr(
        "travel_planner.etravelsmart.get_stations",
        lambda: {"status": "not_configured", "provider": "eTravelSmart"},
    )
    response = client.get("/api/bus/stations")
    assert response.status_code == 200
    assert response.json()["status"] == "not_configured"


def test_bus_search_endpoint_calls_read_only_provider(monkeypatch):
    monkeypatch.setattr(
        "travel_planner.etravelsmart.search_available_buses",
        lambda source, destination, journey_date: {
            "status": "bus_results",
            "source_city": source,
            "destination_city": destination,
            "journey_date": journey_date,
            "buses": [],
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
    assert response.json()["status"] == "bus_results"


def test_bus_search_rejects_same_city(monkeypatch):
    response = client.post(
        "/api/bus/search",
        json={
            "source_city": "Pune",
            "destination_city": "Pune",
            "journey_date": "2027-01-10",
        },
    )
    assert response.status_code == 422


def test_bus_layout_endpoint_is_read_only(monkeypatch):
    monkeypatch.setattr(
        "travel_planner.etravelsmart.get_bus_layout",
        lambda *args: {"status": "seat_layout", "seats": []},
    )
    response = client.post(
        "/api/bus/layout",
        json={
            "source_city": "Pune",
            "destination_city": "Mumbai",
            "journey_date": "2027-01-10",
            "inventory_type": 1,
            "route_schedule_id": "route-123",
        },
    )
    assert response.status_code == 200
    assert response.json()["status"] == "seat_layout"
