"""Deterministic final-answer guardrails and evidence checks."""
import re
from datetime import date, timedelta

PRICE_PATTERN = re.compile(r"(?:₹|INR|USD|EUR|¥|£)\s?\d[\d,]*(?:\.\d{1,2})?", re.I)

def find_unsupported_prices(answer: str, source_text: str) -> list[str]:
    """Return displayed price strings absent from the collected evidence."""
    def normalize(value: str) -> str:
        text = str(value).casefold().replace("₹", " inr ").replace("$", " usd ")
        text = text.replace("€", " eur ").replace("£", " gbp ").replace("¥", " jpy ")
        text = re.sub(r"(?i)\brs\.?\s*", "inr ", text)
        return re.sub(r"[^a-z0-9.]", "", text)
    evidence = normalize(source_text)
    return [
        match.group(0) for match in PRICE_PATTERN.finditer(answer)
        if normalize(match.group(0)) not in evidence
    ]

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
    """Deterministic five-section fallback; preserve legacy evidence without inventing facts."""
    import json
    from datetime import datetime, timezone

    context = state.get("request_context") or {}
    origin = context.get("origin_city") or context.get("origin_iata") or "Origin not identified"
    destination = context.get("destination_city") or context.get("destination_iata") or "Destination not identified"
    days = context.get("days")
    nights = context.get("nights")
    travelers = context.get("travelers") or 1
    budget = context.get("budget_amount")
    currency = context.get("budget_currency") or "INR"
    dates = context.get("dates") or "Not provided"
    fetched_at = datetime.now(timezone.utc).astimezone().isoformat()
    duration = f"{days} days" if isinstance(days, int) else "Duration not confirmed"
    if isinstance(days, int) and isinstance(nights, int):
        duration += f" / {nights} nights"
    budget_text = f"{currency} {budget:,.0f}" if isinstance(budget, (int, float)) else "Not provided"
    provider_context = state.get("live_provider_context") or {}

    def normalize_legacy(item):
        url = item.get("source_url") or item.get("url")
        title = item.get("name") or item.get("title") or "Research result"
        return {**item, "name": title, "source_url": url,
                "source_domain": item.get("source_domain") or (url.split("/")[2] if isinstance(url, str) and url.startswith(("https://", "http://")) else "source site"),
                "fetched_at": item.get("fetched_at") or fetched_at,
                "evidence_snippet": item.get("evidence_snippet") or item.get("summary") or item.get("snippet") or ""}

    def items_for(key, legacy=False):
        raw = state.get(key) or ""
        try:
            payload = json.loads(raw) if isinstance(raw, str) else raw
        except (TypeError, ValueError):
            payload = None
        if isinstance(payload, dict) and isinstance(payload.get("items"), list):
            return [normalize_legacy(item) for item in payload["items"] if isinstance(item, dict)]
        if legacy and isinstance(raw, str):
            return [normalize_legacy(item) for item in _tavily_items(raw)]
        return []

    transport = items_for("transport_results", True)
    stays = items_for("accommodation_results", True) or [
        normalize_legacy(item) for item in (_provider_places(provider_context, "hotels") or _hotel_research_items(state.get("accommodation_results")))
    ]
    food = items_for("food_results", True) or [
        normalize_legacy(item) for item in (_provider_places(provider_context, "restaurants") + _provider_places(provider_context, "cafes"))
    ]
    sights = items_for("sightseeing_results", True) or [
        normalize_legacy(item) for item in _provider_places(provider_context, "attractions")
    ]
    photos = items_for("photo_results", True)

    def source_line(item):
        name = item.get("name") or item.get("title") or "Source page"
        url = item.get("source_url")
        domain = item.get("source_domain") or "source site"
        when = item.get("fetched_at") or fetched_at
        snippet = compact_writer_input(item.get("evidence_snippet", ""), 260)
        link = f"[{domain}]({url})" if isinstance(url, str) and url.startswith(("https://", "http://")) else "source link not found"
        return f"- **{name}** — {link}; listed on {domain} at {when}. Evidence: {snippet or 'No readable snippet.'}"

    lines = [
        f"# {origin} → {destination} | {duration}",
        f"**{dates} · {travelers} travellers · {budget_text}**",
        f"Planning estimates use listed web evidence fetched at {fetched_at}; inventory is not confirmed.",
        "",
        "## 1. Transport: " + origin + " ↔ " + destination,
        "Compare bus and train first. Flight options are included only when requested or competitively sourced.",
    ]
    lines.extend(source_line(item) for item in transport[:6])
    raw_transport = state.get("transport_results")
    if isinstance(raw_transport, str) and raw_transport.strip() and not transport and not raw_transport.lstrip().startswith(("{", "[")):
        lines.append(compact_writer_input(raw_transport, 600))
    flight_text = state.get("flight_results")
    if isinstance(flight_text, str) and flight_text.strip() and not flight_text.startswith("[Flight research unavailable"):
        lines.extend(["", "Flight/status note: " + compact_writer_input(flight_text, 300),
                      "Flight-status records are not ticket fares or seat availability."])
    if not transport and not raw_transport:
        lines.append("Bus/train fares and schedules: not found - check provider pages.")
    lines.append("My recommendation: choose only a dated, source-listed option after rechecking the provider; no seat is confirmed.")

    lines.extend(["", "## 2. Where to stay",
                  ("Baga and Calangute are in North Goa; keep them separate from South Goa." if "goa" in destination.casefold() else "Choose an area close to the verified sights and departure point; exact area guidance was not found.")])
    lines.extend(source_line(item) for item in stays[:3])
    raw_stay = state.get("accommodation_results")
    if not stays and isinstance(raw_stay, str) and raw_stay.strip() and not raw_stay.lstrip().startswith(("{", "[")):
        lines.append(compact_writer_input(raw_stay, 600))
    if not stays and not raw_stay:
        lines.append("Named properties and date-matched rates: not found - check accommodation links.")
    lines.append("Nightly/full-stay price, rating and cancellation terms are not confirmed unless stated in the linked evidence.")

    lines.extend(["", "## 3. Day-wise itinerary"])
    if isinstance(days, int) and 1 <= days <= 30:
        for day in range(1, days + 1):
            day_date = ""
            if context.get("departure_date"):
                try:
                    day_date = " — " + (date.fromisoformat(context["departure_date"]) + timedelta(days=day - 1)).isoformat()
                except (TypeError, ValueError):
                    pass
            lines.extend([f"### Day {day} — {destination}{day_date}",
                          "**Morning:** Breakfast and a nearby researched activity; check opening hours.",
                          "**Afternoon:** " + (source_line(sights[(day - 1) % len(sights)]) if sights else "Attraction not found - check official tourism pages."),
                          "**Evening:** Return to the stay area; local transport price not found.",
                          "**Dinner:** See the restaurant recommendations in section 4.",
                          "Photo: " + (source_line(photos[(day - 1) % len(photos)]) if photos else "Photo not provided by source.")])
    else:
        lines.append("A dated day-by-day schedule cannot be created until trip duration is confirmed.")
    raw_sights = state.get("sightseeing_results")
    if not sights and isinstance(raw_sights, str) and raw_sights.strip() and not raw_sights.lstrip().startswith(("{", "[")):
        lines.append(compact_writer_input(raw_sights, 700))
    lines.append("Estimated day spend excluding hotel: not found - check sourced transport, menu and entry-price pages.")
    if context.get("duration_warning"):
        lines.extend(["", "**Date/duration validation:** " + str(context["duration_warning"])])

    lines.extend(["", "## 4. Restaurant recommendations"])
    lines.extend(source_line(item) for item in food[:8])
    raw_food = state.get("food_results")
    if not food and isinstance(raw_food, str) and raw_food.strip() and not raw_food.lstrip().startswith(("{", "[")):
        lines.append(compact_writer_input(raw_food, 600))
    if not food and not raw_food:
        lines.append("Named restaurants and menu prices: not found - check local listings.")
    lines.append("Cuisine, veg/non-veg tags and per-person menu budgets are shown only when the source explicitly states them.")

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
                  f"User budget: {budget_text}",
                  ""])
    budget_results = state.get("budget_results")
    if isinstance(budget_results, str) and "targets only, NOT provider quotes" in budget_results:
        lines.append(compact_writer_input(budget_results, 500))
    if isinstance(budget, (int, float)) and budget > 0:
        try:
            from travel_planner.budget import planning_envelopes
            envelopes = planning_envelopes(float(budget), currency)
            lines.extend(["", "| Planning target (not a quote) | Amount |", "|---|---:|"])
            lines.extend([f"| {label} | {currency} {amount:,.0f} |" for label, amount in envelopes.items()])
            lines.append("These are targets only, NOT provider quotes.")
        except (ImportError, ValueError, TypeError):
            pass
    lines.extend(["", "**Important:** Prices may rise during festivals and peak season. Listings are planning evidence, not confirmed inventory.",
                  "This planner does not book, hold seats or take payments. No ticket or hotel has been booked."])
    if not context.get("departure_date") or not context.get("return_date"):
        lines.append("\nWhat dates are you planning to travel?")
    else:
        lines.append("No additional trip details are required; recheck provider prices and availability before booking.")
    return "\n".join(lines)


def normalize_graph_node_update(value):
    """LangGraph update chunks can contain None for nodes that emit no state."""
    return value if isinstance(value, dict) else {}



def build_validated_report_fallback(state: dict) -> str:
    """Render the five report sections only from structured, grounded entity records."""
    context = state.get("request_context") or {}
    research = state.get("validated_research") or {}
    origin = context.get("origin_city") or "Origin not identified"
    destination = context.get("destination_city") or "Destination not identified"
    travelers = context.get("travelers") or 1
    days = context.get("days") or 1
    currency = context.get("budget_currency") or "INR"

    def payload(key):
        value = research.get(key) or {}
        return value if isinstance(value, dict) else {}

    def records(key):
        return [item for item in payload(key).get("items", []) if isinstance(item, dict)]

    def link(item):
        url = item.get("source_url")
        return f"[check source]({url})" if isinstance(url, str) and url.startswith(("https://", "http://")) else "source link not returned"

    def check_link(key):
        candidates = records(key) or payload(key).get("rejected_items", [])
        for item in candidates:
            if isinstance(item, dict):
                value = link(item)
                if value != "source link not returned":
                    return value
        return "no source link returned"

    def source_note(item):
        domain = item.get("source_domain") or "source"
        fetched = item.get("retrieved_at") or item.get("fetched_at") or "retrieval time not returned"
        return f"listed on {domain} at {fetched}"

    def photo(item):
        url = item.get("image_url")
        credit = item.get("image_credit")
        if not url:
            images = item.get("images") or []
            if images and isinstance(images[0], dict):
                url, credit = images[0].get("image_url"), images[0].get("source_url")
        if isinstance(url, str) and url.startswith(("https://", "http://")):
            credit_text = f" (photo credit: {credit})" if credit else ""
            return f"\n\n![Source photo]({url}){credit_text}"
        return "\n\nPhoto not provided by source."

    def price(item, field="price_amount"):
        value = item.get(field)
        if value is None and field == "price_amount":
            value = item.get("price_text")
        if value is None:
            return "not found - check " + link(item)
        return f"{item.get('currency') or currency} {value:g}" if isinstance(value, (int, float)) else str(value)

    def group_total(item, field="price_amount"):
        value = item.get(field)
        if not isinstance(value, (int, float)):
            return "not found - check " + link(item)
        scope = item.get("scope")
        if scope == "per_person":
            return f"{item.get('currency') or currency} {value * travelers:,.0f} (calculated for {travelers})"
        if scope in {"group", "total"}:
            return f"{item.get('currency') or currency} {value:,.0f}"
        return "not found - check " + link(item)

    def stay_total(item):
        total = item.get("total_price")
        if isinstance(total, (int, float)):
            return f"{item.get('currency') or currency} {total:,.0f}"
        nightly = item.get("price_per_night")
        occupancy = str(item.get("occupancy") or "")
        if (
            isinstance(nightly, (int, float)) and context.get("nights")
            and str(travelers) in occupancy and item.get("scope") == "per_night"
        ):
            amount = nightly * int(context["nights"])
            return f"{item.get('currency') or currency} {amount:,.0f} (calculated for {context['nights']} nights)"
        return "not found - check " + link(item)

    lines = [
        f"# {origin} → {destination} | {days} days",
        f"{travelers} traveller(s) · Dates: {context.get('dates') or 'not supplied'}",
        "All factual details below are limited to source-grounded records; nothing is booked.",
        "",
        "## 1. Transport",
    ]
    transport = records("transport_results")
    if transport:
        for item in transport:
            details = [
                f"**{item.get('name', 'Transport option')}**",
                f"Mode: {item.get('mode') or 'not stated'}",
                f"Operator: {item.get('operator') or 'not found - check ' + link(item)}",
                f"Train number: {item.get('train_number') or 'not found - check ' + link(item)}",
                f"Departure: {item.get('departure_time') or 'not found - check ' + link(item)}",
                f"Arrival: {item.get('arrival_time') or 'not found - check ' + link(item)}",
                f"Duration: {item.get('duration') or 'not found - check ' + link(item)}",
                f"Price/person: {price(item)} ({item.get('scope') or 'scope not stated'})",
                f"Group total: {group_total(item)}",
                f"Source: {link(item)} · {source_note(item)}",
            ]
            lines.extend(["- " + details[0], *["  - " + value for value in details[1:]], photo(item)])
    else:
        lines.append("- not found - check " + check_link("transport_results") + ".")
    for mode in ("bus", "train", "flight"):
        if not any(str(item.get("mode", "")).casefold() == mode for item in transport):
            lines.append(f"- {mode.title()}: not found - check " + check_link("transport_results") + ".")

    lines.extend(["", "## 2. Where to stay"])
    stays = records("accommodation_results")
    if stays:
        for item in stays[:3]:
            lines.append(
                f"- **{item.get('name', 'Property')}** · Area: {item.get('area') or 'not found - check ' + link(item)}"
                f" · Per night: {price(item, 'price_per_night')}"
                f" · Full stay: {stay_total(item)}"
                f" · {link(item)} · {source_note(item)}{photo(item)}"
            )
    else:
        lines.append("- not found - check " + check_link("accommodation_results") + ".")
    for missing_index in range(max(0, 3 - len(stays))):
        lines.append(f"- Stay option {len(stays) + missing_index + 1}: not found - check " + check_link("accommodation_results") + ".")

    lines.extend(["", "## 3. Day-wise itinerary"])
    day_plans = sorted(records("sightseeing_results"), key=lambda item: item.get("day_number", 999))
    by_day = {item.get("day_number"): item for item in day_plans if isinstance(item.get("day_number"), int)}
    for day_number in range(1, min(int(days), 60) + 1):
        item = by_day.get(day_number)
        if not item:
            source_items = records("sightseeing_results")
            check = link(source_items[0]) if source_items else check_link("attraction_results")
            lines.append(f"- **Day {day_number}:** not found - check {check}. Photo not provided by source.")
            continue
        lines.append(
            f"- **Day {day_number} — {item.get('name', 'Source-backed day plan')}**"
            f" · Date: {item.get('date') or 'not stated'}"
            f" · Estimated spend: {price(item, 'estimated_spend')}"
            f" · Source: {link(item)} · {source_note(item)}"
        )
        for period in ("morning", "afternoon", "evening"):
            values = item.get(period) or []
            if values:
                lines.append(f"  - {period.title()}: " + "; ".join(values))
        lines.append(photo(item))

    attractions = records("attraction_results")
    if attractions:
        lines.append("")
        lines.append("Source-backed attractions (not assigned to a day unless a DayPlan source says so):")
        for item in attractions:
            lines.append(
                f"- **{item.get('name', 'Attraction')}** · Area: {item.get('area') or 'not found - check ' + link(item)}"
                f" · Hours: {item.get('opening_hours') or 'not found - check ' + link(item)}"
                f" · Entry: {price(item, 'entry_price')} · {link(item)} · {source_note(item)}"
            )
            lines.append(photo(item))

    lines.extend(["", "## 4. Restaurant recommendations"])
    restaurants = records("food_results")
    if restaurants:
        for item in restaurants:
            lines.append(
                f"- **{item.get('name', 'Restaurant')}** · Area: {item.get('area') or 'not found - check ' + link(item)}"
                f" · Veg tag: {item.get('veg_tag') or 'not stated'}"
                f" · Price/person: {price(item, 'price_per_person')}"
                f" · {link(item)} · {source_note(item)}{photo(item)}"
            )
    else:
        lines.append("- not found - check " + check_link("food_results") + ".")

    lines.extend(["", "## 5. Complete budget"])
    summary = state.get("budget_summary") or {}
    engine = summary.get("budget_engine") or {}
    categories = engine.get("categories") or {}
    if context.get("budget_amount") is not None:
        lines.append(f"Stated budget: {currency} {float(context['budget_amount']):,.0f}")
    if summary.get("complete") and engine.get("complete"):
        lines.extend(["| Category | Verified group cost |", "|---|---:|"])
        lines.extend([f"| {key.replace('_', ' ').title()} | {currency} {amount:,.0f} |" for key, amount in categories.items()])
        lines.append(f"| **Total** | **{currency} {engine.get('estimated_total', 0):,.0f}** |")
        if engine.get("remaining_buffer") is not None:
            lines.append(f"| **Remaining buffer** | **{currency} {engine['remaining_buffer']:,.0f}** |")
        else:
            lines.append("| **Remaining buffer** | Not calculated - no budget supplied |")
        if engine.get("over_budget"):
            lines.append("**Warning: verified sourced costs exceed the stated budget.**")
    else:
        missing = engine.get("missing_categories") or summary.get("missing_categories") or []
        lines.append("Verified total and remaining buffer withheld because required sourced categories are missing.")
        lines.append("Missing categories: " + (", ".join(missing) if missing else "not reported") + ".")
    budget_results = state.get("budget_results")
    if isinstance(budget_results, str) and "targets only, NOT provider quotes" in budget_results:
        lines.extend(["", compact_writer_input(budget_results, 500)])
    lines.extend([
        "",
        "Prices and availability can change. Recheck each linked provider before travel.",
        "This planner does not book, hold seats or take payments.",
    ])
    if not context.get("departure_date") or not context.get("return_date"):
        lines.append("What dates are you planning to travel?")
    return "\n".join(lines)
