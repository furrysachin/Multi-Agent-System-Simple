"""LangGraph RailRadar train search: schedules and indicative fares only."""
from __future__ import annotations

import os
from datetime import date
from typing import Any, Self, TypedDict

import httpx
from langgraph.graph import END, StateGraph
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

from .provider import RailRadarError, RailRadarProvider
from .station_resolver import resolve_station

CLASSES = ("1A", "2A", "3A", "3E", "CC", "EC", "SL", "2S")


class TrainRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    origin: str = Field(min_length=1, max_length=100)
    destination: str = Field(min_length=1, max_length=100)
    day: date
    travel_class: str = "3A"
    fares: int = Field(default=3, ge=0, le=8)
    limit: int = Field(default=8, ge=1, le=50)

    @field_validator("travel_class")
    @classmethod
    def validate_class(cls, value: str) -> str:
        value = value.strip().upper()
        if value not in CLASSES:
            raise ValueError(f"Class inme se do: {', '.join(CLASSES)}")
        return value


class AgentState(TypedDict, total=False):
    request: TrainRequest
    trains: list[dict[str, Any]]
    attempts: int
    retry: bool
    error: str
    response: dict[str, Any]
    origin_code: str
    destination_code: str
    origin_station: dict[str, Any]
    destination_station: dict[str, Any]


def _train_rows(data: dict[str, Any]) -> list[dict[str, Any]]:
    rows = data.get("trains")
    if not isinstance(rows, list):
        return []
    trains = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        train = row.get("train")
        source = row.get("from")
        destination = row.get("to")
        if not all(isinstance(part, dict) for part in (train, source, destination)):
            continue
        number, name = train.get("number"), train.get("name")
        source_code, departure = source.get("code"), source.get("departure")
        destination_code, arrival = destination.get("code"), destination.get("arrival")
        minutes = row.get("duration")
        if not all(isinstance(value, str) and value.strip() for value in (
            str(number or ""), str(name or ""), str(source_code or ""),
            str(departure or ""), str(destination_code or ""), str(arrival or ""),
        )):
            continue
        if isinstance(minutes, bool) or not isinstance(minutes, int) or minutes <= 0:
            minutes = None
        trains.append({
            "number": str(number).strip(),
            "name": str(name).strip(),
            "from": str(source_code).strip(),
            "departure": str(departure).strip(),
            "to": str(destination_code).strip(),
            "arrival": str(arrival).strip(),
            "duration": f"{minutes // 60}h {minutes % 60}m" if minutes else None,
            "minutes": minutes,
            "fare": None,
        })
    return trains


class TrainAgent:
    """LangGraph-based train research agent. It never reserves tickets."""

    def __init__(
        self,
        api_key: str | None = None,
        client: httpx.Client | None = None,
        provider: Any | None = None,
    ):
        self.provider = provider or RailRadarProvider(api_key, client)
        self._owns_provider = provider is None
        graph = StateGraph(AgentState)
        graph.add_node("search", self._search)
        graph.add_node("fares", self._fares)
        graph.add_conditional_edges(
            "search",
            lambda state: "search" if state.get("retry") else "fares",
            {"search": "search", "fares": "fares"},
        )
        graph.add_edge("fares", END)
        graph.set_entry_point("search")
        self.graph = graph.compile()

    def close(self) -> None:
        if self._owns_provider:
            self.provider.close()

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *_: object) -> None:
        self.close()

    def run(
        self,
        origin: str | TrainRequest,
        destination: str | None = None,
        day: date | None = None,
        travel_class: str = "3A",
        fares: int = 3,
        limit: int = 8,
    ) -> dict[str, Any]:
        def fail(message: str) -> dict[str, Any]:
            return {"status": "error", "trains": [], "warnings": [message], "attempts": 0}

        try:
            request = (
                origin
                if isinstance(origin, TrainRequest)
                else TrainRequest(
                    origin=origin,
                    destination=destination,
                    day=day,
                    travel_class=travel_class,
                    fares=fares,
                    limit=limit,
                )
            )
            if request.day < date.today():
                return fail("Date beet chuki hai")

            # Reject identical station queries before making any provider request.
            origin_normalized = " ".join(request.origin.split()).casefold()
            destination_normalized = " ".join(request.destination.split()).casefold()
            if origin_normalized == destination_normalized:
                return fail("Origin and destination are the same station")

            if not getattr(self.provider, "api_key", os.getenv("RAILRADAR_API_KEY")):
                return fail("RAILRADAR_API_KEY set nahi hai")

            source_station = resolve_station(self.provider, request.origin)
            target_station = resolve_station(self.provider, request.destination)
            source = source_station["code"]
            target = target_station["code"]
            if source == target:
                return fail("Origin and destination resolve to the same station")
        except RailRadarError as exc:
            return fail(str(exc))
        except (ValidationError, ValueError, TypeError) as exc:
            message = (
                f"Invalid request: {exc.error_count()} validation error(s)"
                if isinstance(exc, ValidationError)
                else str(exc)
            )
            return fail(message)

        result = self.graph.invoke({
            "request": request,
            "origin_code": source,
            "destination_code": target,
            "origin_station": source_station,
            "destination_station": target_station,
            "attempts": 0,
            "retry": False,
        })
        return result["response"]

    def _search(self, state: AgentState) -> AgentState:
        attempts = state.get("attempts", 0) + 1
        request = state["request"]
        try:
            data = self.provider.search_trains(
                state["origin_code"],
                state["destination_code"],
                request.day.isoformat(),
            )
            trains = _train_rows(data)
            trains.sort(key=lambda item: (
                item["minutes"] is None,
                item["minutes"] if item["minutes"] is not None else float("inf"),
            ))
            return {"trains": trains[:request.limit], "attempts": attempts, "retry": False}
        except RailRadarError as exc:
            retry = exc.retryable and attempts < 2
            return {"trains": [], "attempts": attempts, "retry": retry, "error": str(exc)}

    def _fares(self, state: AgentState) -> AgentState:
        request = state["request"]
        trains = state.get("trains", [])
        warnings = []
        if state.get("error"):
            return {"response": {
                "status": "error", "trains": [],
                "warnings": [state["error"]],
                "origin": state.get("origin_station"),
                "destination": state.get("destination_station"),
                "attempts": state.get("attempts", 0),
            }}
        for train in trains[:request.fares]:
            try:
                data = self.provider.get_fare(
                    train["number"],
                    state["origin_code"],
                    state["destination_code"],
                    request.day.isoformat(),
                    request.travel_class,
                )
                breakdown = data.get("breakdown")
                total = breakdown.get("totalFare") if isinstance(breakdown, dict) else None
                if isinstance(total, bool) or not isinstance(total, (int, float, str)):
                    raise TypeError("invalid fare")
                amount = float(total)
                if amount < 0:
                    raise ValueError("invalid fare")
                train["fare"] = amount
            except (RailRadarError, KeyError, TypeError, ValueError):
                warnings.append(f"{train['number']}: {request.travel_class} fare nahi mila")
        if trains:
            warnings.append("Fare aur timing IRCTC par confirm karein. No ticket was booked.")
        return {"response": {
            "status": "success" if trains else "no_results",
            "trains": trains,
            "warnings": warnings if trains else ["No trains found for this route and date."],
            "origin": state.get("origin_station"),
            "destination": state.get("destination_station"),
            "attempts": state.get("attempts", 0),
        }}
