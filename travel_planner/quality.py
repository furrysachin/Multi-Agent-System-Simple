"""Deterministic final-answer guardrails and evidence checks."""
import re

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
    raw = configured.strip() if configured and configured.strip() else "claude-haiku-5.5,glm-5.3-flash,grok-4.7"
    primary = primary_model.strip()
    candidates = []
    for item in raw.split(","):
        model = item.strip()
        if model and model != primary and model not in candidates:
            candidates.append(model)
    return candidates


def _safe_exception_message(exc: Exception, limit: int = 180) -> str:
    """Return a short diagnostic while redacting common credential formats."""
    message = re.sub(r"[\\r\\n\\t]+", " ", str(exc)).strip()
    message = re.sub(
        r"(?i)(api[_ -]?key|authorization|access[_ -]?token|password)(\\s*[:=]\\s*)[^\\s,;]+",
        r"\\1\\2[REDACTED]",
        message,
    )
    message = re.sub(r"(?i)\\b(sk-[A-Za-z0-9_-]{8,})\\b", "[REDACTED_TOKEN]", message)
    message = re.sub(r"(?i)\\bBearer\\s+[^\\s,;]+", "Bearer [REDACTED]", message)
    return message[:limit]


def build_research_fallback(state: dict) -> str:
    """Build a conservative, useful report when every synthesis model is unavailable.

    It preserves collected research and creates a day-by-day planning framework,
    but never invents attractions, prices, timetables, availability, or bookings.
    """
    context = state.get("request_context") or {}
    origin = context.get("origin_city") or context.get("origin_iata") or "Origin not identified"
    destination = context.get("destination_city") or context.get("destination_iata") or "Destination not identified"
    days = context.get("days")
    try:
        days = int(days) if days is not None else None
    except (TypeError, ValueError):
        days = None
    if days is not None and not 1 <= days <= 30:
        days = None
    travelers = context.get("travelers") or 1
    budget = context.get("budget_amount")
    currency = context.get("budget_currency") or "INR"
    duration = f"{days} days" if days else "Duration not confirmed"
    budget_text = f"{currency} {budget:,.0f}" if isinstance(budget, (int, float)) else "Not provided"
    dates = context.get("dates") or "Not provided"
    lines = [
        f"# {origin} → {destination} | {duration} | {travelers} traveler(s) | {budget_text}",
        "",
        "> **Research-backed fallback draft:** the itinerary language model was unavailable. This report only uses collected research and clearly marked planning guidance; it does not invent prices or availability.",
        "",
        "## 1. Trip Snapshot & Assumptions",
        "",
        f"- Route: {origin} → {destination}",
        f"- Dates: {dates}",
        f"- Duration: {duration}; nights: not provided",
        f"- Travelers: {travelers}",
        f"- Budget: {budget_text}",
        "",
        "## 2. Transport Options",
        "",
        "Outbound and return options must be checked against the collected provider results below. A flight-status result is not a ticket fare, and a search listing is not a confirmed seat.",
    ]
    transport = state.get("transport_results")
    flights = state.get("flight_results")
    providers = state.get("live_provider_context")
    if transport:
        lines.extend(["", "**Transport research**", compact_writer_input(transport, 1800)])
    if flights:
        lines.extend(["", "**Flight research**", compact_writer_input(flights, 1200)])
    if providers:
        lines.extend(["", "**Provider transport data**", compact_writer_input(providers, 1800)])
    lines.extend([
        "",
        "## 3. Budget Breakdown",
        "",
        "No total is calculated unless the collected evidence contains comparable, sourced costs. Do not treat search snippets or test offers as confirmed quotes.",
    ])
    budget_data = state.get("budget_results")
    if budget_data:
        lines.extend(["", compact_writer_input(budget_data, 900)])
    lines.extend(["", "## 4. Hotel Shortlist", ""])
    accommodation = state.get("accommodation_results")
    if accommodation:
        lines.append(compact_writer_input(accommodation, 1600))
    else:
        lines.append("No named accommodation evidence was returned. Hotel inventory and live room rates are not verified.")
    lines.extend(["", "## 5. Day-by-Day Itinerary", ""])
    if days:
        for day in range(1, days + 1):
            if day == 1:
                guidance = "Keep the schedule light around arrival, transfer, and check-in. Choose only a nearby activity supported by the sightseeing research."
            elif day == days:
                guidance = "Keep time for checkout and the return journey. Avoid scheduling a distant attraction close to departure."
            else:
                guidance = "Group the closest verified sightseeing options together; confirm opening days, entry rules, and local transfer time before fixing the schedule."
            lines.extend([f"### Day {day}", guidance])
    else:
        lines.append("A day-wise schedule cannot be laid out until the trip duration is confirmed.")
    sightseeing = state.get("sightseeing_results")
    if sightseeing:
        lines.extend(["", "**Collected sightseeing research (verify details before visiting)**", compact_writer_input(sightseeing, 1800)])
    lines.extend(["", "## 6. Where to Stay / Area Guide", ""])
    lines.append("Use the accommodation research above to compare areas and commute times. No specific hotel or area is recommended without supporting results.")
    lines.extend(["", "## 7. Food & Local Recommendations", ""])
    food = state.get("food_results")
    lines.append(compact_writer_input(food, 1200) if food else "No food research was returned.")
    lines.extend(["", "## 8. Booking Checklist", "", "- [ ] Verify outbound and return transport fares and availability with the provider.", "- [ ] Confirm hotel dates, taxes, cancellation terms, and room availability.", "- [ ] Check attraction opening days and ticket requirements.", "- [ ] Recheck local transport time and weather before departure.", "- [ ] Keep booking confirmations and travel documents accessible."])
    lines.extend(["", "## 9. Sources & Data Confidence", "", "- Specialist agent outputs: collected research; details may be incomplete.", "- Provider results: use the provider's status and retrieval metadata; availability and prices can change.", "- No ticket or hotel has been booked.", "", "## 10. One Important Follow-up", "", "What are your intended travel dates?"])
    return "\\n".join(lines)


