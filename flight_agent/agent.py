from __future__ import annotations

from datetime import date
from typing import Any, TypedDict

from langgraph.graph import END, StateGraph

from .models import Flight, FlightRequest, FlightSearchResponse, Segment
from .serpapi_provider import SerpApiError, SerpApiFlightProvider


class AgentState(TypedDict, total=False):
    request: FlightRequest
    data: dict[str, Any]
    attempts: int
    retry: bool
    error: str
    response: FlightSearchResponse


def _text(value: Any) -> str | None:
    return value.strip() if isinstance(value, str) and value.strip() else None


def parse_flight(item: dict[str, Any], currency: str) -> Flight | None:
    """Normalize one Google Flights result; never invent missing route or fare data."""
    if not isinstance(item, dict):
        return None
    price = item.get("price")
    legs = item.get("flights")
    duration = item.get("total_duration")
    if (
        isinstance(price, bool)
        or not isinstance(price, (int, float))
        or price <= 0
        or not isinstance(legs, list)
        or not legs
        or isinstance(duration, bool)
        or not isinstance(duration, int)
        or duration <= 0
    ):
        return None

    segments: list[Segment] = []
    for leg in legs:
        if not isinstance(leg, dict):
            return None
        departure = leg.get("departure_airport")
        arrival = leg.get("arrival_airport")
        if not isinstance(departure, dict) or not isinstance(arrival, dict):
            return None
        values = {
            "airline": _text(leg.get("airline")),
            "flight_number": _text(leg.get("flight_number")),
            "departure_airport": _text(departure.get("id")),
            "departure_time": _text(departure.get("time")),
            "arrival_airport": _text(arrival.get("id")),
            "arrival_time": _text(arrival.get("time")),
        }
        if any(value is None for value in values.values()):
            return None
        segments.append(Segment(**values))

    layovers: list[str] = []
    raw_layovers = item.get("layovers")
    if isinstance(raw_layovers, list):
        for stop in raw_layovers:
            if not isinstance(stop, dict):
                continue
            airport = _text(stop.get("id"))
            minutes = stop.get("duration")
            if airport and isinstance(minutes, int) and not isinstance(minutes, bool) and minutes >= 0:
                layovers.append(
                    f"{airport} {minutes} min"
                    + (" overnight" if stop.get("overnight") is True else "")
                )

    return Flight(
        price=float(price),
        currency=currency,
        total_duration_minutes=duration,
        stops=len(segments) - 1,
        segments=segments,
        layovers=layovers,
        often_delayed=any(
            leg.get("often_delayed_by_over_30_min") is True for leg in legs
        ),
        booking_token=_text(item.get("booking_token")),
        departure_token=_text(item.get("departure_token")),
    )


class FlightAgent:
    """LangGraph flight research agent. It never books or pays."""

    def __init__(self, provider: Any | None = None):
        self.provider = provider
        graph = StateGraph(AgentState)
        graph.add_node("search", self._search)
        graph.add_node("rank", self._rank)
        graph.set_entry_point("search")
        graph.add_conditional_edges(
            "search",
            lambda state: "search" if state.get("retry") else "rank",
            {"search": "search", "rank": "rank"},
        )
        graph.add_edge("rank", END)
        self.graph = graph.compile()

    def run(self, request: FlightRequest | dict[str, Any]) -> FlightSearchResponse:
        try:
            req = (
                request
                if isinstance(request, FlightRequest)
                else FlightRequest.model_validate(request)
            )
            if req.outbound_date < date.today():
                return FlightSearchResponse(
                    status="error", warnings=["outbound_date is in the past"]
                )
            return self.graph.invoke(
                {"request": req, "attempts": 0, "retry": False}
            )["response"]
        except Exception as exc:  # noqa: BLE001
            return FlightSearchResponse(
                status="error", warnings=[f"Agent failed: {type(exc).__name__}"]
            )

    def _search(self, state: AgentState) -> AgentState:
        attempts = state.get("attempts", 0) + 1
        try:
            provider = self.provider or SerpApiFlightProvider()
            data = provider.search(state["request"])
            return {
                "data": data if isinstance(data, dict) else {},
                "attempts": attempts,
                "retry": False,
                "error": "",
            }
        except SerpApiError as exc:
            return {
                "data": {},
                "attempts": attempts,
                "retry": exc.retryable and attempts < 2,
                "error": str(exc),
            }
        except Exception as exc:  # noqa: BLE001
            return {
                "data": {},
                "attempts": attempts,
                "retry": attempts < 2,
                "error": f"Flight search failed ({type(exc).__name__})",
            }

    def _rank(self, state: AgentState) -> AgentState:
        req = state["request"]
        attempts = state.get("attempts", 0)
        if state.get("error"):
            return {
                "response": FlightSearchResponse(
                    status="error", warnings=[state["error"]], attempts=attempts
                )
            }

        data = state.get("data", {})
        unique: dict[tuple[tuple[str, str], ...], Flight] = {}
        for key in ("best_flights", "other_flights"):
            rows = data.get(key) or []
            if not isinstance(rows, list):
                continue
            for item in rows:
                try:
                    flight = parse_flight(item, req.currency)
                except (TypeError, ValueError, KeyError, AttributeError):
                    continue
                if flight is None:
                    continue
                if req.max_price is not None and flight.price > req.max_price:
                    continue
                if req.max_stops is not None and flight.stops > req.max_stops:
                    continue
                identity = tuple(
                    (segment.flight_number, segment.departure_time)
                    for segment in flight.segments
                )
                previous = unique.get(identity)
                if previous is None or flight.price < previous.price:
                    unique[identity] = flight

        ranked = sorted(
            unique.values(),
            key=lambda flight: (
                flight.price,
                flight.total_duration_minutes,
                flight.stops,
            ),
        )[: req.limit]
        if not ranked:
            return {
                "response": FlightSearchResponse(
                    status="no_results",
                    warnings=["No matching flights found."],
                    attempts=attempts,
                )
            }

        warnings = [
            "Fares are from search time; confirm price and availability with the airline or provider. Nothing was booked."
        ]
        if req.return_date:
            warnings.append(
                "The response lists outbound options only; return-flight options are not included."
            )
        insights = data.get("price_insights")
        price_level = insights.get("price_level") if isinstance(insights, dict) else None
        return {
            "response": FlightSearchResponse(
                status="success",
                flights=ranked,
                price_level=price_level if isinstance(price_level, str) else None,
                warnings=warnings,
                attempts=attempts,
            )
        }
