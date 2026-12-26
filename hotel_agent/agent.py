from __future__ import annotations

from datetime import date
from typing import Any, TypedDict
from urllib.parse import urlparse

from langgraph.graph import END, StateGraph

from .models import Hotel, HotelRequest, HotelSearchResponse
from .serpapi_provider import SerpApiError, SerpApiHotelProvider


class AgentState(TypedDict, total=False):
    request: HotelRequest
    data: dict[str, Any]
    attempts: int
    retry: bool
    error: str
    response: HotelSearchResponse


def _positive_number(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or value <= 0:
        return None
    return float(value)


def _https_url(value: Any) -> str | None:
    if not isinstance(value, str):
        return None
    try:
        parsed = urlparse(value)
        return value if parsed.scheme == "https" and parsed.netloc else None
    except ValueError:
        return None


def _first_image(item: dict[str, Any]) -> str | None:
    images = item.get("images")
    if not isinstance(images, list):
        return None
    for image in images:
        if isinstance(image, dict):
            url = _https_url(image.get("original_image")) or _https_url(
                image.get("thumbnail")
            )
            if url:
                return url
    return None


def parse_hotel(item: dict[str, Any], request: HotelRequest) -> Hotel | None:
    """Normalize one Google Hotels property without inventing missing values."""
    name = item.get("name")
    if not isinstance(name, str) or not name.strip():
        return None

    nightly_data = item.get("rate_per_night")
    total_data = item.get("total_rate")
    nightly = _positive_number(
        nightly_data.get("extracted_lowest")
        if isinstance(nightly_data, dict)
        else None
    )
    total = _positive_number(
        total_data.get("extracted_lowest") if isinstance(total_data, dict) else None
    )
    rating = _positive_number(item.get("overall_rating"))
    if rating is not None and rating > 5:
        rating = None

    reviews = item.get("reviews")
    if isinstance(reviews, bool) or not isinstance(reviews, int) or reviews < 0:
        reviews = None
    hotel_class = item.get("extracted_hotel_class")
    if isinstance(hotel_class, bool) or not isinstance(hotel_class, int):
        hotel_class = None

    amenities = item.get("amenities")
    if not isinstance(amenities, list):
        amenities = []
    amenities = [value.strip() for value in amenities if isinstance(value, str) and value.strip()][:12]

    gps = item.get("gps_coordinates")
    if not isinstance(gps, dict):
        gps = {}
    latitude = gps.get("latitude")
    longitude = gps.get("longitude")
    if not isinstance(latitude, (int, float)) or isinstance(latitude, bool) or not -90 <= latitude <= 90:
        latitude = None
    if not isinstance(longitude, (int, float)) or isinstance(longitude, bool) or not -180 <= longitude <= 180:
        longitude = None

    image_url = _first_image(item)
    source_url = _https_url(item.get("link"))
    values = {
        "nightly_price": nightly,
        "stay_total": total,
        "rating": rating,
        "image_url": image_url,
        "source_url": source_url,
    }
    missing_fields = [field for field, value in values.items() if value is None]

    return Hotel(
        name=name.strip(),
        nightly_price=nightly,
        stay_total=total,
        currency=request.currency if nightly is not None or total is not None else None,
        rating=rating,
        reviews=reviews,
        hotel_class=hotel_class,
        amenities=amenities,
        image_url=image_url,
        source_url=source_url,
        latitude=float(latitude) if latitude is not None else None,
        longitude=float(longitude) if longitude is not None else None,
        missing_fields=missing_fields,
    )


class HotelAgent:
    """LangGraph-based hotel search agent. It researches only; never books or pays."""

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

    def run(self, request: HotelRequest | dict[str, Any]) -> HotelSearchResponse:
        try:
            validated = (
                request
                if isinstance(request, HotelRequest)
                else HotelRequest.model_validate(request)
            )
            if validated.start_date < date.today():
                return HotelSearchResponse(
                    status="error", warnings=["start_date is in the past"]
                )
            result = self.graph.invoke(
                {"request": validated, "attempts": 0, "retry": False}
            )
            return result["response"]
        except Exception as exc:  # noqa: BLE001
            # Convert unexpected validation or graph failures into a safe response.
            return HotelSearchResponse(
                status="error",
                warnings=[f"Agent failed: {type(exc).__name__}"],
                attempts=0,
            )

    def _search(self, state: AgentState) -> AgentState:
        attempts = state.get("attempts", 0) + 1
        try:
            provider = self.provider or SerpApiHotelProvider()
            data = provider.search(state["request"])
            return {
                "data": data if isinstance(data, dict) else {},
                "attempts": attempts,
                "retry": False,
                "error": "",
            }
        except SerpApiError as exc:
            should_retry = exc.retryable and attempts < 2
            return {
                "data": {},
                "attempts": attempts,
                "retry": should_retry,
                "error": str(exc),
            }
        except Exception as exc:  # noqa: BLE001
            # Keep unexpected adapter failures safe and bounded as well.
            return {
                "data": {},
                "attempts": attempts,
                "retry": attempts < 2,
                "error": f"Hotel search failed ({type(exc).__name__})",
            }

    def _rank(self, state: AgentState) -> AgentState:
        request = state["request"]
        attempts = state.get("attempts", 0)
        if state.get("error"):
            return {
                "response": HotelSearchResponse(
                    status="error", warnings=[state["error"]], attempts=attempts
                )
            }

        properties = state.get("data", {}).get("properties") or []
        hotels_by_name: dict[str, Hotel] = {}
        if isinstance(properties, list):
            for item in properties:
                if not isinstance(item, dict):
                    continue
                try:
                    hotel = parse_hotel(item, request)
                except (TypeError, ValueError, AttributeError):
                    continue
                if hotel is None:
                    continue
                if request.max_nightly_price is not None and (
                    hotel.nightly_price is None
                    or hotel.nightly_price > request.max_nightly_price
                ):
                    continue
                hotels_by_name.setdefault(hotel.name.casefold(), hotel)

        ranked = sorted(
            hotels_by_name.values(),
            key=lambda hotel: (
                hotel.nightly_price is None,
                -(hotel.rating or 0),
                -(hotel.reviews or 0),
                hotel.nightly_price or float("inf"),
            ),
        )[: request.limit]

        if not ranked:
            return {
                "response": HotelSearchResponse(
                    status="no_results",
                    warnings=["No matching hotels were returned by Google Hotels."],
                    attempts=attempts,
                )
            }

        complete = all(not hotel.missing_fields for hotel in ranked)
        warnings = [
            "Prices and availability can change. Verify the final details on the source link. No booking or payment was performed."
        ]
        return {
            "response": HotelSearchResponse(
                status="success" if complete else "partial",
                hotels=ranked,
                warnings=warnings,
                attempts=attempts,
            )
        }
