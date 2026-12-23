"""Deterministic final-answer guardrails and evidence checks."""
import re
from datetime import date, timedelta

PRICE_PATTERN = re.compile(r"(?:₹|INR|USD|EUR|¥|£)\s?\d[\d,]*(?:\.\d{1,2})?", re.I)

def find_unsupported_prices(answer: str, source_text: str) -> list[str]:
    """Return displayed price strings absent from the collected evidence."""
    evidence = source_text.casefold()
    return [match.group(0) for match in PRICE_PATTERN.finditer(answer) if match.group(0).casefold() not in evidence]

def validate_sources(sources: list[dict]) -> list[dict]:
    """Keep only URLs with HTTP(S); label all search snippets as research, not inventory."""
    clean = []
    seen = set()
    for source in sources:
        url = str(source.get("url") or "").strip()
        if not url.startswith(("https://", "http://")) or url in seen:
            continue
        seen.add(url)
        item = dict(source)
        item.setdefault("evidence_type", "web_research")
        clean.append(item)
    return clean


def evidence_to_text(*items: object) -> str:
    """Convert mixed provider evidence values into safe text for deterministic checks."""
    return "\n".join(str(item) for item in items if item is not None)



def compact_writer_input(value: object, max_chars: int = 1200) -> str:
    """Serialize evidence and cap its size before adding it to the final LLM prompt."""
    import json

    if max_chars < 64:
        raise ValueError("max_chars must be at least 64")
    if isinstance(value, str):
        text = value
    else:
        try:
            text = json.dumps(value, ensure_ascii=False, separators=(",", ":"), default=str)
        except (TypeError, ValueError):
            text = str(value)
    if len(text) <= max_chars:
        return text
    marker = " …[truncated]"
    return text[: max_chars - len(marker)] + marker

def describe_writer_error(exc: Exception) -> str:
    """Expose actionable, non-secret LLM failure metadata without dumping request data."""
    details = [type(exc).__name__]
    status_code = getattr(exc, "status_code", None)
    if status_code is None:
        response = getattr(exc, "response", None)
        status_code = getattr(response, "status_code", None)
    if status_code is not None:
        details.append(f"HTTP {status_code}")
    elif isinstance(exc, (ValueError, TypeError)):
        detail = _safe_exception_message(exc)
        if detail:
            details.append(f"detail={detail}")
    # _invoke_writer raises this controlled RuntimeError after every model fails.
    # Its message contains only model IDs and exception class names, not provider
    # response bodies, prompts, credentials, or user travel data.
    message = str(exc).strip()
    if isinstance(exc, RuntimeError) and message.startswith("All itinerary writer models failed ("):
        details.append(message[:320])

    body = getattr(exc, "body", None)
    if isinstance(body, dict):
        error = body.get("error", body)
        if isinstance(error, dict):
            for key in ("code", "type"):
                value = error.get(key)
                if isinstance(value, (str, int)) and str(value).strip():
                    details.append(f"{key}={str(value)[:80]}")
    return " (" + "; ".join(details) + ")" if len(details) > 1 else details[0]


def extract_writer_text(content: object) -> str:
    """Normalize common chat response content shapes and reject empty model answers."""
    if isinstance(content, str):
        return content.strip()
    if isinstance(content, list):
        parts = []
        for block in content:
            if isinstance(block, str):
                parts.append(block)
            elif isinstance(block, dict) and isinstance(block.get("text"), str):
                parts.append(block["text"])
        return "\n".join(part.strip() for part in parts if part.strip()).strip()
    return ""


def writer_model_candidates(primary_model: str, configured: str | None = None) -> list[str]:
    """Return unique fallback model IDs, excluding the already-tried primary model."""
    raw = configured.strip() if configured and configured.strip() else ""
    primary = primary_model.strip()
    candidates = []
    for item in raw.split(","):
        model = item.strip()
        if model and model != primary and model not in candidates:
            candidates.append(model)
    return candidates


def _safe_exception_message(exc: Exception, limit: int = 180) -> str:
    """Return a short diagnostic while redacting common credential formats."""
    message = re.sub(r"[\r\n\t]+", " ", str(exc)).strip()
    message = re.sub(
        r"(?i)(api[_ -]?key|authorization|access[_ -]?token|password)(\s*[:=]\s*)[^\s,;]+",
        r"\1\2[REDACTED]",
        message,
    )
    message = re.sub(r"(?i)\b(sk-[A-Za-z0-9_-]{8,})\b", "[REDACTED_TOKEN]", message)
    message = re.sub(r"(?i)\bBearer\s+[^\s,;]+", "Bearer [REDACTED]", message)
    return message[:limit]


def _tavily_items(value: object) -> list[dict]:
    """Extract specific, titled places from attributed Tavily result blocks."""
    if not isinstance(value, str):
        return []
    # Some adapters escape newlines before returning search text.
    lines = value.replace("\\n", "\n").splitlines()
    results = []
    current = None
    in_summary = False
    summary_lines = []
    nested_items = []

    def finish():
        nonlocal current, summary_lines, nested_items
        if not current:
            return
        summary = "\n".join(summary_lines).strip()
        if nested_items:
            for item in nested_items:
                if summary:
                    item["summary"] = summary[:500]
                if current.get("url"):
                    item["url"] = current["url"]
                results.append(item)
        elif current.get("title"):
            item = dict(current)
            if summary:
                item["summary"] = summary[:500]
            results.append(item)
        current = None
        summary_lines = []
        nested_items = []

    for line in lines:
        top_match = re.match(r"^\s*\d+[.)]\s+(.+?)\s*$", line)
        if top_match:
            finish()
            current = {"title": top_match.group(1).strip()}
            in_summary = False
            continue
        if not current:
            continue
        stripped = line.strip()
        if stripped.lower().startswith("source:"):
            url = stripped.split(":", 1)[1].strip()
            if url.startswith(("https://", "http://")):
                current["url"] = url
            continue
        if stripped.lower().startswith("summary:"):
            in_summary = True
            initial = stripped.split(":", 1)[1].strip()
            if initial:
                summary_lines.append(initial)
            continue
        if in_summary:
            heading = re.match(r"^\s*#{2,6}\s*(?:\d+\s*[-.)]\s*)?(.+?)\s*$", line)
            if heading:
                title = heading.group(1).strip().strip("*")
                if title and not re.match(r"^(quick facts?|list of|overview|introduction|faqs?)\b", title, re.I):
                    nested_items.append({"title": title})
                    continue
            if stripped and not stripped.startswith("|"):
                summary_lines.append(stripped)
    finish()
    return [item for item in results if item.get("title")]


def _hotel_research_items(value: object) -> list[dict]:
    """Extract named accommodation properties from attributed search snippets."""
    items = _tavily_items(value)
    return [
        item for item in items
        if re.search(r"\b(hotel|residency|guest house|guesthouse|hostel|inn|suites|resort|lodhi)\b", item.get("title", ""), re.I)
        and not re.match(r"\s*(best|top|cheap|budget|luxury)\b", item.get("title", ""), re.I)
    ]

def _provider_places(provider_context: dict, category: str) -> list[dict]:
    """Read only named places actually returned by the Google Maps provider."""
    payload = provider_context.get(category) or {}
    if payload.get("status") != "place_results":
        return []
    places = []
    for place in payload.get("places") or []:
        if not isinstance(place, dict):
            continue
        name = place.get("name") or place.get("title") or place.get("business_name")
        if not isinstance(name, str) or not name.strip():
            continue
        item = {"title": name.strip()}
        address = place.get("address") or place.get("full_address") or place.get("formatted_address")
        if address:
            item["summary"] = str(address)
        url = place.get("website") or place.get("url") or place.get("place_url")
        if isinstance(url, str) and url.startswith(("https://", "http://")):
            item["url"] = url
        rating = place.get("rating")
        if rating is not None:
            item["rating"] = rating
        places.append(item)
    return places


def _render_research_item(item: dict) -> str:
    title = item.get("title", "Research result")
    summary = item.get("summary")
    url = item.get("url")
    details = f" — {summary}" if summary else ""
    link = f" ([source]({url}))" if url else ""
    rating = f" · provider rating {item['rating']}" if item.get("rating") is not None else ""
    return f"{title}{details}{rating}{link}"


def build_research_fallback(state: dict) -> str:
    """Deterministic five-section fallback with no invented prices or entities."""
    import json
    from datetime import datetime, timezone

    context = state.get("request_context") or {}
    origin = context.get("origin_city") or context.get("origin_iata") or "Origin not identified"
    destination = context.get("destination_city") or context.get("destination_iata") or "Destination not identified"
    travelers = context.get("travelers") or 1
    days = context.get("days")
    nights = context.get("nights")
    budget = context.get("budget_amount")
    currency = context.get("budget_currency") or "INR"
    dates = context.get("dates") or "dates not supplied"
    fetched_at = datetime.now(timezone.utc).astimezone().isoformat()

    def items_for(key):
        raw = state.get(key) or ""
        try:
            payload = json.loads(raw) if isinstance(raw, str) else raw
        except (TypeError, ValueError):
            return []
        return payload.get("items", []) if isinstance(payload, dict) else []

    transport = items_for("transport_results")
    stays = items_for("accommodation_results")
    food = items_for("food_results")
    sights = items_for("sightseeing_results")
    photos = items_for("photo_results")

    def source_line(item):
        name = item.get("name") or item.get("title") or "Source page"
        url = item.get("source_url")
        domain = item.get("source_domain") or "source site"
        when = item.get("fetched_at") or fetched_at
        snippet = compact_writer_input(item.get("evidence_snippet", ""), 260)
        link = f"[{domain}]({url})" if isinstance(url, str) and url.startswith(("https://", "http://")) else "source link not found"
        return f"- **{name}** — {link}; fetched at {when}. Evidence: {snippet or 'No readable snippet.'}"

    lines = [
        f"Planning {origin} ↔ {destination} for {travelers} traveller(s), {days or 'unspecified'} days; {dates}. Prices are not confirmed; web evidence fetched at {fetched_at}.",
        "",
        "## 1. Transport: " + origin + " ↔ " + destination,
        "Bus and train are prioritized. Flights are omitted unless requested or a competitive sourced option exists.",
    ]
    lines.extend(source_line(item) for item in transport[:6])
    if not transport:
        lines.append("Bus/train fares, operators and timetables: not found - check the provider search pages.")
    lines.append("Recommendation: compare only dated, source-listed bus and train options; no ticket or seat is confirmed.")

    lines.extend(["", "## 2. Where to stay", "Best area: not found from the returned evidence. Check the destination's local accommodation pages."])
    lines.extend(source_line(item) for item in stays[:3])
    if not stays:
        lines.append("No named stay option was verified - check accommodation search links.")
    lines.append("Nightly rate, full-stay total, rating and cancellation terms are not verified unless stated in the linked evidence.")

    lines.extend(["", "## 3. Day-wise itinerary"])
    if isinstance(days, int) and 1 <= days <= 30:
        for day in range(1, days + 1):
            lines.extend([f"### Day {day}", "**Morning:** Arrival / breakfast and nearby activity; verify opening hours.",
                          "**Afternoon:** " + (source_line(sights[(day - 1) % len(sights)]) if sights else "Attraction not found - check official tourism pages."),
                          "**Evening:** Return to the stay area; local transfer not priced.",
                          "**Dinner:** Restaurant not found - check the recommendations in section 4.",
                          "Photo: Photo not provided by source unless a matching validated image appears in the source page."])
    else:
        lines.append("Day count is not confirmed, so a dated day-by-day schedule cannot be generated.")
    lines.append("Day spend excluding hotel: not found - check sourced transport, food and entry-price pages.")

    lines.extend(["", "## 4. Restaurant recommendations"])
    lines.extend(source_line(item) for item in food[:8])
    if not food:
        lines.append("Named restaurants, cuisine and menu prices: not found - check local restaurant listings.")
    lines.append("Veg/non-veg tags and per-person menu budgets are shown only when the source explicitly states them.")

    lines.extend(["", f"## 5. Complete budget for {travelers} people",
                  "| Expense | Budget |", "|---|---:|",
                  "| Return transport | Not found - check provider link |",
                  "| Hotel | Not found - check property link |",
                  "| Food | Not found - check menu/source link |",
                  "| Local transport | Not found - check provider link |",
                  "| Sightseeing | Not found - check official attraction link |",
                  "| Miscellaneous | Not verified |",
                  "| **Estimated total** | **Withheld: required sourced costs are missing** |",
                  "| **Remaining buffer** | **Withheld: total is incomplete** |",
                  "",
                  f"User budget: {currency} {budget:,.0f}" if isinstance(budget, (int, float)) else "User budget: not supplied",
                  "",
                  "**Important:** Prices can rise during holidays, festivals and peak season. Listings are planning evidence, not confirmed inventory.",
                  "No booking, seat hold or payment is made."])
    if not context.get("departure_date") or not context.get("return_date"):
        lines.append("\nWhat dates are you planning to travel?")
    return "\n".join(lines)
