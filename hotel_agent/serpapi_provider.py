from __future__ import annotations

import os
from typing import Any

import httpx

from .models import HotelRequest

SERPAPI_URL = "https://serpapi.com/search.json"


class SerpApiError(Exception):
    """A safe provider error that never exposes credentials or request URLs."""

    def __init__(self, message: str, retryable: bool = False):
        super().__init__(message)
        self.retryable = retryable


class SerpApiHotelProvider:
    def __init__(self, api_key: str | None = None, client: Any | None = None):
        self.api_key = api_key or os.getenv("SERPAPI_API_KEY")
        self.client = client or httpx.Client(
            timeout=float(os.getenv("SERPAPI_TIMEOUT_SECONDS", "30"))
        )

    def search(self, request: HotelRequest) -> dict[str, Any]:
        if not self.api_key:
            raise SerpApiError("SERPAPI_API_KEY is not configured")

        # Google Hotels expects a destination query and ISO check-in/out dates.
        params: dict[str, Any] = {
            "engine": "google_hotels",
            "q": f"hotels in {request.destination}, {request.country}",
            "check_in_date": request.start_date.isoformat(),
            "check_out_date": request.end_date.isoformat(),
            "adults": request.travelers,
            "currency": request.currency,
            "gl": os.getenv("SERPAPI_GL", "in"),
            "hl": os.getenv("SERPAPI_HL", "en"),
            "api_key": self.api_key,
        }
        if request.max_nightly_price is not None:
            params["max_price"] = request.max_nightly_price

        try:
            response = self.client.get(SERPAPI_URL, params=params)
        except httpx.TimeoutException:
            raise SerpApiError("SerpApi request timed out", retryable=True) from None
        except httpx.HTTPError as exc:
            raise SerpApiError(
                f"SerpApi network error ({type(exc).__name__})", retryable=True
            ) from None

        status = response.status_code
        if status == 401 or status == 403:
            raise SerpApiError(f"SerpApi authentication failed ({status})")
        if status == 429:
            raise SerpApiError("SerpApi request limit reached (429)")
        if status in (408, 425) or status >= 500:
            raise SerpApiError(f"SerpApi temporary server error ({status})", True)
        if status >= 400:
            raise SerpApiError(f"SerpApi rejected the request ({status})")

        try:
            payload = response.json()
        except ValueError:
            raise SerpApiError("SerpApi returned invalid JSON", True) from None

        if not isinstance(payload, dict):
            raise SerpApiError("SerpApi returned an unexpected response")
        error = payload.get("error")
        if error:
            if "returned any results" in str(error).casefold():
                return {"properties": []}
            raise SerpApiError("SerpApi reported a search error")
        return payload
