from __future__ import annotations

import os
from typing import Any

import httpx

from .models import FoodRequest

URL = "https://serpapi.com/search.json"


class SerpApiError(Exception):
    """Safe message: never contains the request URL or API key."""

    def __init__(self, message: str, retryable: bool = False):
        super().__init__(message)
        self.retryable = retryable


class SerpApiFoodProvider:
    def __init__(self, api_key: str | None = None, client: Any | None = None):
        self.api_key = api_key or os.getenv("SERPAPI_API_KEY")
        self.client = client or httpx.Client(timeout=30)

    def search(self, req: FoodRequest) -> dict:
        if not self.api_key:
            raise SerpApiError("SERPAPI_API_KEY is not set")
        query = f"{req.query} in {req.location}" if req.location else req.query
        params = {
            "engine": "google_maps",
            "type": "search",
            "q": query,
            "hl": "en",
            "api_key": self.api_key,
        }
        if req.latitude is not None:
            params["ll"] = f"@{req.latitude},{req.longitude},14z"
        if req.open_now:
            params["open_state"] = "now"
        try:
            response = self.client.get(URL, params=params)
        except httpx.HTTPError as exc:
            raise SerpApiError(
                f"Network error: {type(exc).__name__}", True
            ) from None
        code = response.status_code
        if code == 401:
            raise SerpApiError("Invalid SerpApi key (401)")
        if code == 429:
            raise SerpApiError("SerpApi search limit reached (429)")
        if code >= 500:
            raise SerpApiError(f"SerpApi server error ({code})", True)
        try:
            data = response.json()
        except ValueError:
            raise SerpApiError("SerpApi returned invalid JSON", True) from None
        if not isinstance(data, dict):
            raise SerpApiError("Unexpected SerpApi response")
        error = str(data.get("error", ""))
        if "returned any results" in error:
            return {}
        if code >= 400 or error:
            raise SerpApiError(f"SerpApi rejected the request ({code})")
        return data
