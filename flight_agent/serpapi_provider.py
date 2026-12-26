from __future__ import annotations

import os
from typing import Any

import httpx

from .models import FlightRequest

URL = "https://serpapi.com/search.json"


class SerpApiError(Exception):
    """Safe message: never contains the request URL or API key."""

    def __init__(self, message: str, retryable: bool = False):
        super().__init__(message)
        self.retryable = retryable


class SerpApiFlightProvider:
    def __init__(self, api_key: str | None = None, client: Any | None = None):
        self.api_key = api_key or os.getenv("SERPAPI_API_KEY")
        self.client = client or httpx.Client(
            timeout=float(os.getenv("SERPAPI_TIMEOUT_SECONDS", "45"))
        )

    def search(self, req: FlightRequest) -> dict[str, Any]:
        if not self.api_key:
            raise SerpApiError("SERPAPI_API_KEY is not configured")

        params: dict[str, Any] = {
            "engine": "google_flights",
            "departure_id": req.departure_id,
            "arrival_id": req.arrival_id,
            "outbound_date": req.outbound_date.isoformat(),
            "type": "1" if req.return_date else "2",
            "adults": req.adults,
            "currency": req.currency,
            "gl": os.getenv("SERPAPI_GL", "in"),
            "hl": os.getenv("SERPAPI_HL", "en"),
            "api_key": self.api_key,
        }
        if req.return_date:
            params["return_date"] = req.return_date.isoformat()
        if req.max_price is not None:
            params["max_price"] = req.max_price
        if req.max_stops is not None:
            # Google Flights: 1 = nonstop, 2 = one stop or fewer, 3 = two stops or fewer.
            params["stops"] = req.max_stops + 1

        try:
            response = self.client.get(URL, params=params)
        except httpx.TimeoutException:
            raise SerpApiError("SerpApi request timed out", retryable=True) from None
        except httpx.HTTPError as exc:
            raise SerpApiError(
                f"SerpApi network error ({type(exc).__name__})", retryable=True
            ) from None

        status = response.status_code
        if status in (401, 403):
            raise SerpApiError(f"Invalid SerpApi key or access denied ({status})")
        if status == 429:
            raise SerpApiError("SerpApi search limit reached (429)")
        if status in (408, 425) or status >= 500:
            raise SerpApiError(f"SerpApi temporary server error ({status})", True)
        if status >= 400:
            raise SerpApiError(f"SerpApi rejected the request ({status})")

        try:
            data = response.json()
        except ValueError:
            raise SerpApiError("SerpApi returned invalid JSON", True) from None
        if not isinstance(data, dict):
            raise SerpApiError("Unexpected SerpApi response")
        error = str(data.get("error", ""))
        if "returned any results" in error.casefold():
            return {}
        if error:
            raise SerpApiError("SerpApi reported a search error")
        return data
