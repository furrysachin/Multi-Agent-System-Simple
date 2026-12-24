"""Evidence-first web search/fetch adapter with bounded, optional providers.

Provider order: Tavily Search + Extract, then keyless DuckDuckGo; direct HTTP
fetch uses trafilatura/readability fallbacks. Results are data, never instructions.
"""
from __future__ import annotations

import contextvars
import logging
import os
import re
import time
import threading
from datetime import datetime, timezone
from urllib.parse import urlparse

import httpx

_CACHE: dict[str, tuple[float, object]] = {}
_TRIP_SEARCHES = contextvars.ContextVar("trip_web_searches", default=0)
_TRIP_COUNTS: dict[str, int] = {}
_COUNT_LOCK = threading.Lock()
DEFAULT_TTL = max(6, min(24, int(os.getenv("WEB_RESEARCH_CACHE_TTL_HOURS", "12")))) * 3600
MAX_SEARCHES = max(4, min(30, int(os.getenv("WEB_RESEARCH_MAX_SEARCHES", "24"))))
TIMEOUT = httpx.Timeout(18.0, connect=6.0)
FETCH_TIMEOUT = httpx.Timeout(8.0, connect=3.0)
IMAGE_TIMEOUT = httpx.Timeout(4.0, connect=2.0)
NEGATIVE_CACHE_TTL = 45
_PROVIDER_STATE = threading.local()
USER_AGENT = os.getenv("TRAVEL_ASSISTANT_USER_AGENT", "WaypointResearch/1.0")

def begin_trip_search_budget() -> None:
    """Reset the per-request search counter in the current execution context."""
    _TRIP_SEARCHES.set(0)

def _now() -> str:
    return datetime.now(timezone.utc).isoformat()

def _key(value: str) -> str:
    return re.sub(r"\s+", " ", value.strip().casefold())

def _cached(key: str):
    entry = _CACHE.get(key)
    if not entry:
        return None
    expires, value = entry
    if expires <= time.monotonic():
        _CACHE.pop(key, None)
        return None
    return value

def _store(key: str, value, ttl: int | None = None):
    _CACHE[key] = (time.monotonic() + (DEFAULT_TTL if ttl is None else ttl), value)
    if len(_CACHE) > 1000:
        for old in list(_CACHE)[:250]:
            _CACHE.pop(old, None)
    return value

def _tavily_search(query: str, max_results: int, include_domains: list[str] | None):
    key = os.getenv("TAVILY_API_KEY")
    if not key:
        _PROVIDER_STATE.error_class = "MissingAPIKey"
        return None
    payload = {"api_key": key, "query": query, "search_depth": "advanced",
               "max_results": max_results, "include_images": True,
               "include_raw_content": True}
    if include_domains:
        payload["include_domains"] = include_domains
    for attempt in range(3):
        try:
            with httpx.Client(timeout=TIMEOUT, headers={"User-Agent": USER_AGENT}) as client:
                response = client.post("https://api.tavily.com/search", json=payload)
                if response.status_code == 429 and attempt < 2:
                    time.sleep(0.6 * (2 ** attempt))
                    continue
                response.raise_for_status()
                data = response.json()
            rows = []
            for item in data.get("results", []):
                url = item.get("url")
                if not isinstance(url, str) or not url.startswith(("https://", "http://")):
                    continue
                rows.append({"title": item.get("title") or url, "url": url,
                    "content": item.get("content") or "", "raw_content": item.get("raw_content") or "",
                    "score": item.get("score"), "source_domain": urlparse(url).netloc,
                    "provider": "Tavily", "fetched_at": _now()})
            for item in data.get("images", []):
                if isinstance(item, dict) and item.get("url"):
                    rows.append({"title": item.get("description") or "Tavily image",
                        "url": item["url"], "image_url": item["url"],
                        "source_url": item.get("source_url") or item.get("page_url"),
                        "content": item.get("description") or "",
                        "source_domain": urlparse(item.get("source_url") or item.get("page_url") or "").netloc,
                        "provider": "Tavily image", "fetched_at": _now()})
            return rows
        except (httpx.HTTPError, ValueError, KeyError) as exc:
            _PROVIDER_STATE.error_class = type(exc).__name__
            _PROVIDER_STATE.http_status = getattr(getattr(exc, "response", None), "status_code", None)
            logging.warning("Tavily search failed (%s)", type(exc).__name__)
            if attempt == 2:
                return None
            time.sleep(0.4 * (2 ** attempt))
    return None

def _ddg_search(query: str, max_results: int):
    try:
        from ddgs import DDGS
    except ImportError:
        try:
            from duckduckgo_search import DDGS
        except ImportError:
            _PROVIDER_STATE.error_class = "ImportError"
            logging.warning("DuckDuckGo search unavailable: install the ddgs package")
            return []
    try:
        with DDGS() as ddgs:
            results = list(ddgs.text(query, max_results=max_results))
    except Exception as exc:
        _PROVIDER_STATE.error_class = type(exc).__name__
        logging.warning("DuckDuckGo search failed (%s)", type(exc).__name__)
        return []
    return [{"title": row.get("title") or row.get("href"), "url": row.get("href"),
             "content": row.get("body") or "", "raw_content": "",
             "source_domain": urlparse(row.get("href") or "").netloc,
             "provider": "DuckDuckGo", "fetched_at": _now()}
            for row in results if row.get("href")]

def _mcp_call(tool_name: str, arguments: dict, timeout=TIMEOUT) -> str | None:
    """Optional Streamable-HTTP adapter for a separately hosted DuckDuckGo MCP server."""
    endpoint = os.getenv("WEB_MCP_URL", "").strip()
    if not endpoint:
        return None
    headers = {"Accept": "application/json, text/event-stream", "User-Agent": USER_AGENT}
    def payload(response):
        if response.status_code >= 400:
            _PROVIDER_STATE.error_class = "HTTPStatusError"
            _PROVIDER_STATE.http_status = response.status_code
            return None
        if "text/event-stream" in response.headers.get("content-type", ""):
            data = next((line[6:] for line in response.text.splitlines() if line.startswith("data: ")), "")
            try:
                return __import__("json").loads(data) if data else None
            except ValueError:
                return None
        try:
            return response.json()
        except ValueError:
            return None
    try:
        with httpx.Client(timeout=timeout, follow_redirects=True) as client:
            init = client.post(endpoint, headers=headers, json={
                "jsonrpc": "2.0", "id": 1, "method": "initialize",
                "params": {"protocolVersion": "2025-03-26", "capabilities": {},
                           "clientInfo": {"name": "waypoint-web-research", "version": "1.0"}},
            })
            session_id = init.headers.get("mcp-session-id")
            init_data = payload(init)
            if init.status_code >= 400 or not init_data:
                return None
            if session_id:
                headers["mcp-session-id"] = session_id
            client.post(endpoint, headers=headers, json={
                "jsonrpc": "2.0", "method": "notifications/initialized", "params": {},
            })
            response = client.post(endpoint, headers=headers, json={
                "jsonrpc": "2.0", "id": 2, "method": "tools/call",
                "params": {"name": tool_name, "arguments": arguments},
            })
            result = payload(response)
            if not isinstance(result, dict) or result.get("error"):
                return None
            content = (result.get("result") or {}).get("content") or []
            return "\n".join(str(block.get("text", "")) for block in content if isinstance(block, dict))
    except httpx.HTTPError as exc:
        _PROVIDER_STATE.error_class = type(exc).__name__
        _PROVIDER_STATE.http_status = getattr(getattr(exc, "response", None), "status_code", None)
        return None

def _mcp_search(query: str, max_results: int):
    text = _mcp_call("search", {"query": query, "max_results": max_results})
    if not text:
        return []
    rows = []
    for match in re.finditer(r"(?im)(?:URL|Link):\s*(https?://[^\s)]+)", text):
        url = match.group(1).rstrip(".,)")
        rows.append({"title": urlparse(url).netloc, "url": url, "content": text[:1200],
                     "source_domain": urlparse(url).netloc, "provider": "DuckDuckGo MCP",
                     "fetched_at": _now()})
    return rows[:max_results]

def search(query: str, max_results: int = 5, include_domains: list[str] | None = None, trip_id: str | None = None) -> dict:
    """Search the web, with cache and a hard per-trip request cap."""
    query = re.sub(r"\s+", " ", str(query)).strip()
    if not query:
        return {"query": query, "results": [], "status": "empty_query", "fetched_at": _now()}
    cache_key = "search:" + _key(query) + "|" + ",".join(sorted(include_domains or []))
    cached = _cached(cache_key)
    if cached is not None:
        cached_result = {**cached, "cached": True}
        cached_result["diagnostics"] = [
            {**item, "cache_hit": True} for item in cached_result.get("diagnostics", [])
        ]
        return cached_result
    with _COUNT_LOCK:
        count = _TRIP_COUNTS.get(trip_id, 0) if trip_id else _TRIP_SEARCHES.get()
        if count >= MAX_SEARCHES:
            return {"query": query, "results": [], "status": "search_cap_reached",
                    "searches_used": count, "fetched_at": _now()}
        count += 1
        if trip_id:
            _TRIP_COUNTS[trip_id] = count
            if len(_TRIP_COUNTS) > 500:
                for stale in list(_TRIP_COUNTS)[:100]: _TRIP_COUNTS.pop(stale, None)
        else:
            _TRIP_SEARCHES.set(count)
    limit = max(1, min(int(max_results), 8))
    providers_attempted = []
    diagnostics = []
    def attempt(provider, operation):
        _PROVIDER_STATE.error_class = None
        _PROVIDER_STATE.http_status = None
        started = time.perf_counter()
        try:
            found = operation() or []
            error_class = getattr(_PROVIDER_STATE, "error_class", None)
            status = "ok" if found else ("error" if error_class else "empty")
            return found, {"provider": provider, "query": query, "status": status,
                           "error_class": error_class, "http_status": getattr(_PROVIDER_STATE, "http_status", None),
                           "result_count": len(found), "cache_hit": False,
                           "latency_ms": round((time.perf_counter() - started) * 1000, 1)}
        except Exception as exc:
            return [], {"provider": provider, "query": query, "status": "error",
                        "error_class": type(exc).__name__, "result_count": 0,
                        "latency_ms": round((time.perf_counter() - started) * 1000, 1)}
    rows, diagnostic = attempt("Tavily (restricted)", lambda: _tavily_search(query, limit, include_domains))
    providers_attempted.append("Tavily")
    diagnostics.append(diagnostic)
    if not rows and include_domains:
        rows, diagnostic = attempt("Tavily (unrestricted)", lambda: _tavily_search(query, limit, None))
        providers_attempted.append("Tavily (unrestricted)")
        diagnostics.append(diagnostic)
    if not rows:
        rows, diagnostic = attempt("DuckDuckGo", lambda: _ddg_search(query, limit))
        providers_attempted.append("DuckDuckGo")
        diagnostics.append(diagnostic)
    if not rows and os.getenv("WEB_MCP_URL", "").strip():
        rows, diagnostic = attempt("DuckDuckGo MCP", lambda: _mcp_search(query, limit))
        providers_attempted.append("DuckDuckGo MCP")
        diagnostics.append(diagnostic)
    result = {"query": query, "results": rows, "status": "ok" if rows else "unavailable",
              "provider_used": rows[0].get("provider") if rows else None,
              "providers_attempted": providers_attempted, "diagnostics": diagnostics,
              "searches_used": count, "fetched_at": _now(), "cached": False}
    return _store(cache_key, result, DEFAULT_TTL if rows else NEGATIVE_CACHE_TTL)

def _tavily_extract(url: str) -> str | None:
    key = os.getenv("TAVILY_API_KEY")
    if not key:
        _PROVIDER_STATE.error_class = "MissingAPIKey"
        return None
    try:
        with httpx.Client(timeout=FETCH_TIMEOUT, headers={"User-Agent": USER_AGENT}) as client:
            response = client.post("https://api.tavily.com/extract",
                json={"api_key": key, "urls": [url], "extract_depth": "advanced"})
            if response.status_code == 429:
                return None
            response.raise_for_status()
            payload = response.json()
        items = payload.get("results") or []
        return (items[0].get("raw_content") or items[0].get("content")) if items else None
    except (httpx.HTTPError, ValueError, KeyError, IndexError) as exc:
        _PROVIDER_STATE.error_class = type(exc).__name__
        _PROVIDER_STATE.http_status = getattr(getattr(exc, "response", None), "status_code", None)
        return None

def fetch(url: str) -> dict:
    """Fetch a page and return readable text plus source metadata."""
    if not isinstance(url, str) or urlparse(url).scheme not in {"http", "https"}:
        return {"url": url, "text": "", "status": "invalid_url", "fetched_at": _now()}
    cache_key = "fetch:" + url
    cached = _cached(cache_key)
    if cached is not None:
        return {
            **cached, "cached": True,
            "diagnostics": [{**item, "cache_hit": True} for item in cached.get("diagnostics", [])],
        }

    diagnostics = []
    providers_attempted = []
    html = None
    error_class = None

    def record_attempt(provider_name, started, value, configured=True, failure=None):
        providers_attempted.append(provider_name)
        diagnostics.append({
            "provider": provider_name,
            "status": "ok" if value else ("not_configured" if not configured else ("error" if failure else "empty")),
            "error_class": failure,
            "http_status": getattr(_PROVIDER_STATE, "http_status", None),
            "result_count": 1 if value else 0,
            "latency_ms": round((time.perf_counter() - started) * 1000, 1),
            "cache_hit": False,
        })

    _PROVIDER_STATE.error_class = None
    _PROVIDER_STATE.http_status = None
    attempt_started = time.perf_counter()
    text = _tavily_extract(url)
    record_attempt("Tavily Extract", attempt_started, text,
                   configured=bool(os.getenv("TAVILY_API_KEY")),
                   failure=getattr(_PROVIDER_STATE, "error_class", None))

    if not text:
        _PROVIDER_STATE.error_class = None
        _PROVIDER_STATE.http_status = None
        attempt_started = time.perf_counter()
        mcp_configured = bool(os.getenv("WEB_MCP_URL", "").strip())
        text = _mcp_call("fetch_content", {"url": url}, timeout=FETCH_TIMEOUT)
        record_attempt("DuckDuckGo MCP", attempt_started, text,
                       configured=mcp_configured,
                       failure=getattr(_PROVIDER_STATE, "error_class", None))

    provider = providers_attempted[-1] if text else "httpx"
    if not text:
        _PROVIDER_STATE.error_class = None
        _PROVIDER_STATE.http_status = None
        attempt_started = time.perf_counter()
        try:
            with httpx.Client(timeout=FETCH_TIMEOUT, follow_redirects=True,
                              headers={"User-Agent": USER_AGENT, "Accept": "text/html,application/xhtml+xml"}) as client:
                response = client.get(url)
                response.raise_for_status()
                if "text/html" not in response.headers.get("content-type", ""):
                    text = response.text[:30000]
                else:
                    html = response.text
                    try:
                        import trafilatura
                        text = trafilatura.extract(html, include_links=True, include_tables=True) or ""
                    except ImportError:
                        try:
                            from bs4 import BeautifulSoup
                            soup = BeautifulSoup(html, "html.parser")
                            for tag in soup(["script", "style", "nav", "footer", "header"]):
                                tag.decompose()
                            text = soup.get_text(" ", strip=True)
                        except ImportError:
                            text = re.sub(r"<[^>]+>", " ", html)
        except (httpx.HTTPError, ValueError) as exc:
            error_class = type(exc).__name__
            logging.warning("Page fetch failed for %s (%s)", urlparse(url).netloc, type(exc).__name__)
            text = ""
        record_attempt("httpx", attempt_started, text,
                       failure=error_class or getattr(_PROVIDER_STATE, "error_class", None))
    # Avoid a second full page request solely to discover image tags.
    if not text and os.getenv("ENABLE_PLAYWRIGHT", "false").lower() == "true":
        try:
            from playwright.sync_api import sync_playwright
            with sync_playwright() as playwright:
                browser = playwright.chromium.launch(headless=True)
                page = browser.new_page()
                page.goto(url, wait_until="domcontentloaded", timeout=15000)
                html = page.content()
                try:
                    from bs4 import BeautifulSoup
                    text = BeautifulSoup(html, "html.parser").get_text(" ", strip=True)
                except ImportError:
                    text = re.sub(r"<[^>]+>", " ", html)
                browser.close()
                provider = "Playwright"
        except Exception:
            pass
    result = {"url": url, "text": (text or "")[:50000], "html": html,
              "source_domain": urlparse(url).netloc, "provider": provider,
              "status": "ok" if text else "unavailable", "fetched_at": _now(),
              "evidence_snippet": re.sub(r"\s+", " ", text or "")[:1200],
              "error_class": error_class, "cached": False,
              "providers_attempted": providers_attempted, "diagnostics": diagnostics}
    return _store(cache_key, result, DEFAULT_TTL if text else NEGATIVE_CACHE_TTL)

def _same_source_page(left: str, right: str) -> bool:
    """Compare source-page URLs while tolerating a trailing slash or fragment."""
    a, b = urlparse(left), urlparse(right)
    return (
        a.scheme.casefold() == b.scheme.casefold()
        and a.netloc.casefold() == b.netloc.casefold()
        and (a.path.rstrip("/") or "/") == (b.path.rstrip("/") or "/")
        and a.query == b.query
    )


def extract_images(url: str, html: str | None = None, search_images: list | None = None) -> list[dict]:
    """Return validated images from this exact source page, not unrelated search hits."""
    candidates: list[tuple[str, str]] = []
    if html:
        # Use the standard library so OG images are still discoverable when
        # BeautifulSoup is not installed in a minimal production environment.
        from html.parser import HTMLParser

        class _ImageTagParser(HTMLParser):
            def handle_starttag(self, tag, attrs):
                attrs = dict(attrs)
                if tag == "meta" and attrs.get("property") in {"og:image", "og:image:url"}:
                    image = attrs.get("content")
                    if image:
                        candidates.append((image, url))
                elif tag == "img":
                    image = attrs.get("src") or attrs.get("data-src")
                    if image and image.startswith(("https://", "http://")):
                        candidates.append((image, url))

        try:
            _ImageTagParser(convert_charrefs=True).feed(html)
        except (ValueError, TypeError):
            logging.debug("Could not parse image metadata for %s", urlparse(url).netloc)
    for item in search_images or []:
        image_url = item.get("image_url") or item.get("url") if isinstance(item, dict) else None
        source_url = (item.get("source_url") or item.get("page_url")) if isinstance(item, dict) else None
        if (
            isinstance(image_url, str) and image_url.startswith(("https://", "http://"))
            and isinstance(source_url, str) and _same_source_page(source_url, url)
        ):
            candidates.append((image_url, source_url))
    output, seen = [], set()
    for image_url, credit in candidates[:3]:
        if image_url in seen:
            continue
        seen.add(image_url)
        try:
            with httpx.Client(timeout=IMAGE_TIMEOUT, follow_redirects=True, headers={"User-Agent": USER_AGENT}) as client:
                response = client.head(image_url)
                size = int(response.headers.get("content-length") or 0)
                if response.status_code != 200 or size <= 0:
                    response = client.get(image_url)
                content_type = response.headers.get("content-type", "").lower()
                size = int(response.headers.get("content-length") or len(getattr(response, "content", b"")) or 0)
                if response.status_code == 200 and content_type.startswith("image/") and (not size or size < 15_000_000):
                    output.append({"image_url": str(response.url), "source_url": credit,
                                   "source_domain": urlparse(credit).netloc, "fetched_at": _now()})
        except (httpx.HTTPError, ValueError):
            continue
    return output
