from __future__ import annotations

from datetime import timedelta
from typing import Any, TypedDict

from langgraph.graph import END, START, StateGraph

from budget_agent import calculate_budget
from flight_agent import FlightAgent
from hotel_agent import HotelAgent
from train_agent import TrainAgent

from .intent import _fallback
from .models import TripRequest

AIRPORT_CODES = {
    "ahmedabad": "AMD", "amritsar": "ATQ", "bengaluru": "BLR", "bangalore": "BLR",
    "bhopal": "BHO", "bhubaneswar": "BBI", "chandigarh": "IXC", "chennai": "MAA",
    "cochin": "COK", "coimbatore": "CJB", "delhi": "DEL", "goa": "GOI",
    "hyderabad": "HYD", "indore": "IDR", "jaipur": "JAI", "jammu": "IXJ",
    "kochi": "COK", "kolkata": "CCU", "kolkatta": "CCU", "calcutta": "CCU", "lucknow": "LKO", "madurai": "IXM",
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
    flights_return: dict[str, Any]
    trains_return: dict[str, Any]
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
            error = {"status": "error", "flights": [], "warnings": ["Flight search skipped: no verified IATA mapping for one or both cities."]}
            return {"flights": error, "flights_return": error}
        agent = adapters.get("flight") or FlightAgent()
        outbound = _safe_agent(lambda: agent.run({"departure_id": source, "arrival_id": target, "outbound_date": req.departure_date, "adults": req.travelers, "currency": req.currency, "limit": req.result_limit}), "Outbound flight")
        return_day = req.departure_date + timedelta(days=req.days - 1)
        returning = _safe_agent(lambda: agent.run({"departure_id": target, "arrival_id": source, "outbound_date": return_day, "adults": req.travelers, "currency": req.currency, "limit": req.result_limit}), "Return flight")
        return {"flights": outbound, "flights_return": returning}

    def train_node(state: PlannerState) -> PlannerState:
        req = state["request"]
        agent = adapters.get("train") or TrainAgent()
        return_day = req.departure_date + timedelta(days=req.days - 1)
        try:
            outbound = _safe_agent(
                lambda: agent.run(
                    req.origin,
                    req.destination,
                    req.departure_date,
                    travel_class=req.travel_class,
                    fares=req.result_limit,
                    limit=req.result_limit,
                    passengers=req.travelers,
                ),
                "Outbound train",
            )
            returning = _safe_agent(
                lambda: agent.run(
                    req.destination,
                    req.origin,
                    return_day,
                    travel_class=req.travel_class,
                    fares=req.result_limit,
                    limit=req.result_limit,
                    passengers=req.travelers,
                ),
                "Return train",
            )
            return {"trains": outbound, "trains_return": returning}
        finally:
            # TrainAgent owns an HTTP client when constructed by this node.
            # Close it after both directional searches to avoid leaking sockets.
            close = getattr(agent, "close", None)
            if callable(close):
                close()

    def hotel_node(state: PlannerState) -> PlannerState:
        req = state["request"]
        if req.nights == 0:
            return {"hotels": {"status": "skipped", "hotels": [], "warnings": ["One-day trip: hotel search skipped."]}}
        agent = adapters.get("hotel") or HotelAgent()
        data = _safe_agent(lambda: agent.run({"origin": req.origin, "destination": req.destination, "country": "India", "start_date": req.departure_date, "end_date": req.checkout_date, "travelers": req.travelers, "currency": req.currency, "limit": req.result_limit}), "Hotel")
        return {"hotels": data}

    def food_node(state: PlannerState) -> PlannerState:
        # Food is opt-in: ask for dietary preference in the chat before searching.
        return {"food": {
            "status": "skipped",
            "restaurants": [],
            "warnings": ["Food recommendations are waiting for your preference in chat."],
        }}

    def budget_node(state: PlannerState) -> PlannerState:
        req = state["request"]
        flights, trains, hotels, food = (state.get(k, {}) for k in ("flights", "trains", "hotels", "food"))
        flights_return = state.get("flights_return", {})
        trains_return = state.get("trains_return", {})
        hotel_rows = hotels.get("hotels", [])

        def lowest_flight_per_person(section: dict[str, Any]) -> float | None:
            prices = [row.get("price") for row in section.get("flights", [])
                      if isinstance(row, dict) and isinstance(row.get("price"), (int, float))
                      and not isinstance(row.get("price"), bool) and row["price"] > 0]
            return min(prices) / req.travelers if prices else None

        def lowest_train_per_person(section: dict[str, Any]) -> float | None:
            quotes = []
            for row in section.get("trains", []):
                if not isinstance(row, dict):
                    continue
                fare, quoted = row.get("fare"), row.get("fare_passengers")
                if not isinstance(fare, (int, float)) or isinstance(fare, bool) or fare <= 0:
                    continue
                if quoted == 1:
                    quotes.append(float(fare))
                elif quoted == req.travelers:
                    quotes.append(float(fare) / req.travelers)
                elif quoted is None and req.travelers == 1:
                    quotes.append(float(fare))
            return min(quotes, default=None)

        hotel_rate = None
        valid_hotels = []
        for hotel in hotel_rows:
            if not isinstance(hotel, dict):
                continue
            nightly, stay = hotel.get("nightly_price"), hotel.get("stay_total")
            # Prefer the provider's exact stay quote. Deriving from a rounded
            # nightly display can otherwise make the budget differ by ₹1 or more.
            if req.nights and isinstance(stay, (int, float)) and not isinstance(stay, bool) and stay > 0:
                rate = float(stay) / req.nights
            elif isinstance(nightly, (int, float)) and not isinstance(nightly, bool) and nightly > 0:
                rate = float(nightly)
            else:
                rate = None
            if rate is not None:
                valid_hotels.append((rate, hotel))
        if valid_hotels:
            valid_hotels.sort(key=lambda pair: pair[0])
            hotel_rate, cheapest_hotel = valid_hotels[0]
            for hotel in hotel_rows:
                if isinstance(hotel, dict):
                    hotel["budget_selected"] = hotel is cheapest_hotel

        common = {
            "days": req.days, "travelers": req.travelers, "rooms": req.rooms,
            "room_night_price": hotel_rate,
            "food_per_person_day": req.food_budget_per_person_per_day,
        }
        flight_budget = calculate_budget(
            **common, outbound_fare=lowest_flight_per_person(flights),
            return_fare=lowest_flight_per_person(flights_return),
        )
        train_budget = calculate_budget(
            **common, outbound_fare=lowest_train_per_person(trains),
            return_fare=lowest_train_per_person(trains_return),
        )
        flight_budget["transport"] = "flight"
        train_budget["transport"] = "train"
        hotel_total = None if hotel_rate is None else hotel_rate * req.nights * req.rooms
        warnings = [w for section in (flights, flights_return, trains, trains_return, hotels, food)
                    for w in section.get("warnings", [])]
        warnings.extend([
            "Flight and train totals are alternative transport scenarios, not added together.",
            "Return transport is searched separately for the final trip day.",
            "Cheapest hotel with a verified price is preselected for the estimate; hotel quotes may be per room.",
            "Food, local transport and sightseeing are estimates, not provider quotes.",
            "Search-time prices can change. Verify provider details before purchase. No booking or payment was made.",
        ])
        return {"result": {
            "status": "success" if any(section.get("status") == "success" for section in (flights, flights_return, trains, trains_return, hotels, food)) else "partial",
            "request": req.model_dump(mode="json"),
            "flights": flights, "flights_return": flights_return,
            "trains": trains, "trains_return": trains_return,
            "hotels": hotels, "food": food,
            "budget": {
                "currency": req.currency,
                "flight": flight_budget,
                "train": train_budget,
                "hotel_stay_total": hotel_total,
                "hotel_nightly_price": hotel_rate,
                "hotel_estimate_basis": f"{req.rooms} room(s) × {req.nights} night(s)",
                "food_estimate_total": req.food_budget_per_person_per_day * req.days * req.travelers,
                "food_estimate_basis": f"₹{req.food_budget_per_person_per_day:,} per person per day × {req.travelers} travellers × {req.days} days",
                "flight_quote_total": lowest_flight_per_person(flights),
                "train_quote_total": lowest_train_per_person(trains),
                "flight_scenario_total": flight_budget["known_total"] if flight_budget["complete"] else None,
                "train_scenario_total": train_budget["known_total"] if train_budget["complete"] else None,
                "excluded": ["shopping", "unlisted taxes and fees"],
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
    parsed = _fallback(message)
    if parsed is None:
        return {"status": "needs_details", "message": "Please mention a clear route, for example: Plan a trip from Delhi to Pune."}
    return parsed

def plan_trip(request: TripRequest, agents: dict[str, Any] | None = None) -> dict[str, Any]:
    return build_graph(agents).invoke({"request": request})["result"]
