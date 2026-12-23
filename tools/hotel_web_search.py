"""Optional web-search adapters for focused hotel discovery.

Only configured providers are called. Search evidence is not a booking quote;
never infer live availability from a search snippet.
"""
from __future__ import annotations

import os
import re
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from typing import Any

import requests

TIMEOUT = (4, 18)


def _search_tavily(query: str, limit: int) -> list[dict[str, Any]]:
    key = os.getenv("TAVILY_API_KEY")
    if not key:
        return []
    response = requests.post(
        "https://api.tavily.com/search",
        json={"api_key": key, "query": query, "search_depth": "basic",
              "max_results": limit, "include_images": True},
        timeout=TIMEOUT,
    )
    response.raise_for_status()
    data = response.json()
    rows = []
    for item in data.get("results", []):
        rows.append({"title": item.get("title"), "url": item.get("url"),
                     "content": item.get("content"), "image_url": item.get("image")})
    return rows


def _search_brave(query: str, limit: int) -> list[dict[str, Any]]:
    key = os.getenv("BRAVE_SEARCH_API_KEY")
    if not key:
        return []
    response = requests.get(
        "https://api.search.brave.com/res/v1/web/search",
        params={"q": query, "count": limit, "country": "IN", "search_lang": "en"},
        headers={"X-Subscription-Token": key, "Accept": "application/json"},
        timeout=TIMEOUT,
    )
    response.raise_for_status()
    return [{"title": x.get("title"), "url": x.get("url"),
             "content": x.get("description"), "image_url": None}
            for x in (response.json().get("web", {}).get("results") or [])]


def _search_firecrawl(query: str, limit: int) -> list[dict[str, Any]]:
    key = os.getenv("FIRECRAWL_API_KEY")
    if not key:
        return []
    response = requests.post(
        "https://api.firecrawl.dev/v2/search",
        headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
        json={"query": query, "limit": limit, "country": "IN"},
        timeout=TIMEOUT,
    )
    response.raise_for_status()
    data = response.json()
    rows = []
    for item in data.get("data", []):
        metadata = item.get("metadata") or {}
        rows.append({"title": metadata.get("title") or item.get("title"),
                     "url": metadata.get("sourceURL") or item.get("url"),
                     "content": item.get("description") or item.get("markdown") or "",
                     "image_url": metadata.get("ogImage")})
    return rows


def _search_serper(query: str, limit: int) -> list[dict[str, Any]]:
    key = os.getenv("SERPER_API_KEY")
    if not key:
        return []
    response = requests.post(
        "https://google.serper.dev/search",
        headers={"X-API-KEY": key, "Content-Type": "application/json"},
        json={"q": query, "gl": "in", "hl": "en", "num": limit},
        timeout=TIMEOUT,
    )
    response.raise_for_status()
    return [{"title": x.get("title"), "url": x.get("link"),
             "content": x.get("snippet"), "image_url": None}
            for x in response.json().get("organic", [])]


def _search_exa(query: str, limit: int) -> list[dict[str, Any]]:
    key = os.getenv("EXA_API_KEY")
    if not key:
        return []
    response = requests.post(
        "https://api.exa.ai/search",
        headers={"x-api-key": key, "Content-Type": "application/json"},
        json={"query": query, "type": "auto", "numResults": limit,
              "contents": {"text": {"maxCharacters": 1200}}},
        timeout=TIMEOUT,
    )
    response.raise_for_status()
    return [{"title": x.get("title"), "url": x.get("url"),
             "content": x.get("text") or x.get("highlights", [""])[0],
             "image_url": None}
            for x in response.json().get("results", [])]


_SEARCHERS = {
    "Tavily": _search_tavily,
    "Brave Search": _search_brave,
    "Firecrawl": _search_firecrawl,
    "Serper": _search_serper,
    "Exa": _search_exa,
}
_PRICE_RE = re.compile(r"(?:₹|INR\s?|Rs\.?\s?)([0-9][0-9,]*(?:\.[0-9]{1,2})?)", re.I)


def _extract_location(snippet: str) -> str | None:
    """Extract only an explicitly labelled address/area; never infer from destination."""
    patterns = (
        r"(?i)\\b(?:address|area|location)\\s*[:：]\\s*([^\\n.;]{5,120})",
        r"(?i)\\b(?:located|situated)\\s+(?:in|at)\\s+([^\\n.;]{5,100})",
    )
    for pattern in patterns:
        match = re.search(pattern, snippet)
        if match:
            value = match.group(1).strip(" ,:-")
            if value:
                return value
    return None


def search_hotel_web(destination: str, check_in: str | None, check_out: str | None,
                     adults: int = 1, limit_per_provider: int = 5) -> dict[str, Any]:
    """Query every configured search provider concurrently and normalize evidence."""
    dates = f"check-in {check_in}, check-out {check_out}" if check_in and check_out else "dates not provided"
    query = (
        f"Hotels in {destination}, India, {dates}, for {adults} adults. "
        "Find hotel/property name, area or address, displayed room price in INR "
        "and a real hotel photo/image URL when explicitly supplied by the page. "
        "Prioritize official hotel sites and reputable hotel booking/listing pages. "
        "Return source URLs. Exclude attractions and restaurants."
    )
    configured = {
        name: fn for name, fn in _SEARCHERS.items()
        if os.getenv({"Tavily": "TAVILY_API_KEY", "Brave Search": "BRAVE_SEARCH_API_KEY",
                      "Firecrawl": "FIRECRAWL_API_KEY", "Serper": "SERPER_API_KEY",
                      "Exa": "EXA_API_KEY"}[name])
    }
    if not configured:
        return {"status": "not_configured", "provider": "Hotel Web Search",
                "reason": "Configure at least one of TAVILY_API_KEY, FIRECRAWL_API_KEY, SERPER_API_KEY, EXA_API_KEY or BRAVE_SEARCH_API_KEY.",
                "hotels": [], "provider_statuses": {}}

    results: list[dict[str, Any]] = []
    statuses: dict[str, dict[str, str]] = {}
    def run_one(name: str, fn):
        try:
            return name, fn(query, max(1, min(limit_per_provider, 8))), None
        except Exception as exc:
            return name, [], f"{type(exc).__name__}: {str(exc)[:180]}"

    with ThreadPoolExecutor(max_workers=min(5, len(configured))) as pool:
        futures = [pool.submit(run_one, name, fn) for name, fn in configured.items()]
        for future in as_completed(futures):
            name, rows, error = future.result()
            statuses[name] = {"status": "provider_error" if error else ("success" if rows else "no_results")}
            if error:
                statuses[name]["reason"] = error
            for row in rows:
                title, url = row.get("title"), row.get("url")
                if not isinstance(title, str) or not isinstance(url, str) or not url.startswith("https://"):
                    continue
                snippet = str(row.get("content") or "")[:1200]
                match = _PRICE_RE.search(snippet)
                results.append({
                    "name": title,
                    "location": None,
                    "price": match.group(0) if match else None,
                    "price_status": "snippet_evidence" if match else "not_found_in_snippet",
                    "image_url": row.get("image_url") if isinstance(row.get("image_url"), str) and row["image_url"].startswith("https://") else None,
                    "source_url": url,
                    "evidence": snippet,
                    "provider": name,
                    "availability_status": "not_verified",
                })

    deduped: list[dict[str, Any]] = []
    seen: set[str] = set()
    for row in results:
        key = re.sub(r"[^a-z0-9]", "", row["name"].lower())
        if key and key not in seen:
            seen.add(key)
            deduped.append(row)
    return {
        "status": "web_results" if deduped else ("provider_error" if any(x["status"] == "provider_error" for x in statuses.values()) else "no_web_results"),
        "provider": "Hotel Web Search",
        "destination": destination, "check_in": check_in, "check_out": check_out,
        "adults": adults, "hotels": deduped[:20], "provider_statuses": statuses,
        "retrieved_at": datetime.now(timezone.utc).isoformat(),
        "note": "Web search evidence only. Price is extracted only when an INR amount appears in the snippet; exact address/location and live availability are not inferred. Confirm rates and occupancy on the source site.",
    }
