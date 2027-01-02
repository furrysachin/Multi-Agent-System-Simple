from __future__ import annotations

from math import asin, cos, radians, sin, sqrt
from typing import Any, TypedDict
from urllib.parse import quote

from langgraph.graph import END, StateGraph
from pydantic import ValidationError

from .models import FoodRequest, FoodSearchResponse, Restaurant
from .serpapi_provider import SerpApiError, SerpApiFoodProvider


class AgentState(TypedDict, total=False):
    request: FoodRequest
    data: dict
    attempts: int
    retry: bool
    error: str
    response: FoodSearchResponse


def distance_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    a = (
        sin(radians(lat2 - lat1) / 2) ** 2
        + cos(radians(lat1))
        * cos(radians(lat2))
        * sin(radians(lon2 - lon1) / 2) ** 2
    )
    return round(12742 * asin(sqrt(a)), 2)


def score(place: Restaurant) -> float:
    """Weighted rating: a 4.9 with 5 reviews should not beat a 4.7 with 2000."""
    return ((place.rating or 0) * place.reviews + 4.0 * 50) / (place.reviews + 50)


def parse_place(item: dict, req: FoodRequest) -> Restaurant | None:
    name = str(item.get("title") or "").strip()
    state = item.get("open_state")
    if not name or "permanently closed" in str(state).lower():
        return None
    gps = item.get("gps_coordinates") or {}
    distance = None
    if req.latitude is not None and "latitude" in gps and "longitude" in gps:
        distance = distance_km(
            req.latitude, req.longitude, gps["latitude"], gps["longitude"]
        )
    place_id = item.get("place_id")
    return Restaurant(
        name=name,
        rating=item.get("rating"),
        reviews=item.get("reviews") or 0,
        price=item.get("price"),
        type=item.get("type"),
        address=item.get("address"),
        open_state=state,
        phone=item.get("phone"),
        website=item.get("website"),
        distance_km=distance,
        image_url=item.get("thumbnail") or item.get("thumbnail_url"),
        description=item.get("description"),
        maps_url=(
            "https://www.google.com/maps/search/?api=1"
            f"&query={quote(name)}&query_place_id={quote(place_id)}"
        )
        if place_id
        else None,
    )


class FoodAgent:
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

    def run(self, request: FoodRequest | dict) -> FoodSearchResponse:
        try:
            req = FoodRequest.model_validate(request)
        except ValidationError as exc:
            return FoodSearchResponse(
                status="error",
                warnings=[f"Invalid request: {exc.error_count()} validation error(s)"],
            )

        return self.graph.invoke(
            {"request": req, "attempts": 0}
        )["response"]

    def _search(self, state: AgentState) -> AgentState:
        attempts = state["attempts"] + 1
        try:
            provider = self.provider or SerpApiFoodProvider()
            data = provider.search(state["request"])
            return {
                "data": data,
                "attempts": attempts,
                "retry": False,
                "error": "",
            }
        except SerpApiError as exc:
            retry = exc.retryable and attempts < 2
            return {
                "data": {},
                "attempts": attempts,
                "retry": retry,
                "error": str(exc),
            }

    def _rank(self, state: AgentState) -> AgentState:
        req, attempts = state["request"], state["attempts"]
        if state.get("error"):
            return {
                "response": FoodSearchResponse(
                    status="error",
                    warnings=[state["error"]],
                    attempts=attempts,
                )
            }
        data = state["data"]
        rows = data.get("local_results") or []
        if not rows and data.get("place_results"):
            rows = [data["place_results"]]
        places: dict[tuple, Restaurant] = {}
        for item in rows:
            try:
                place = parse_place(item, req)
            except (TypeError, ValueError):
                continue
            if not place:
                continue
            if req.min_rating is not None and (place.rating or 0) < req.min_rating:
                continue
            if req.max_distance_km is not None and (
                place.distance_km is None
                or place.distance_km > req.max_distance_km
            ):
                continue
            places.setdefault((place.name.casefold(), place.address), place)
        ranked = sorted(places.values(), key=score, reverse=True)[: req.limit]
        warnings = (
            ["Hours and ratings can change; check before going. Nothing was ordered."]
            if ranked
            else ["No matching places found."]
        )
        return {
            "response": FoodSearchResponse(
                status="success" if ranked else "no_results",
                restaurants=ranked,
                warnings=warnings,
                attempts=attempts,
            )
        }
