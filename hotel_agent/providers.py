from __future__ import annotations
import os
from tavily import TavilyClient

class TavilySearchProvider:
    def __init__(self, api_key: str | None = None, timeout: float = 20.0):
        self.api_key = api_key or os.getenv("TAVILY_API_KEY")
        if not self.api_key:
            raise RuntimeError("TAVILY_API_KEY is not configured")
        self.client = TavilyClient(api_key=self.api_key, timeout=timeout)

    def search(self, query: str) -> list[dict]:
        result = self.client.search(query=query, search_depth="advanced", max_results=8, include_raw_content=True)
        rows = result.get("results", []) if isinstance(result, dict) else []
        return [row for row in rows if isinstance(row, dict) and isinstance(row.get("url"), str)]
