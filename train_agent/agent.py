
"""LangGraph RailRadar train search: schedules and indicative fares only."""
from __future__ import annotations

import math
import os
from datetime import date, timedelta
from typing import Any, Self, TypedDict

import httpx
from langgraph.graph import END, StateGraph
from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    ValidationError,
    field_validator,
)

from .provider import RailRadarError, RailRadarProvider
from .public_fares import _train_name_key
from .station_resolver import resolve_station

CLASSES = ("1A", "2A", "3A", "3E", "CC", "EC", "SL", "2S")


class TrainRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    origin: str = Field(min_length=1, max_length=100)
    destination: str = Field(min_length=1, max_length=100)
    day: date
    travel_class: str = "3A"
    passengers: int = Field(default=1, ge=1, le=6, strict=True)
    fares: int = Field(default=3, ge=0, le=8)
    limit: int = Field(default=8, ge=1, le=50)

    @field_validator("travel_class")
    @classmethod
    def validate_class(cls, value: str) -> str:
        value = value.strip().upper()

        if value not in CLASSES:
            raise ValueError(
                f"Class inme se do: {', '.join(CLASSES)}"
            )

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
    search_mode: str
    search_warnings: list[str]


def _normalize_train_number(number: str, journey_day: date) -> str:
    """Normalize officially announced train renumbering by journey date."""

    transitions = {
        "12780": "17380",
        "12779": "17379",
    }

    reverse_transitions = {
        new: old for old, new in transitions.items()
    }

    effective_date = date(2027, 1, 1)
    number = str(number).strip()

    if journey_day >= effective_date:
        return transitions.get(number, number)

    return reverse_transitions.get(number, number)


def _train_rows(data: dict[str, Any]) -> list[dict[str, Any]]:
    """Convert RailRadar search response into normalized train rows."""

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

        if not all(
            isinstance(part, dict)
            for part in (train, source, destination)
        ):
            continue

        number = train.get("number")
        name = train.get("name")
        source_code = source.get("code")
        departure = source.get("departure")
        destination_code = destination.get("code")
        arrival = destination.get("arrival")

        required_values = (
            number,
            name,
            source_code,
            departure,
            destination_code,
            arrival,
        )

        if not all(
            isinstance(value, str) and value.strip()
            for value in required_values
        ):
            continue

        minutes = row.get("duration")

        if (
            isinstance(minutes, bool)
            or not isinstance(minutes, int)
            or minutes <= 0
        ):
            minutes = None

        trains.append({
            "number": number.strip(),
            "name": name.strip(),
            "from": source_code.strip(),
            "departure": departure.strip(),
            "to": destination_code.strip(),
            "arrival": arrival.strip(),
            "duration": (
                f"{minutes // 60}h {minutes % 60}m"
                if minutes is not None
                else None
            ),
            "minutes": minutes,
            "fare": None,
        })

    return trains


def _deduplicate_train_rows(
    trains: list[dict[str, Any]],
) -> tuple[list[dict[str, Any]], list[str]]:
    """Remove exact duplicates and flag possible duplicate services."""

    unique_trains: list[dict[str, Any]] = []
    seen_records: set[tuple[str, str, str, str, str]] = set()

    possible_duplicates: dict[
        tuple[str, str, str, str, str], list[str]
    ] = {}

    for train in trains:
        number = train["number"]

        identity = (
            number,
            train["from"],
            train["to"],
            train["departure"],
            train["arrival"],
        )

        if identity in seen_records:
            continue

        seen_records.add(identity)
        unique_trains.append(train)

        name_key = _train_name_key(train.get("name"))

        if name_key:
            signature = (
                name_key,
                train["from"],
                train["to"],
                train["departure"],
                train["arrival"],
            )

            possible_duplicates.setdefault(
                signature, []
            ).append(number)

    warnings = []

    for numbers in possible_duplicates.values():
        distinct_numbers = sorted(set(numbers))

        if len(distinct_numbers) > 1:
            warnings.append(
                "Possible duplicate service: train numbers "
                f"{', '.join(distinct_numbers)} share the same name, "
                "route and timings. All records retained; "
                "verify train numbers with the railway source."
            )

    return unique_trains, warnings


def _station_board_train_rows(
    origin_board: dict[str, Any],
    destination_board: dict[str, Any],
    origin_code: str,
    destination_code: str,
    journey_day: date,
) -> list[dict[str, Any]]:
    """Match trains appearing on both station boards."""

    def index_board(
        board: dict[str, Any],
    ) -> dict[str, tuple[dict[str, Any], dict[str, Any]]]:

        entries = board.get("trains")

        if not isinstance(entries, list):
            return {}

        indexed = {}

        for entry in entries:
            if not isinstance(entry, dict):
                continue

            train = entry.get("train")
            stop = entry.get("stop")

            if not isinstance(train, dict) or not isinstance(stop, dict):
                continue

            number = train.get("number")
            sequence = stop.get("sequence")

            if (
                not isinstance(number, (str, int))
                or isinstance(number, bool)
            ):
                continue

            if not isinstance(sequence, int) or isinstance(sequence, bool):
                continue

            indexed[str(number).strip()] = (train, stop)

        return indexed

    origin_trains = index_board(origin_board)
    destination_trains = index_board(destination_board)

    weekday_names = (
        "mon", "tue", "wed", "thu", "fri", "sat", "sun"
    )

    rows = []

    for number in origin_trains.keys() & destination_trains.keys():
        train, source_stop = origin_trains[number]
        destination_train, target_stop = destination_trains[number]

        if source_stop["sequence"] >= target_stop["sequence"]:
            continue

        departure = source_stop.get("departure")
        arrival = target_stop.get("arrival")
        departure_day = source_stop.get("departureDay")
        arrival_day = target_stop.get("arrivalDay")

        if (
            not isinstance(departure, str)
            or not isinstance(arrival, str)
        ):
            continue

        if (
            not isinstance(departure_day, int)
            or isinstance(departure_day, bool)
            or not isinstance(arrival_day, int)
            or isinstance(arrival_day, bool)
        ):
            continue

        try:
            dep_hour, dep_minute = (
                int(part) for part in departure.split(":")
            )
            arr_hour, arr_minute = (
                int(part) for part in arrival.split(":")
            )

            if not (
                0 <= dep_hour < 24
                and 0 <= dep_minute < 60
                and 0 <= arr_hour < 24
                and 0 <= arr_minute < 60
            ):
                continue

        except (TypeError, ValueError):
            continue

        run_days = train.get("runDays")

        if isinstance(run_days, list) and run_days:
            source_day = journey_day - timedelta(
                days=max(departure_day - 1, 0)
            )

            operating_days = {
                str(day).strip().casefold()[:3]
                for day in run_days
                if isinstance(day, str) and day.strip()
            }

            if weekday_names[source_day.weekday()] not in operating_days:
                continue

        minutes = (
            (arrival_day - departure_day) * 1440
            + arr_hour * 60
            + arr_minute
            - dep_hour * 60
            - dep_minute
        )

        if minutes <= 0:
            continue

        name = train.get("name") or destination_train.get("name")

        if not isinstance(name, str) or not name.strip():
            continue

        rows.append({
            "number": number,
            "name": name.strip(),
            "from": origin_code,
            "departure": departure,
            "to": destination_code,
            "arrival": arrival,
            "duration": f"{minutes // 60}h {minutes % 60}m",
            "minutes": minutes,
            "fare": None,
        })

    rows.sort(key=lambda item: item["minutes"])

    return rows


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
            {
                "search": "search",
                "fares": "fares",
            },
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
        passengers: int = 1,
    ) -> dict[str, Any]:

        def fail(message: str) -> dict[str, Any]:
            return {
                "status": "error",
                "trains": [],
                "warnings": [message],
                "attempts": 0,
            }

        try:
            request = (
                origin
                if isinstance(origin, TrainRequest)
                else TrainRequest(
                    origin=origin,
                    destination=destination,
                    day=day,
                    travel_class=travel_class,
                    passengers=passengers,
                    fares=fares,
                    limit=limit,
                )
            )

            if request.day < date.today():
                return fail("Journey date beet chuki hai.")

            origin_normalized = " ".join(
                request.origin.split()
            ).casefold()

            destination_normalized = " ".join(
                request.destination.split()
            ).casefold()

            if origin_normalized == destination_normalized:
                return fail(
                    "Origin and destination are the same station."
                )

            api_key = (
                getattr(self.provider, "api_key", None)
                or os.getenv("RAILRADAR_API_KEY")
                or ""
            )
            api_key = api_key.strip() if isinstance(api_key, str) else ""

            # A copied .env.example must not be mistaken for a real credential.
            placeholders = {
                "your_railradar_api_key_here",
                "replace_me",
                "your_api_key",
            }
            if not api_key or api_key.casefold() in placeholders:
                return fail("Valid RAILRADAR_API_KEY set nahi hai")

            source_station = resolve_station(
                self.provider,
                request.origin,
            )

            target_station = resolve_station(
                self.provider,
                request.destination,
            )

            source = source_station["code"]
            target = target_station["code"]

            if source == target:
                return fail(
                    "Origin and destination resolve to the same station."
                )

        except RailRadarError as exc:
            return fail(str(exc))

        except (ValidationError, ValueError, TypeError, KeyError) as exc:
            if isinstance(exc, ValidationError):
                message = (
                    f"Invalid request: "
                    f"{exc.error_count()} validation error(s)"
                )
            else:
                message = str(exc)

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
            search_mode = "direct"

            if (
                not trains
                and hasattr(self.provider, "get_station_trains")
            ):
                origin_board = self.provider.get_station_trains(
                    state["origin_code"]
                )

                destination_board = self.provider.get_station_trains(
                    state["destination_code"]
                )

                trains = _station_board_train_rows(
                    origin_board,
                    destination_board,
                    state["origin_code"],
                    state["destination_code"],
                    request.day,
                )

                search_mode = "station_boards"

            # Normalize official number changes before deduplication.
            for train in trains:
                train["number"] = _normalize_train_number(
                    train["number"],
                    request.day,
                )

            trains, search_warnings = _deduplicate_train_rows(trains)

            trains.sort(
                key=lambda item: (
                    item["minutes"] is None,
                    (
                        item["minutes"]
                        if item["minutes"] is not None
                        else float("inf")
                    ),
                )
            )

            return {
                "trains": trains[:request.limit],
                "attempts": attempts,
                "retry": False,
                "search_mode": search_mode,
                "search_warnings": search_warnings,
            }

        except RailRadarError as exc:
            retry = exc.retryable and attempts < 2

            return {
                "trains": [],
                "attempts": attempts,
                "retry": retry,
                "error": str(exc),
                "search_warnings": [],
            }

    def _fares(self, state: AgentState) -> AgentState:
        request = state["request"]
        trains = state.get("trains", [])

        warnings = list(state.get("search_warnings", []))

        if state.get("search_mode") == "station_boards" and trains:
            warnings.append(
                "Intermediate-station route matched from station "
                "timetables; confirm final schedule before travel."
            )

        if state.get("error"):
            return {
                "response": {
                    "status": "error",
                    "trains": [],
                    "warnings": warnings + [state["error"]],
                    "origin": state.get("origin_station"),
                    "destination": state.get("destination_station"),
                    "attempts": state.get("attempts", 0),
                }
            }

        public_fares = None
        name_counts: dict[str, int] = {}

        for item in trains:
            key = _train_name_key(item.get("name"))

            if key:
                name_counts[key] = name_counts.get(key, 0) + 1

        # Include requested date and class in every result.
        for train in trains:
            train["journey_date"] = request.day.isoformat()
            train["travel_class"] = request.travel_class
            train["fare_passengers"] = None

        for train in trains[:request.fares]:
            try:
                data = self.provider.get_fare(
                    train["number"],
                    state["origin_code"],
                    state["destination_code"],
                    request.day.isoformat(),
                    request.travel_class,
                )

                if not isinstance(data, dict):
                    raise TypeError("Invalid RailRadar fare response")

                breakdown = data.get("breakdown")

                total = (
                    breakdown.get("totalFare")
                    if isinstance(breakdown, dict)
                    else None
                )

                if isinstance(total, bool):
                    raise TypeError("Invalid fare amount")

                amount = float(total)

                if not math.isfinite(amount) or amount <= 0:
                    raise ValueError("Invalid fare amount")

                train["fare"] = amount
                train["fare_passengers"] = 1
                train["fare_source"] = "RailRadar"
                train["fare_type"] = "api"
                train["fare_data_status"] = "live"
                train["fare_read_at"] = data.get("readAt")
                train["fare_note"] = None

            except RailRadarError as exc:
                fallback = None
                fallback_error = None

                if hasattr(self.provider, "get_public_fares"):
                    try:
                        if public_fares is None:
                            public_fares = self.provider.get_public_fares(
                                request.origin,
                                request.destination,
                                request.day.isoformat(),
                                passengers=request.passengers,
                            )

                        if not isinstance(public_fares, dict):
                            raise TypeError(
                                "Invalid public fare response"
                            )

                        # Try the current official number first.
                        number_candidates = [train["number"]]

                        # Public fare providers may temporarily retain the old number.
                        legacy_numbers = {
                            "17380": "12780",
                            "17379": "12779",
                        }

                        legacy_number = legacy_numbers.get(train["number"])

                        if legacy_number:
                            number_candidates.append(legacy_number)

                        for candidate_number in number_candidates:
                            number_key = (
                                f"{candidate_number}:{request.travel_class}"
                            )
                            fallback = public_fares.get(number_key)

                            if fallback is not None:
                                break

                        # Name fallback only for a unique schedule result.
                        if fallback is None:
                            name_key = _train_name_key(
                                train.get("name")
                            )

                            if (
                                name_key
                                and name_counts.get(name_key) == 1
                            ):
                                name_fare_key = (
                                    f"name:{name_key}:"
                                    f"{request.travel_class}"
                                )

                                fallback = public_fares.get(
                                    name_fare_key
                                )

                    except (
                        httpx.HTTPError,
                        ValueError,
                        TypeError,
                        AttributeError,
                    ) as fallback_exc:
                        fallback_error = type(fallback_exc).__name__
                        fallback = None

                # Validate public fare before accepting it.
                if isinstance(fallback, dict):
                    fallback_amount = fallback.get("amount")
                    fallback_date = fallback.get("journey_date")
                    fallback_passengers = fallback.get("passengers")

                    valid_fallback = (
                        (
                            fallback_date is None
                            or fallback_date == request.day.isoformat()
                        )
                        and (
                            fallback_passengers is None
                            or (
                                isinstance(fallback_passengers, int)
                                and not isinstance(fallback_passengers, bool)
                                and fallback_passengers == request.passengers
                            )
                        )
                        and (
                            fallback.get("travel_class") is None
                            or fallback.get("travel_class") == request.travel_class
                        )
                        and isinstance(fallback_amount, (int, float))
                        and not isinstance(fallback_amount, bool)
                        and math.isfinite(float(fallback_amount))
                        and fallback_amount > 0
                    )

                    if valid_fallback:
                        train["fare"] = float(fallback_amount)
                        train["fare_passengers"] = fallback_passengers
                        train["fare_source"] = (
                            fallback.get("source") or "Yaanmitra"
                        )
                        train["fare_type"] = fallback.get("fare_type")
                        train["fare_read_at"] = fallback.get("read_at")
                        train["fare_data_status"] = fallback.get(
                            "data_status"
                        )
                        train["fare_source_url"] = fallback.get(
                            "source_url"
                        )
                        train["fare_booking_links"] = fallback.get(
                            "booking_links",
                            [],
                        )
                        train["fare_attribution"] = fallback.get(
                            "attribution"
                        )
                        train["fare_note"] = fallback.get("price_note")
                    else:
                        fallback = None

                else:
                    fallback = None

                if fallback is None:
                    suffix = (
                        f"; public fare fallback: {fallback_error}"
                        if fallback_error
                        else ""
                    )

                    warnings.append(
                        f"{train['number']}: {request.travel_class} "
                        f"fare unavailable for {request.day.isoformat()}; "
                        f"RailRadar: {exc}{suffix}"
                    )

            except (
                KeyError,
                TypeError,
                ValueError,
                OverflowError,
            ):
                warnings.append(
                    f"{train['number']}: {request.travel_class} "
                    "fare response malformed."
                )

        if trains:
            warnings.append(
                "Fare aur timing IRCTC par confirm karein. "
                "No ticket was booked."
            )

        return {
            "response": {
                "status": "success" if trains else "no_results",
                "trains": trains,
                "warnings": (
                    warnings
                    if trains
                    else ["No trains found for this route and date."]
                ),
                "origin": state.get("origin_station"),
                "destination": state.get("destination_station"),
                "attempts": state.get("attempts", 0),
            }
        }
