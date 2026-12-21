from fastapi.testclient import TestClient

from app import app

client = TestClient(app)


def test_live_bus_search_endpoint_is_removed_in_dataset_only_mode():
    response = client.post(
        "/api/bus/search",
        json={"source_city": "Pune", "destination_city": "Mumbai", "journey_date": "2027-01-10"},
    )
    assert response.status_code == 404


def test_live_bus_search_endpoint_remains_removed_for_same_city_request():
    response = client.post(
        "/api/bus/search",
        json={"source_city": "Pune", "destination_city": "Pune", "journey_date": "2027-01-10"},
    )
    assert response.status_code == 404


def test_live_bus_search_endpoint_is_not_exposed_without_payload():
    response = client.post("/api/bus/search", json={"source_city": "Pune"})
    assert response.status_code == 404
