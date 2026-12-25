from __future__ import annotations
import os
import httpx

class TavilySearchProvider:
    """Small Tavily REST adapter with an explicit network timeout."""
    endpoint = "https://api.tavily.com/search"

    def __init__(self, api_key: str | None = None, timeout: float = 20.0):
        self.api_key = api_key or os.getenv("TAVILY_API_KEY")
        if not self.api_key:
            raise RuntimeError("TAVILY_API_KEY is not configured")
        self.timeout = timeout

    def search(self, query: str) -> list[dict]:
        response = httpx.post(self.endpoint, json={"api_key": self.api_key, "query": query, "search_depth": "advanced", "max_results": 8, "include_raw_content": True}, timeout=self.timeout)
        response.raise_for_status()
        payload = response.json()
        rows = payload.get("results", []) if isinstance(payload, dict) else []
        return [row for row in rows if isinstance(row, dict) and isinstance(row.get("url"), str)]
