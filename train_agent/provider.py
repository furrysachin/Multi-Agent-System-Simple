"""RailRadar HTTP client. Search only; never books or pays."""
from __future__ import annotations

import os
from typing import Any
from urllib.parse import quote

import httpx

BASE_URL = "https://api.railradar.in/v1"


class RailRadarError(RuntimeError):
    def __init__(self, message: str, *, retryable: bool = False):
        super().__init__(message)
        self.retryable = retryable


class RailRadarProvider:
    def __init__(
        self,
        api_key: str | None = None,
        client: httpx.Client | None = None,
    ):
        self.api_key = api_key or os.getenv("RAILRADAR_API_KEY")
        self.client = client or httpx.Client(timeout=30)
        self._owns_client = client is None

    def close(self) -> None:
        if self._owns_client:
            self.client.close()

    def _get(self, path: str, params: dict[str, str]) -> Any:
        if not self.api_key:
            raise RailRadarError("RAILRADAR_API_KEY set nahi hai")
        try:
            response = self.client.get(
                f"{BASE_URL}{path}",
                params=params,
                headers={"Authorization": f"Bearer {self.api_key}"},
            )
            body = response.json()
        except (httpx.HTTPError, ValueError) as exc:
            raise RailRadarError(
                f"RailRadar network/JSON error: {type(exc).__name__}",
                retryable=True,
            ) from None

        if response.status_code == 401:
            raise RailRadarError("RailRadar key galat hai (401)")
        if response.status_code == 429:
            raise RailRadarError("RailRadar rate limit reached (429)")
        if response.status_code >= 500:
            raise RailRadarError(
                f"RailRadar server error ({response.status_code})",
                retryable=True,
            )
        if response.status_code >= 400:
            raise RailRadarError(f"RailRadar request failed ({response.status_code})")
        if not isinstance(body, dict) or body.get("success") is not True:
            raise RailRadarError("RailRadar returned an unsuccessful response")
        data = body.get("data")
        if not isinstance(data, (dict, list)):
            raise RailRadarError("RailRadar response data is malformed")
        return data

    def search_stations(self, query: str, limit: int = 10) -> list[dict[str, Any]]:
        data = self._get(
            "/lookup/search/stations",
            {"q": query, "limit": str(limit), "lang": "en"},
        )
        if not isinstance(data, list) or any(not isinstance(item, dict) for item in data):
            raise RailRadarError("RailRadar station search response is malformed")
        return data

    def search_trains(self, origin: str, destination: str, journey_date: str) -> dict[str, Any]:
        data = self._get(
            f"/trains/between/{quote(origin, safe='')}/{quote(destination, safe='')}",
            {"date": journey_date, "byCity": "false"},
        )
        if not isinstance(data, dict):
            raise RailRadarError("RailRadar train search response is malformed")
        return data

    def get_station_trains(self, station_code: str) -> dict[str, Any]:
        """Return trains scheduled to halt at a station."""
        data = self._get(
            f"/stations/{quote(station_code, safe='')}/trains",
            {"includeIntermediate": "false"},
        )
        if not isinstance(data, dict):
            raise RailRadarError("RailRadar station timetable response is malformed")
        return data

    def get_fare(
        self,
        train_number: str,
        source: str,
        destination: str,
        journey_date: str,
        travel_class: str,
    ) -> dict[str, Any]:
        data = self._get(
            f"/trains/{quote(train_number, safe='')}/fare",
            {
                "source": source,
                "destination": destination,
                "journeyDate": journey_date,
                "classCode": travel_class,
            },
        )
        if not isinstance(data, dict):
            raise RailRadarError("RailRadar fare response is malformed")
        return data
