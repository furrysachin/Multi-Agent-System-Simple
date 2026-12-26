from __future__ import annotations

from typing import Any


class KeenableHotelProvider:
    """Search public hotel pages with Keenable Search + Fetch.

    Keenable can run without a key using its public endpoints. If
    KEENABLE_API_KEY is configured, the SDK uses the authenticated endpoints.
    """

    def __init__(
        self,
        search_tool: Any | None = None,
        fetch_tool: Any | None = None,
        max_pages: int = 6,
    ) -> None:
        if not 1 <= max_pages <= 10:
            raise ValueError("max_pages must be between 1 and 10")

        if search_tool is None or fetch_tool is None:
            try:
                from langchain_keenable import KeenableFetch, KeenableSearch
            except ImportError as exc:
                raise RuntimeError(
                    "Keenable support is not installed. Run: "
                    "python -m pip install langchain-keenable"
                ) from exc

            search_tool = search_tool or KeenableSearch()
            fetch_tool = fetch_tool or KeenableFetch()

        self.search_tool = search_tool
        self.fetch_tool = fetch_tool
        self.max_pages = max_pages

    def search(self, query: str, request: dict | None = None) -> list[dict[str, str]]:
        """Search once, then fetch a bounded number of matching result pages."""
        results = self.search_tool.invoke({"query": query})
        if not isinstance(results, list):
            raise TypeError("KeenableSearch must return a list of result dictionaries")

        pages: list[dict[str, str]] = []
        seen_urls: set[str] = set()

        for result in results:
            if not isinstance(result, dict):
                continue

            url = result.get("url")
            if not isinstance(url, str) or not url.startswith("https://") or url in seen_urls:
                continue
            seen_urls.add(url)

            try:
                fetched = self.fetch_tool.invoke({"url": url})
            except Exception:
                # One unavailable page should not discard other search results.
                continue

            if not isinstance(fetched, dict):
                continue

            content = fetched.get("content")
            if not isinstance(content, str) or not content.strip():
                content = result.get("snippet", "")

            if not isinstance(content, str) or not content.strip():
                continue

            pages.append(
                {
                    "url": url,
                    "title": str(fetched.get("title") or result.get("title") or ""),
                    "content": content[:16000],
                }
            )

            if len(pages) >= self.max_pages:
                break

        return pages
