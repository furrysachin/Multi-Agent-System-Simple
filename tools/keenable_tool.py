"""Keyless Keenable Search + Fetch adapter for evidence-only travel research.

Search results from this module are web research, never live inventory or verified prices.
"""
from __future__ import annotations

from datetime import datetime, timezone
import re
from typing import Any
from urllib.parse import urlparse

from dotenv import load_dotenv

from travel_planner.destinations import destination_identity_matches


def _as_result_list(value: Any) -> list[dict[str, Any]]:
    if isinstance(value, list):
        return [item for item in value if isinstance(item, dict)]
    if isinstance(value, str):
        return []
    if isinstance(value, dict):
        for key in ("results", "items", "data"):
            rows = value.get(key)
            if isinstance(rows, list):
                return [item for item in rows if isinstance(item, dict)]
        return [value] if value.get("url") else []
    return []


def _page_text(value: Any) -> str:
    if isinstance(value, str):
        text = value.strip()
        if text.casefold().startswith(("error:", "error ")) or re.search(r"(?i)rate.?limit|quota exceeded|http 40[12]", text):
            return ""
        return text
    if isinstance(value, dict):
        if value.get("error"):
            return ""
        for key in ("content", "text", "markdown", "page_content", "body"):
            item = value.get(key)
            if isinstance(item, str) and item.strip():
                return item.strip()
    return str(value).strip() if value is not None else ""


def keenable_search_fetch(query: str, max_results: int = 3, fetch_limit: int = 2, destination: str | None = None) -> dict[str, Any]:
    """Search and fetch a small number of pages; fail closed without breaking trip planning."""
    try:
        load_dotenv()
        from langchain_keenable import KeenableFetch, KeenableSearch
    except ImportError:
        return {
            "status": "not_installed",
            "provider": "Keenable Search + Fetch",
            "reason": "Install the langchain-keenable package to enable keyless web fallback.",
            "results": [],
        }

    try:
        search = KeenableSearch()
        fetch = KeenableFetch()
        raw = search.invoke({"query": query})
        if isinstance(raw, str) and raw.strip():
            reason = "Keenable rate limit/quota response." if re.search(r"(?i)rate.?limit|quota|429|402", raw) else "Keenable search returned an error response."
            return {"status": "provider_error", "provider": "Keenable Search + Fetch",
                    "reason": reason, "results": []}
        rows = _as_result_list(raw)
        rejected_destination_records = 0
        if destination:
            matching_rows = []
            for item in rows:
                title = str(item.get("title") or item.get("name") or "")
                url = str(item.get("url") or "")
                snippet = str(item.get("snippet") or item.get("content") or item.get("description") or "")
                if destination_identity_matches({"address": f"{title} {url} {snippet}"}, destination):
                    matching_rows.append(item)
                else:
                    rejected_destination_records += 1
            rows = matching_rows
        results: list[dict[str, Any]] = []
        seen: set[str] = set()

        for item in rows[: max(1, min(max_results, 5))]:
            url = str(item.get("url") or "").strip()
            parsed = urlparse(url)
            if parsed.scheme not in {"http", "https"} or not parsed.netloc or url in seen:
                continue
            seen.add(url)
            title = str(item.get("title") or item.get("name") or "Web result").strip()
            snippet = str(item.get("content") or item.get("snippet") or item.get("description") or "").strip()
            # Prevent the known Goa (India) vs Genoa (Italy) route confusion.
            if re.search(r"\bgoa\b", query, re.I) and re.search(r"\b(genoa|italy|liguria)\b", f"{title} {url} {snippet}", re.I):
                continue
            page_content = ""
            if len(results) < max(0, min(fetch_limit, 3)):
                try:
                    page_content = _page_text(fetch.invoke({"url": url}))
                except Exception as exc:
                    page_content = f"Page fetch unavailable ({type(exc).__name__}); search snippet retained."
            results.append({
                "title": title[:300],
                "url": url,
                "snippet": snippet[:1200],
                "page_content": page_content[:5000],
                "evidence_type": "web_research",
                "provider": "Keenable Search + Fetch",
            })

        return {
            "status": "web_results" if results else "no_results",
            "provider": "Keenable Search + Fetch",
            "rejected_destination_records": rejected_destination_records,
            "query": query,
            "retrieved_at": datetime.now(timezone.utc).isoformat(),
            "results": results,
            "note": "Web research only. Not live inventory, confirmed prices, schedules, availability or bookings.",
        }
    except Exception as exc:
        return {
            "status": "provider_error",
            "provider": "Keenable Search + Fetch",
            "reason": f"{type(exc).__name__}",
            "results": [],
        }
