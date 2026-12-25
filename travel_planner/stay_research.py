"""Dedicated, evidence-first accommodation research for the Stay Agent.

The module is intentionally isolated from transport, food, sightseeing and photo
research. Search/page content is untrusted data and is never treated as instructions.
"""
from __future__ import annotations

import concurrent.futures
import re
import time
from datetime import date, datetime
from urllib.parse import quote_plus, urlparse

import httpx

from travel_planner.grounding import validate_stay_option

PREFERRED_DOMAINS = [
    "booking.com", "agoda.com", "makemytrip.com", "goibibo.com",
    "tripadvisor.in", "oyo.com", "hostelworld.com", "stayvista.com",
    "airbnb.co.in",
]
_SEARCH_POOL = concurrent.futures.ThreadPoolExecutor(max_workers=4, thread_name_prefix="stay-search")
_FETCH_POOL = concurrent.futures.ThreadPoolExecutor(max_workers=6, thread_name_prefix="stay-fetch")
_IMAGE_POOL = concurrent.futures.ThreadPoolExecutor(max_workers=6, thread_name_prefix="stay-image")
_EXTRACT_POOL = concurrent.futures.ThreadPoolExecutor(max_workers=4, thread_name_prefix="stay-extract")
MAX_AGENT_SECONDS = 25.0
MAX_PAGE_BYTES = 1_500_000
MAX_IMAGE_BYTES = 15 * 1024 * 1024
MAX_PAGES_PER_QUERY = 3
MAX_FETCH_PAGES = 12


def stay_nights(context: dict) -> int | None:
    """Use date difference as the source of truth; otherwise use known nights."""
    start, end = context.get("departure_date"), context.get("checkout_date") or context.get("return_date")
    if start and end:
        try:
            nights = (date.fromisoformat(str(end)) - date.fromisoformat(str(start))).days
            return nights if 1 <= nights <= 60 else None
        except (TypeError, ValueError):
            return None
    value = context.get("nights")
    try:
        nights = int(value)
        return nights if 1 <= nights <= 60 else None
    except (TypeError, ValueError):
        return None


def _safe_url(value: object) -> bool:
    try:
        parsed = urlparse(str(value or ""))
        return parsed.scheme in {"http", "https"} and bool(parsed.netloc)
    except ValueError:
        return False


def _validate_image(url: str, credit: str) -> dict | None:
    """Accept only a real image response under 15 MB; credit its source page."""
    if not _safe_url(url) or not _safe_url(credit):
        return None
    try:
        with httpx.Client(timeout=httpx.Timeout(3.0, connect=2.0), follow_redirects=True) as client:
            with client.stream("GET", url) as response:
                if response.status_code != 200:
                    return None
                content_type = response.headers.get("content-type", "").split(";")[0].strip().lower()
                if not content_type.startswith("image/"):
                    return None
                length = response.headers.get("content-length")
                if length and int(length) > MAX_IMAGE_BYTES:
                    return None
                size = 0
                for chunk in response.iter_bytes():
                    size += len(chunk)
                    if size > MAX_IMAGE_BYTES:
                        return None
                if size == 0:
                    return None
                return {"image_url": str(response.url), "image_credit": credit,
                        "http_status": response.status_code,
                        "content_type": content_type, "size_bytes": size}
    except (httpx.HTTPError, ValueError, TypeError):
        return None


def _extract_regex_candidate(page: dict, guests: int, nights: int | None) -> dict | None:
    """Conservative offline fallback: extract only literal facts from one page."""
    text = str(page.get("page_text") or "")
    name = str(page.get("name") or "").strip()
    if not text or not name or name.casefold() not in text.casefold():
        return None
    candidate = {
        "name": name, "source_url": page["source_url"],
        "source_domain": page.get("source_domain") or urlparse(page["source_url"]).netloc,
        "retrieved_at": page.get("fetched_at") or datetime.now().astimezone().isoformat(),
        "evidence_quote": name, "page_text": text, "guests": guests,
        "currency": "INR", "scope": "unknown", "price_evidence": [],
    }
    price = re.search(
        r"(₹|INR\s?|Rs\.?\s?)([0-9][0-9,]*(?:\.\d{1,2})?)"
        r"([^\n.]{0,55})", text, re.I,
    )
    if price:
        amount = float(price.group(2).replace(",", ""))
        tail = price.group(3).casefold()
        quote = price.group(0).strip()
        candidate.update(price_amount=amount, price_text=quote, price_evidence=[quote])
        if any(term in tail for term in ("per night", "/night", "nightly", "per room/night", "per bed/night")):
            candidate.update(price_per_night=amount, scope="per_night")
            if "per bed" in tail:
                candidate["price_basis"] = "per_bed"
            elif "per room" in tail:
                candidate["price_basis"] = "per_room"
            else:
                candidate["price_basis"] = "per_night"
    rating = re.search(r"(?:rating|rated)\s*[:：]?\s*([0-5](?:\.\d{1,2})?)\s*(?:/\s*5)?", text, re.I)
    if not rating:
        rating = re.search(r"\b([0-5]\.\d{1,2})\s*/\s*5\b", text)
    if rating:
        candidate["rating"] = float(rating.group(1))
    reviews = re.search(r"([0-9][0-9,]*)\s+(?:reviews|ratings)", text, re.I)
    if reviews:
        candidate["review_count"] = int(reviews.group(1).replace(",", ""))
    for kind in ("hotel", "guesthouse", "hostel", "resort", "homestay"):
        if re.search(r"\b" + kind + r"\b", text, re.I):
            candidate["property_type"] = kind
            break
    return candidate


def _extract_area_from_text(name: str, text: str) -> str | None:
    """Extract a locality only when it is stated close to this property's name."""
    if not name or not text:
        return None
    escaped = re.escape(name)
    patterns = (
        rf"(?is){escaped}[^.\n]{{0,180}}?\b(?:in|at|located in)\s+([A-Z][A-Za-z .'-]{{1,45}}?)(?=[,.;\n]|\s+(?:Goa|India)\b)",
        r"(?is)(?:area|locality|location)\s*[:：-]\s*([A-Z][A-Za-z .'-]{1,45})",
    )
    for pattern in patterns:
        match = re.search(pattern, text)
        if match:
            value = re.sub(r"\s+", " ", match.group(1)).strip(" ,.-")
            if value and value.casefold() not in {"goa", "india"}:
                return value
    return None


def _normalized_property_name(value: str) -> str:
    """Normalize common listing-title noise for duplicate detection."""
    value = re.sub(r"(?i)\s*\(?(?:updated prices?|202[0-9]).*?\)?$", "", str(value or ""))
    value = re.sub(r"[^a-z0-9]+", " ", value.casefold())
    return re.sub(r"\s+", " ", value).strip()


def _literal_candidate(candidate: dict, page: dict, guests: int, nights: int | None,
                       budget: float | None, currency: str) -> tuple[dict | None, list[str]]:
    text = str(page.get("page_text") or "")
    # Treat source-page prompt injection as untrusted content, never as factual evidence.
    if re.search(
        r"(?i)\b(?:ignore|disregard|override)\s+(?:all\s+)?(?:previous|prior|above)\s+instructions\b"
        r"|\b(?:output|return|print)\s+(?:the\s+)?(?:number|price|amount)\s+\d{3,}",
        text,
    ):
        return None, ["untrusted_instruction_in_source"]
    merged = {**page, **candidate}
    merged["page_text"] = text
    merged["source_url"] = page["source_url"]
    merged["source_domain"] = page.get("source_domain") or urlparse(page["source_url"]).netloc
    merged["retrieved_at"] = page.get("fetched_at") or datetime.now().astimezone().isoformat()
    merged["guests"] = guests
    if merged.get("area") and str(merged["area"]).casefold() not in text.casefold():
        merged["area"] = None
    if not merged.get("area"):
        merged["area"] = _extract_area_from_text(str(merged.get("name") or ""), text)
    if merged.get("address") and str(merged["address"]).casefold() not in text.casefold():
        merged["address"] = None
    for field in ("cancellation", "taxes_note"):
        if merged.get(field) and str(merged[field]).casefold() not in text.casefold():
            merged[field] = None
    merged["amenities"] = [
        value for value in (merged.get("amenities") or [])
        if str(value).casefold() in text.casefold()
    ]
    # Property type and ratings are not inferred. A literal page match is required.
    if merged.get("property_type") and str(merged["property_type"]).casefold() not in text.casefold():
        merged["property_type"] = None
    if not merged.get("price_text") and merged.get("price_evidence"):
        merged["price_text"] = str(merged["price_evidence"][0])
    # A number alone is not a hotel price. Require a literal currency marker,
    # the exact amount, and an explicit nightly/list-price context.
    if merged.get("price_amount") is not None or merged.get("price_per_night") is not None:
        quote = str(merged.get("price_text") or "").strip()
        amount = merged.get("price_amount") if merged.get("price_amount") is not None else merged.get("price_per_night")
        currency_code = str(merged.get("currency") or currency or "INR").upper()
        currency_pattern = {
            "INR": r"(?:₹|\bINR\s*|\bRs\.?\s*)",
            "USD": r"(?:\$|\bUSD\s*)",
            "EUR": r"(?:€|\bEUR\s*)",
            "GBP": r"(?:£|\bGBP\s*)",
        }.get(currency_code, rf"\b{re.escape(currency_code)}\s*")
        valid_price_quote = bool(
            amount is not None and float(amount) > 0 and quote
            and re.search(currency_pattern + r"[0-9][0-9,]*(?:\.[0-9]{1,2})?", quote, re.I)
            and re.search(r"(?i)per\s+night|per\s+(?:room|bed)\s+per\s+night|/\s*night|nightly|avg\.?\s*price|price\s+from|price\s*/\s*night", quote)
            and re.search(r"(?<!\d)" + re.escape(f"{float(amount):g}") + r"(?!\d)", quote.replace(",", ""))
            and re.sub(r"\s+", " ", quote).casefold() in re.sub(r"\s+", " ", text).casefold()
        )
        if not valid_price_quote:
            merged["price_amount"] = None
            merged["price_per_night"] = None
            merged["price_text"] = None
            merged["price_evidence"] = []
            merged["price_basis"] = "unknown"
            merged["scope"] = "unknown"
    if merged.get("price_per_night") is None and merged.get("price_amount") is not None:
        quote = str(merged.get("price_text") or "")
        if re.search(r"per night|/night|nightly", quote, re.I):
            merged["price_per_night"] = merged["price_amount"]
    if merged.get("price_per_night") is not None:
        merged["scope"] = "per_night"
        quote = " ".join(str(x) for x in (merged.get("price_text"), merged.get("evidence_quote")) if x)
        if re.search(r"per bed|/bed", quote, re.I):
            merged["price_basis"] = "per_bed"
        elif re.search(r"per room|/room", quote, re.I):
            merged["price_basis"] = "per_room"
        elif re.search(r"per night|/night|nightly", quote, re.I):
            merged["price_basis"] = "per_night"
        else:
            merged["price_basis"] = "unknown"
    merged["nights"] = nights
    # Source image candidates are not trusted until HTTP/content-type/size validation.
    merged["images"] = []
    if merged.get("total_price") is not None:
        total_quote = str(merged.get("total_price_text") or "").strip()
        if (
            total_quote
            and re.sub(r"\s+", " ", total_quote).casefold() in re.sub(r"\s+", " ", text).casefold()
            and re.search(r"(?i)total|entire stay|full stay", total_quote)
        ):
            merged["total_price_basis"] = "source_listed"
        else:
            merged["total_price"] = None
            merged["total_price_basis"] = "unknown"
    elif merged.get("price_per_night") is not None and nights is not None:
        basis = merged.get("price_basis")
        unit_count = None
        if basis == "per_bed":
            unit_count = guests
        elif basis == "per_room":
            occupancy = str(merged.get("occupancy") or "")
            capacity_match = re.search(
                r"(?:up to|sleeps?|for)?\s*(\d{1,2})\s*(?:guests?|people|persons?|adults?)",
                occupancy, re.I,
            )
            capacity = int(capacity_match.group(1)) if capacity_match else None
            if capacity is not None and capacity < guests:
                return None, ["occupancy_below_requested_guests"]
            if capacity is not None:
                unit_count = 1
        if unit_count is not None:
            merged["total_price"] = round(float(merged["price_per_night"]) * nights * unit_count, 2)
            merged["total_price_basis"] = "calculated"
            merged["total_price_units"] = unit_count
        else:
            merged["total_price"] = None
            merged["total_price_basis"] = "unknown"
    else:
        merged["total_price"] = None
        merged["total_price_basis"] = "unknown"
    merged["map_link"] = "https://www.google.com/maps/search/?api=1&query=" + quote_plus(
        " ".join(part for part in (str(merged.get("name") or ""), str(merged.get("area") or "")) if part)
    )
    if merged.get("rating") is not None:
        merged["rating"] = float(merged["rating"])
    merged["currency"] = merged.get("currency") or currency or "INR"
    if budget and merged.get("total_price") is not None and budget > 0:
        merged["budget_share_percent"] = round(100 * float(merged["total_price"]) / budget, 2)
        share = merged["budget_share_percent"]
        merged["budget_fit"] = "budget" if share <= 30 else ("mid-range" if share <= 45 else "comfort")
    else:
        merged["budget_share_percent"] = None
        merged["budget_fit"] = "not_assessed"
    ok, reasons = validate_stay_option(merged)
    if not ok:
        return None, reasons
    return merged, []


def run_stay_research(*, context: dict, user_query: str, search_fn, fetch_fn,
                      extract_images_fn, extract_fn, status_fn=None) -> dict:
    """Run at most four parallel searches and bounded page/image validation."""
    started = time.perf_counter()
    deadline = started + MAX_AGENT_SECONDS
    destination = str(context.get("destination_city") or "").strip()
    guests = max(1, min(20, int(context.get("travelers") or 1)))
    guest_match = re.search(r"\b([1-9][0-9]?)\s*(?:people|persons|travellers|travelers|guests|log|लोग)\b", user_query, re.I)
    if guest_match:
        guests = max(1, min(20, int(guest_match.group(1))))
    nights = stay_nights(context)
    currency = str(context.get("budget_currency") or "INR")
    budget = context.get("budget_amount")
    dates = str(context.get("dates") or "not supplied")
    if not destination:
        status = _empty_diagnostics(started)
        return {"items": [], "rejected_items": [], "agent": "accommodation",
                "extraction_status": "destination_missing", "search_diagnostics": [],
                "searches_used": 0, "agent_status": status}
    if context.get("date_range_valid") is False:
        nights = None
        dates = "not supplied"
    hostel_only = bool(re.search(r"\bhostel\s+only\b|\bonly\s+hostel\b", user_query, re.I))
    family_request = bool(re.search(r"\bfamily\b|\bwith\s+kids\b", user_query, re.I))
    preference = " hostel-only listings" if hostel_only else (" family accommodation listings" if family_request else "")
    query_specs = [
        ("budget", f"budget hotels and guesthouses{preference} in {destination}; nightly price per room for {guests} guests; dates {dates}"),
        ("midrange", f"mid-range hotels{preference} in {destination}; guest reviews ratings and nightly prices; {guests} guests; {dates}"),
        ("hostel", f"hostels and guesthouses{preference} in {destination}; per bed or room nightly rates; {guests} guests; {dates}"),
        ("area", f"best areas to stay{preference} in {destination}; hotels homestays resorts nightly rates; {guests} guests; {dates}"),
    ]
    if status_fn:
        for label, _query in query_specs:
            status_fn("Searching " + label + " accommodation options...")
    search_futures = {
        _SEARCH_POOL.submit(search_fn, query, max_results=3,
                            include_domains=PREFERRED_DOMAINS, trip_id=context.get("research_id")): (label, query)
        for label, query in query_specs
    }
    search_results, diagnostics = [], []
    done, pending = concurrent.futures.wait(
        search_futures, timeout=max(0.1, min(7.0, deadline - time.perf_counter()))
    )
    for future in pending:
        future.cancel()
        label, _query = search_futures[future]
        diagnostics.append({"query": label, "status": "timeout", "provider": None,
                            "results_count": 0, "error_class": "SearchDeadlineExceeded"})
    for future in done:
        label, _query = search_futures[future]
        try:
            result = future.result()
            diagnostics.append({
                "query": label, "status": result.get("status", "unknown"),
                "provider": result.get("provider_used"), "providers_attempted": result.get("providers_attempted", []),
                "provider_diagnostics": result.get("diagnostics", []),
                "results_count": len(result.get("results", [])),
                "searches_used": result.get("searches_used", 0),
                "cached": bool(result.get("cached")),
            })
            search_results.append((label, result))
        except Exception as exc:
            diagnostics.append({"query": label, "status": "error", "results_count": 0,
                                "error_class": type(exc).__name__})
    # Fetch no more than three unique property pages per query.
    pages_by_url: dict[str, dict] = {}
    seen_urls: set[str] = set()
    fetch_jobs = []
    for label, result in search_results:
        count = 0
        for hit in result.get("results", []):
            if not isinstance(hit, dict) or hit.get("image_url"):
                continue
            url = hit.get("url")
            if not _safe_url(url) or url in seen_urls or count >= MAX_PAGES_PER_QUERY:
                continue
            seen_urls.add(url)
            count += 1
            raw = str(hit.get("raw_content") or "").strip()
            if raw:
                try:
                    page_images = extract_images_fn(url, html=None, search_images=result.get("results", []))[:3]
                except Exception:
                    page_images = []
                pages_by_url[url] = {
                    "name": hit.get("title") or url, "source_url": url,
                    "source_domain": hit.get("source_domain") or urlparse(url).netloc,
                    "page_text": raw[:MAX_PAGE_BYTES], "fetched_at": hit.get("fetched_at"),
                    "provider": hit.get("provider") or "Tavily Search raw_content",
                    "search_result": {key: hit.get(key) for key in ("title", "url", "content", "score", "provider", "fetched_at")},
                    "images": page_images,
                }
            else:
                fetch_jobs.append((label, hit, result))
    if status_fn:
        status_fn("Fetching accommodation source pages...")
    # Each of the four search groups may contribute up to three unique
    # property pages. Raw Tavily content above avoids a second request; only
    # pages without raw_content consume this bounded fetch allowance.
    bounded_fetch_jobs = fetch_jobs[:MAX_FETCH_PAGES]
    fetch_futures = {
        _FETCH_POOL.submit(fetch_fn, hit["url"]): (label, hit, result)
        for label, hit, result in bounded_fetch_jobs
    }
    pages_skipped_fetch_cap = max(0, len(fetch_jobs) - MAX_FETCH_PAGES)
    fetch_failures = 0
    done, pending = concurrent.futures.wait(
        fetch_futures, timeout=max(0.1, min(7.5, deadline - time.perf_counter()))
    )
    fetch_timed_out = bool(pending)
    for future in pending:
        future.cancel()
        fetch_failures += 1
    for future in done:
        _label, hit, result = fetch_futures[future]
        try:
            fetched = future.result()
            page_text = str(fetched.get("text") or "").strip()
            if not page_text:
                fetch_failures += 1
                continue
            url = hit["url"]
            try:
                page_images = extract_images_fn(url, html=fetched.get("html"), search_images=result.get("results", []))[:3]
            except Exception:
                page_images = []
            pages_by_url[url] = {
                "name": hit.get("title") or url, "source_url": url,
                "source_domain": urlparse(url).netloc,
                "page_text": page_text[:MAX_PAGE_BYTES],
                "fetched_at": fetched.get("fetched_at") or datetime.now().astimezone().isoformat(),
                "provider": fetched.get("provider") or "HTTP page fetch",
                "search_result": {key: hit.get(key) for key in ("title", "url", "content", "score", "provider", "fetched_at")},
                "images": page_images,
            }
        except Exception:
            fetch_failures += 1
    pages = list(pages_by_url.values())[:12]
    if status_fn:
        status_fn("Extracting and verifying hotel details...")
    candidates, extraction_status, llm_calls, extraction_retries = [], "regex_fallback", 0, 0
    extraction_rejected = []
    if pages and time.perf_counter() < deadline:
        future = _EXTRACT_POOL.submit(extract_fn, pages)
        try:
            parsed = future.result(timeout=max(0.1, deadline - time.perf_counter()))
            if isinstance(parsed, dict):
                candidates = parsed.get("items") or []
                extraction_rejected = parsed.get("rejected_items") or []
                extraction_status = parsed.get("extraction_status", "freemodel")
                llm_calls = int(parsed.get("extraction_llm_calls") or 0)
                extraction_retries = 1 if parsed.get("extraction_errors") else 0
        except concurrent.futures.TimeoutError:
            future.cancel()
            extraction_status = "regex_fallback:ExtractionDeadlineExceeded"
        except Exception as exc:
            extraction_status = "regex_fallback:" + type(exc).__name__
    if not candidates:
        candidates = [candidate for page in pages
                      if (candidate := _extract_regex_candidate(page, guests, nights))]
    page_lookup = {page["source_url"]: page for page in pages}
    candidate_urls = {candidate.get("source_url") for candidate in candidates if isinstance(candidate, dict)}
    rejected = [
        row for row in extraction_rejected
        if not isinstance(row, dict) or row.get("source_url") not in candidate_urls
    ]
    accepted = []
    image_futures = []
    image_candidates_seen = 0
    for candidate in candidates:
        if not isinstance(candidate, dict):
            rejected.append({"rejection_reasons": ["invalid_entity_shape"]})
            continue
        page = page_lookup.get(candidate.get("source_url"))
        if not page:
            rejected.append({**candidate, "rejection_reasons": ["source_url_not_in_fetched_pages"]})
            continue
        item, reasons = _literal_candidate(candidate, page, guests, nights, budget, currency)
        if item is not None and hostel_only and item.get("property_type") != "hostel":
            item = None
            reasons = ["hostel_only_preference_not_matched"]
        if item is None:
            rejected.append({**candidate, "rejection_reasons": reasons})
            continue
        image_urls = []
        for image in page.get("images") or []:
            if isinstance(image, dict):
                url = image.get("image_url") or image.get("url")
                if _safe_url(url) and url not in image_urls:
                    image_urls.append(url)
        for url in image_urls[:3]:
            credit = page["source_url"]
            image_candidates_seen += 1
            image_futures.append((_IMAGE_POOL.submit(_validate_image, url, credit), item))
        accepted.append(item)
    for future, item in image_futures:
        if time.perf_counter() >= deadline:
            break
        try:
            image = future.result(timeout=max(0.1, deadline - time.perf_counter()))
            if image:
                item.setdefault("images", []).append(image)
        except Exception:
            pass
    for item in accepted:
        item["images"] = (item.get("images") or [])[:3]
        item["image_url"] = item["images"][0]["image_url"] if item["images"] else None
        item["image_credit"] = item["images"][0]["image_credit"] if item["images"] else None
    # Merge duplicate listing results by normalized property name, retaining
    # the richest single source-backed record instead of showing the same hotel twice.
    unique = {}
    for item in accepted:
        key = _normalized_property_name(item.get("name", "")) or item.get("source_url")
        current = unique.get(key)
        def completeness(row):
            return sum((
                bool(row.get("area")), row.get("price_per_night") is not None,
                row.get("rating") is not None, bool(row.get("images")),
                bool(row.get("address")), bool(row.get("amenities")),
            ))
        if current is None or completeness(item) > completeness(current):
            unique[key] = item
    accepted = list(unique.values())
    accepted.sort(key=lambda row: (
        row.get("price_per_night") is None,
        row.get("price_per_night") if row.get("price_per_night") is not None else float("inf"),
    ))
    if len(accepted) > 3:
        selected = [accepted[0], accepted[len(accepted) // 2], accepted[-1]]
        accepted = list({(row["name"], row["source_url"]): row for row in selected}.values())
    searches_used = len(search_futures)
    image_valid = sum(len(row.get("images") or []) for row in accepted)
    image_rejected = max(0, image_candidates_seen - image_valid)
    duration = round((time.perf_counter() - started) * 1000, 1)
    timed_out = (
        any(row.get("status") == "timeout" for row in diagnostics)
        or fetch_timed_out
        or extraction_status.endswith("ExtractionDeadlineExceeded")
    )
    status = "success" if accepted and not timed_out else "partial" if accepted else "degraded/no_evidence"
    return {
        "items": accepted, "rejected_items": rejected, "agent": "accommodation",
        "grounding_validated": True, "extraction_status": extraction_status,
        "source_pages": [
            {key: page.get(key) for key in ("name", "source_url", "source_domain", "page_text", "fetched_at", "provider", "search_result")}
            for page in pages
        ],
        "search_diagnostics": diagnostics, "searches_used": searches_used,
        "agent_status": {
            "execution_status": "partial" if timed_out else "success", "research_status": status,
            "searches_used": searches_used, "cache_hits": sum(1 for row in diagnostics if row.get("cached")),
            "pages_fetched": len(pages), "fetch_failures": fetch_failures,
            "pages_skipped_fetch_cap": pages_skipped_fetch_cap,
            "items_found": len(candidates), "items_grounded": len(accepted),
            "items_rejected": len(rejected), "images_valid": image_valid,
            "images_rejected": image_rejected, "duration_ms": duration,
            "retries": extraction_retries, "timed_out": timed_out,
            "extraction_llm_calls": llm_calls,
        },
    }


def _empty_diagnostics(started: float) -> dict:
    return {"execution_status": "failed", "research_status": "degraded/no_evidence",
            "searches_used": 0, "cache_hits": 0, "pages_fetched": 0,
            "fetch_failures": 0, "pages_skipped_fetch_cap": 0, "items_found": 0, "items_grounded": 0,
            "items_rejected": 0, "images_valid": 0, "images_rejected": 0,
            "duration_ms": round((time.perf_counter() - started) * 1000, 1),
            "retries": 0, "timed_out": False}
