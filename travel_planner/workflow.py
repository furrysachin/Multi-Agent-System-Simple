from __future__ import annotations

import re
from datetime import timedelta
from typing import Any, TypedDict

from langgraph.graph import END, START, StateGraph

from flight_agent import FlightAgent
from food_agent import FoodAgent
from hotel_agent import HotelAgent
from train_agent import TrainAgent

from .models import TripRequest

AIRPORT_CODES = {
    "ahmedabad": "AMD", "amritsar": "ATQ", "bengaluru": "BLR", "bangalore": "BLR",
    "bhopal": "BHO", "bhubaneswar": "BBI", "chandigarh": "IXC", "chennai": "MAA",
    "cochin": "COK", "coimbatore": "CJB", "delhi": "DEL", "goa": "GOI",
    "hyderabad": "HYD", "indore": "IDR", "jaipur": "JAI", "jammu": "IXJ",
    "kochi": "COK", "kolkata": "CCU", "lucknow": "LKO", "madurai": "IXM",
    "mangalore": "IXE", "mumbai": "BOM", "nagpur": "NAG", "patna": "PAT",
    "pune": "PNQ", "raipur": "RPR", "ranchi": "IXR", "srinagar": "SXR",
    "surat": "STV", "thiruvananthapuram": "TRV", "trivandrum": "TRV",
    "tiruchirappalli": "TRZ", "udaipur": "UDR", "varanasi": "VNS",
    "vijayawada": "VGA", "visakhapatnam": "VTZ",
}


class PlannerState(TypedDict, total=False):
    request: TripRequest
    flights: dict[str, Any]
    trains: dict[str, Any]
    hotels: dict[str, Any]
    food: dict[str, Any]
    result: dict[str, Any]


def _dump(value: Any) -> dict[str, Any]:
    if hasattr(value, "model_dump"):
        return value.model_dump(mode="json")
    return value if isinstance(value, dict) else {}


def _safe_agent(call, label: str) -> dict[str, Any]:
    try:
        return _dump(call())
    except Exception as exc:  # noqa: BLE001
        return {"status": "error", "warnings": [f"{label} agent failed ({type(exc).__name__})"]}


def build_graph(agents: dict[str, Any] | None = None):
    adapters = agents or {}

    def flight_node(state: PlannerState) -> PlannerState:
        req = state["request"]
        source, target = AIRPORT_CODES.get(req.origin.casefold()), AIRPORT_CODES.get(req.destination.casefold())
        if not source or not target:
            return {"flights": {"status": "error", "flights": [], "warnings": ["Flight search skipped: no verified IATA mapping for one or both cities."]}}
        agent = adapters.get("flight") or FlightAgent()
        data = _safe_agent(lambda: agent.run({"departure_id": source, "arrival_id": target, "outbound_date": req.departure_date, "adults": req.travelers, "currency": req.currency, "limit": req.result_limit}), "Flight")
        return {"flights": data}

    def train_node(state: PlannerState) -> PlannerState:
        req = state["request"]
        agent = adapters.get("train") or TrainAgent()
        data = _safe_agent(lambda: agent.run(req.origin, req.destination, req.departure_date, travel_class=req.travel_class, fares=req.result_limit, limit=req.result_limit, passengers=req.travelers), "Train")
        return {"trains": data}

    def hotel_node(state: PlannerState) -> PlannerState:
        req = state["request"]
        if req.nights == 0:
            return {"hotels": {"status": "skipped", "hotels": [], "warnings": ["One-day trip: hotel search skipped."]}}
        agent = adapters.get("hotel") or HotelAgent()
        data = _safe_agent(lambda: agent.run({"origin": req.origin, "destination": req.destination, "country": "India", "start_date": req.departure_date, "end_date": req.checkout_date, "travelers": req.travelers, "currency": req.currency, "limit": req.result_limit}), "Hotel")
        return {"hotels": data}

    def food_node(state: PlannerState) -> PlannerState:
        req = state["request"]
        agent = adapters.get("food") or FoodAgent()
        data = _safe_agent(lambda: agent.run({"query": f"best local food restaurants regional cuisine in {req.destination}", "location": req.destination, "limit": req.result_limit}), "Food")
        return {"food": data}

    def budget_node(state: PlannerState) -> PlannerState:
        req = state["request"]
        flights, trains, hotels, food = (state.get(k, {}) for k in ("flights", "trains", "hotels", "food"))
        flight_rows, train_rows = flights.get("flights", []), trains.get("trains", [])
        hotel_rows = hotels.get("hotels", [])
        flight_total = min((float(x["price"]) for x in flight_rows if isinstance(x, dict) and isinstance(x.get("price"), (int, float)) and not isinstance(x.get("price"), bool) and x["price"] > 0), default=None)
        train_quotes = []
        for item in train_rows:
            if not isinstance(item, dict) or not isinstance(item.get("fare"), (int, float)) or isinstance(item.get("fare"), bool) or item["fare"] <= 0:
                continue
            quoted = item.get("fare_passengers")
            if quoted == req.travelers:
                train_quotes.append(float(item["fare"]))
            elif quoted == 1:
                train_quotes.append(float(item["fare"]) * req.travelers)
            elif quoted is None and req.travelers == 1:
                train_quotes.append(float(item["fare"]))
        train_total = min(train_quotes, default=None)
        hotel_total = None
        for item in hotel_rows:
            if not isinstance(item, dict):
                continue
            total, nightly = item.get("stay_total"), item.get("nightly_price")
            if isinstance(total, (int, float)) and not isinstance(total, bool) and total > 0:
                hotel_total = float(total) * req.rooms
                break
            if isinstance(nightly, (int, float)) and not isinstance(nightly, bool) and nightly > 0 and req.nights:
                hotel_total = float(nightly) * req.nights * req.rooms
                break
        food_total = req.food_budget_per_person_per_day * req.days * req.travelers
        fixed_costs = (hotel_total or 0) + food_total
        fixed_costs_complete = req.nights == 0 or hotel_total is not None
        warnings = [w for section in (flights, trains, hotels, food) for w in section.get("warnings", [])]
        warnings.extend(["Flight and train totals are alternative transport scenarios, not added together.", "Flight and train options cover the outbound leg only; return transport is excluded.", "Food spend is an editable estimate, not a restaurant quote. Local transport, attractions, shopping and unlisted fees are excluded.", "Search results and prices can change. Verify provider details before purchase. No booking or payment was made."])
        return {"result": {
            "status": "success" if any(x.get("status") == "success" for x in (flights, trains, hotels, food)) else "partial",
            "request": req.model_dump(mode="json"), "flights": flights, "trains": trains, "hotels": hotels, "food": food,
            "budget": {
                "currency": req.currency, "transport_scope": "one-way outbound quotes only; return transport excluded", "flight_quote_total": flight_total, "train_quote_total": train_total,
                "hotel_stay_total": hotel_total, "food_estimate_total": food_total,
                "food_estimate_basis": f"₹{req.food_budget_per_person_per_day:,} per person per day × {req.travelers} travellers × {req.days} days",
                "flight_scenario_total": round(fixed_costs + flight_total, 2) if flight_total is not None and fixed_costs_complete else None,
                "train_scenario_total": round(fixed_costs + train_total, 2) if train_total is not None and fixed_costs_complete else None,
                "hotel_estimate_basis": f"{req.rooms} room(s) × {req.nights} night(s); source stay total used when available, otherwise nightly price × nights × rooms",
                "excluded": ["local transport", "paid attractions", "shopping", "unlisted taxes and fees"],
            },
            "itinerary": [{"day": n, "date": (req.departure_date + timedelta(days=n - 1)).isoformat(), "suggestion": "Explore the destination and choose from the verified places and restaurants below."} for n in range(1, req.days + 1)],
            "warnings": warnings,
        }}

    graph = StateGraph(PlannerState)
    graph.add_node("flights", flight_node)
    graph.add_node("trains", train_node)
    graph.add_node("hotels", hotel_node)
    graph.add_node("food", food_node)
    graph.add_node("budget", budget_node)
    for node in ("flights", "trains", "hotels", "food"):
        graph.add_edge(START, node)
    graph.add_edge(["flights", "trains", "hotels", "food"], "budget")
    graph.add_edge("budget", END)
    return graph.compile()


def parse_chat_message(message: str) -> dict[str, Any]:
    text = " ".join(message.strip().split())
    route = re.search(r"(?:^|\bfrom\s+)([A-Za-z][A-Za-z .'-]{1,50}?)\s+(?:to|se|से)\s+([A-Za-z][A-Za-z .'-]{1,50}?)(?=\s+(?:for|with|on|from|budget|under|\d+\s*(?:day|days|din|दिन|people|persons|travellers|travelers|log|लोग))|[,.!?]|$)", text, re.IGNORECASE)
    if not route:
        return {"status": "needs_details", "message": "Please mention a clear route, for example: Plan a trip from Delhi to Pune."}
    days = re.search(r"(\d+)\s*(?:days?|din|दिन)", text, re.IGNORECASE)
    people = re.search(r"(\d+)\s*(?:people|persons?|travellers?|travelers?|log|लोग)", text, re.IGNORECASE)
    trip_date = re.search(r"\b(20\d{2}-\d{2}-\d{2})\b", text)
    return {"origin": route.group(1).strip(), "destination": route.group(2).strip(), "days": int(days.group(1)) if days else 3, "travelers": int(people.group(1)) if people else 1, "travelers_explicit": people is not None, "departure_date": trip_date.group(1) if trip_date else None}


def plan_trip(request: TripRequest, agents: dict[str, Any] | None = None) -> dict[str, Any]:
    return build_graph(agents).invoke({"request": request})["result"]
