from datetime import date, timedelta

from fastapi.testclient import TestClient

from travel_planner.api import app
from travel_planner.models import TripRequest
from travel_planner.workflow import build_graph, parse_chat_message


class FakeAgent:
    def __init__(self, payload):
        self.payload = payload
        self.calls = []

    def run(self, request, *args, **kwargs):
        self.calls.append((request, args, kwargs))
        return self.payload


def test_three_day_trip_uses_two_hotel_nights():
    request = TripRequest(origin="Delhi", destination="Pune", departure_date=date.today() + timedelta(days=10), days=3, travelers=2)
    assert request.nights == 2
    assert request.checkout_date == request.departure_date + timedelta(days=2)


def test_chat_parser_extracts_route_days_and_passengers():
    parsed = parse_chat_message("Plan a 3 day trip from Delhi to Pune for 2 people")
    assert parsed["origin"] == "Delhi"
    assert parsed["destination"] == "Pune"
    assert parsed["days"] == 3
    assert parsed["travelers"] == 2


def test_parallel_agents_and_budget_keep_transport_modes_separate():
    request = TripRequest(origin="Delhi", destination="Pune", departure_date=date.today() + timedelta(days=10), days=3, travelers=2, food_budget_per_person_per_day=500)
    agents = {
        "flight": FakeAgent({"status": "success", "flights": [{"price": 8000}], "warnings": []}),
        "train": FakeAgent({"status": "success", "trains": [{"fare": 500, "fare_passengers": 1}], "warnings": []}),
        "hotel": FakeAgent({"status": "success", "hotels": [{"stay_total": 3000}], "warnings": []}),
        "food": FakeAgent({"status": "success", "restaurants": [], "warnings": []}),
    }
    result = build_graph(agents).invoke({"request": request})["result"]
    assert result["budget"]["food_estimate_total"] == 3000
    assert result["budget"]["hotel_stay_total"] == 3000
    assert result["budget"]["flight_scenario_total"] == 14000
    assert result["budget"]["train_scenario_total"] == 7000
    assert all(agents[name].calls for name in agents)


def test_chat_api_asks_for_departure_date_when_missing():
    response = TestClient(app).post("/api/trips/chat", json={"message": "Delhi to Pune 3 days"})
    assert response.status_code == 200
    assert response.json()["status"] == "needs_details"
    assert "date" in response.json()["message"].lower()


def test_chat_parser_rejects_missing_route():
    assert parse_chat_message("Plan my holiday")["status"] == "needs_details"


def test_one_day_trip_skips_hotel_search():
    request = TripRequest(origin="Delhi", destination="Pune", departure_date=date.today() + timedelta(days=10), days=1)
    hotels = FakeAgent({"status": "success", "hotels": [], "warnings": []})
    graph = build_graph({"hotel": hotels, "flight": FakeAgent({"status": "no_results", "flights": []}), "train": FakeAgent({"status": "no_results", "trains": []}), "food": FakeAgent({"status": "no_results", "restaurants": []})})
    result = graph.invoke({"request": request})["result"]
    assert result["hotels"]["status"] == "skipped"
    assert hotels.calls == []
