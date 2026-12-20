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
    """Build an evidence-grounded day plan if all synthesis models fail.

    Named attractions and food venues are scheduled only when present in provider
    records or attributed web research. No fares, hours, travel times or bookings
    are invented.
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
    nights = context.get("nights")
    duration = f"{days} days" if days else "Duration not confirmed"
    if days and isinstance(nights, int):
        duration += f" / {nights} nights"
    budget = context.get("budget_amount")
    currency = context.get("budget_currency") or "INR"
    budget_text = f"{currency} {budget:,.0f}" if isinstance(budget, (int, float)) else "Not provided"
    dates = context.get("dates") or "Not provided"
    provider_context = state.get("live_provider_context") or {}
    attractions = _provider_places(provider_context, "attractions") or _tavily_items(state.get("sightseeing_results"))
    food_places = (_provider_places(provider_context, "restaurants") + _provider_places(provider_context, "cafes")) or _tavily_items(state.get("food_results"))
    hotels = _provider_places(provider_context, "hotels") or _hotel_research_items(state.get("accommodation_results"))

    sightseeing_text = state.get("sightseeing_results")
    food_text = state.get("food_results")
    attractions_note = (
        compact_writer_input(sightseeing_text, 700)
        if not attractions and isinstance(sightseeing_text, str) and sightseeing_text.strip()
        and not sightseeing_text.lstrip().startswith(("WEB SEARCH RESULTS", "{", "["))
        else ""
    )
    food_note = (
        compact_writer_input(food_text, 500)
        if not food_places and isinstance(food_text, str) and food_text.strip()
        and not food_text.lstrip().startswith(("WEB SEARCH RESULTS", "{", "["))
        else ""
    )

    lines = [
        f"# {origin} → {destination} | {duration} | {travelers} traveler(s) | {budget_text}",
        "",
        "> **Research-backed fallback draft:** the itinerary writer was unavailable. The schedule below uses only named places found in collected provider/web research; missing fares, opening hours and availability remain unverified.",
        "",
        "## 1. Trip Snapshot & Assumptions",
        "",
        f"- Route: {origin} → {destination}",
        f"- Dates: {dates}",
        f"- Duration: {duration}; nights: {nights if nights is not None else 'Not provided'}",
        f"- Travelers: {travelers}",
        f"- Budget: {budget_text}",
    ]
    if context.get("duration_warning"):
        lines.extend(["", f"> **Date/duration validation:** {context['duration_warning']}"])
    if context.get("date_range_valid") is False:
        lines.extend(["", "> **Invalid date range:** date-specific transport and stay recommendations are withheld until corrected."])
    lines.extend([
        "",
        "## 2. Transport Options",
        "",
        "Provider evidence is reproduced below. Flight-status records are not ticket fares; public listings and schedules are not confirmed seats.",
    ])
    # Keep the user-facing fallback readable: never serialize provider dictionaries,
    # credentials, API metadata or raw JSON into the trip report.
    for label, key, limit in (
        ("Transport research", "transport_results", 1800),
        ("Flight status (not a fare)", "flight_results", 900),
    ):
        value = state.get(key)
        if isinstance(value, str) and value.strip():
            if key == "flight_results" and re.search(r"live flights|flight status|status:", value, re.I):
                status_label = next((line.strip() for line in value.splitlines() if line.strip()), "Flight-status record")
                lines.extend(["", "**Flight information**", status_label + " — flight-status records are not ticket fares or seat availability. Check a dated fare offer before choosing a flight."])
            elif not value.lstrip().startswith(("{", "[")):
                items = _tavily_items(value)
                if items:
                    lines.extend(["", f"**{label}**"] + ["- " + _render_research_item(item) for item in items[:4]])
                else:
                    lines.extend(["", f"**{label}**", compact_writer_input(value, limit)])
    provider_context_text = state.get("live_provider_context")
    if isinstance(provider_context_text, str) and provider_context_text.strip():
        lines.extend(["", "**Transport research note**", compact_writer_input(provider_context_text, 700)])
    else:
        provider_fares = (state.get("live_provider_context") or {}).get("public_flight_fares", {})
        if provider_fares.get("status") == "public_fare_results":
            lines.extend(["", "**Flight fares**", "Public flight offers were returned. Compare the displayed fare and seller link in the transport options; fares can change and no seat is held."])
        elif provider_fares.get("status") == "no_fares_found":
            lines.extend(["", "**Flight fares**", "No matching flight fare offers were returned for these dates."])

    lines.extend(["", "## 3. Budget Breakdown", "", "No trip total or remaining balance is calculated without comparable, sourced costs for the required categories. Budget envelopes are adjustable planning targets only, not provider quotes."])
    if state.get("budget_results"):
        lines.extend(["", compact_writer_input(state["budget_results"], 1200)])
    lines.extend(["", "## 4. Hotel Shortlist", ""])
    if hotels:
        for hotel in hotels[:6]:
            lines.append("- " + _render_research_item(hotel) + ". Search result only; verify property, dates, taxes and room availability directly.")
    elif state.get("accommodation_results"):
        raw_accommodation = state.get("accommodation_results")
        if isinstance(raw_accommodation, str) and raw_accommodation.strip() and not raw_accommodation.lstrip().startswith(("{", "[", "WEB SEARCH RESULTS")):
            lines.append("Accommodation research note: " + compact_writer_input(raw_accommodation, 500))
        else:
            lines.append("Accommodation search results were returned, but no property could be verified for the exact stay. Hotel prices and room availability are not confirmed.")
    else:
        lines.append("No named accommodation evidence was returned. Room inventory and live rates are not verified.")

    if attractions_note:
        lines.extend(["", "**Sightseeing research note**", attractions_note])
    if food_note:
        lines.extend(["", "**Food research note**", food_note])

    lines.extend(["", "## 5. Day-by-Day Itinerary", ""])
    if days:
        for day in range(1, days + 1):
            day_label = f"### Day {day} — {destination}"
            if context.get("departure_date"):
                try:
                    day_date = date.fromisoformat(context["departure_date"]) + timedelta(days=day - 1)
                    day_label += f" — {day_date.isoformat()}"
                except (TypeError, ValueError):
                    pass
            lines.extend([day_label, ""])
            if day == 1:
                lines.append("**Morning:** Travel to the destination, transfer to the stay area and check in or leave luggage. Keep this flexible around the actual arrival time.")
            elif day == days:
                lines.append("**Morning:** Breakfast, pack and check out or leave luggage. Keep sightseeing close to the departure point and allow a transfer buffer.")
            else:
                lines.append("**Morning:** Breakfast, then begin the day's nearby activities. Keep transfers grouped by area.")
            day_attractions = attractions[(day - 1) * 2:day * 2]
            if day_attractions:
                lines.append("**Sightseeing:** " + " Then consider ".join(_render_research_item(item) for item in day_attractions) + ". Confirm opening days, entry rules and local travel time before visiting.")
            elif attractions:
                lines.append("**Sightseeing:** Use the remaining time for rest or a nearby option from the collected sightseeing shortlist; do not add an unverified attraction.")
            else:
                lines.append("**Sightseeing:** No named attraction was returned in the collected research, so no stop is invented. Verify a nearby attraction before fixing this slot.")
            if food_places:
                lines.append("**Food:** " + _render_research_item(food_places[(day - 1) % len(food_places)]) + ". Menu prices and current opening status need confirmation.")
            else:
                lines.append("**Food:** No named restaurant/cafe evidence was returned; choose a convenient verified venue near the day's activity.")
            if day == days:
                lines.append("**Evening / return:** Allow time for checkout, transfer to the departure point and the return journey. The actual return fare and timetable must be checked for the chosen date.")
            else:
                lines.append("**Evening:** Return to the stay area, keep dinner nearby and avoid a late cross-city transfer.")
            lines.append("")
    else:
        lines.append("A day-wise schedule cannot be laid out until the trip duration is confirmed.")

    # Named attractions and restaurants are rendered above as readable shortlists; raw search payloads stay internal.
    area_guidance = (
        "Geography check: Baga and Calangute are in North Goa, not South Goa. Keep North Goa and South Goa activities on separate area-based days."
        if "goa" in str(destination).casefold()
        else "Compare named areas by distance to the itinerary and departure point."
    )
    lines.extend([
        "", "## 6. Where to Stay / Area Guide", "",
        area_guidance + " Search snippets are not confirmed rooms or rates.",
        "", "## 7. Booking Checklist", "",
        "- [ ] Verify outbound and return transport fares, schedules and availability with the provider.",
        "- [ ] Confirm hotel dates, taxes, cancellation terms and room availability.",
        "- [ ] Check attraction opening days, entry rules and ticket requirements.",
        "- [ ] Recheck local travel times and weather before departure.",
        "- [ ] Keep booking confirmations and travel documents accessible.",
        "", "## 8. Contingencies & Important Notes", "",
        "- Keep arrival/departure days flexible for delays and check-in/check-out.",
        "- Confirm weather, closures and local traffic close to the travel date.",
        "- This app searches and plans only; it does not book or pay.",
        "", "## 9. Sources & Data Confidence", "",
        "- Flight-status provider data: route/status evidence only, not airfare.",
        "- Provider place/offer records: status, retrieval time and cached/live labels must be checked in the source payload.",
        "- Tavily results: attributed web research, not live inventory or confirmed prices.",
        "- No ticket or hotel has been booked.",
        "", "## 10. One Important Follow-up", "",
        ("Confirm the exact travel dates before booking." if not context.get("departure_date") or not context.get("return_date") else "No additional trip details are required; recheck live prices and availability before booking."),
    ])
    return "\n".join(lines)
