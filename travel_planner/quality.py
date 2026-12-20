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
    """Build the same fixed 10-section visual report when every writer model fails."""
    context = state.get("request_context") or {}
    origin = context.get("origin_city") or context.get("origin_iata") or "Origin not identified"
    destination = context.get("destination_city") or context.get("destination_iata") or "Destination not identified"
    try:
        days = int(context.get("days")) if context.get("days") is not None else None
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
        f"**{dates} · {travelers} travellers · {duration} · {budget_text}**",
        "",
        "> **Research-backed fallback:** the itinerary writer was unavailable. This report keeps the required layout and labels missing evidence instead of inventing photos, prices, schedules or availability.",
        "",
        "## 1. Trip Overview",
        "",
        f"- Route: {origin} → {destination}",
        f"- Dates: {dates}",
        f"- Duration: {duration}; nights: {nights if nights is not None else 'Not provided'}",
        f"- Travellers: {travelers}",
        f"- Total budget: {budget_text}",
        "- Trip status: Research only; no booking or payment has been made.",
    ]
    if context.get("duration_warning"):
        lines.extend(["", "**Date/duration validation**", f"> **Duration clarification:** {context['duration_warning']}"])
    if context.get("date_range_valid") is False:
        lines.extend(["", "> **Date validation:** Date-specific transport and accommodation searches were skipped because the date range is invalid."])

    lines.extend(["", "## 2. Destination Photo Gallery", ""])
    if attractions:
        lines.append("Provider-backed attraction listings were found; matching photos appear only when a photo URL was returned by the provider.")
        lines.extend(["- " + _render_research_item(item) for item in attractions[:8]])
    elif attractions_note:
        lines.append("Sightseeing research was returned, but no verified photo URLs were supplied.")
        lines.append(attractions_note)
    else:
        lines.append("Photo not provided by source — no verified destination or attraction photo URL was returned.")

    lines.extend(["", "## 3. Transport Options", "",
                  "Compare outbound and return travel below. Flight-status records are not ticket fares; public listings are not confirmed seats."])
    for label, key, limit in (
        ("Transport research", "transport_results", 1800),
        ("Flight information", "flight_results", 900),
    ):
        value = state.get(key)
        if isinstance(value, str) and value.strip():
            if key == "flight_results" and re.search(r"live flights|flight status|status:", value, re.I):
                first_line = next((line.strip() for line in value.splitlines() if line.strip()), "Flight-status record")
                lines.extend(["", "**Flight status — not an airfare**", first_line + " — Flight-status records are not ticket fares or seat availability."])
            elif not value.lstrip().startswith(("{", "[")):
                items = _tavily_items(value)
                lines.extend(["", f"**{label}**"])
                if items:
                    lines.extend(["- " + _render_research_item(item) for item in items[:4]])
                else:
                    lines.append(compact_writer_input(value, limit))
    fares = provider_context.get("public_flight_fares") or {}
    if fares.get("status") == "public_fare_results":
        lines.extend(["", "**Flight fares**", "Public flight offers were returned. Recheck the provider's dated fare and seller link; prices can change and no seat is held."])
    elif fares.get("status") == "no_fares_found":
        lines.extend(["", "**Flight fares**", "No matching flight fare offers were returned for these dates."])
    if not state.get("transport_results") and not state.get("flight_results") and fares.get("status") != "public_fare_results":
        lines.append("No verified transport fare or schedule was returned. Check the provider links before choosing a mode.")

    lines.extend(["", "## 4. Hotel Cards with Photos", ""])
    if hotels:
        lines.extend(["- " + _render_research_item(hotel) + ". Research listing only; exact dates, guest capacity, taxes, total-stay price and room availability are not verified." for hotel in hotels[:6]])
    else:
        raw_accommodation = state.get("accommodation_results")
        if isinstance(raw_accommodation, str) and raw_accommodation.strip() and not raw_accommodation.lstrip().startswith(("{", "[", "WEB SEARCH RESULTS")):
            lines.append("Accommodation research note: " + compact_writer_input(raw_accommodation, 500))
        else:
            lines.append("No date-matched property, verified five-night total or room availability was returned. Photo and booking link are unavailable unless supplied by a property provider.")
    lines.append("Do not treat a nightly-only price as the total price for the full stay.")

    lines.extend(["", "## 5. Day-wise Itinerary with Photos", ""])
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
                lines.append("**Morning:** Travel to the destination; transfer to the stay area and check in or leave luggage. Confirm timing against the actual arrival.")
            elif day == days:
                lines.append("**Morning:** Breakfast, pack and check out or leave luggage. Keep activities near the departure point and allow a transfer buffer.")
            else:
                lines.append("**Morning:** Breakfast, then group nearby activities together to reduce local travel.")
            day_attractions = attractions[(day - 1) * 2:day * 2]
            if day_attractions:
                lines.append("**Afternoon:** " + " Then consider ".join(_render_research_item(item) for item in day_attractions) + ". Confirm opening days, entry rules and travel time.")
            elif attractions:
                lines.append("**Afternoon:** Keep this slot flexible or revisit a researched nearby place; no additional attraction is invented.")
            else:
                lines.append("**Afternoon:** No named attraction was verified in the collected research. Confirm a suitable nearby stop before fixing the plan.")
            lines.append("**Photo:** Photo not provided by source unless a matching provider image is attached to this day's place card.")
            if day == days:
                lines.append("**Evening / return:** Allow time for checkout, transfer to the departure point and the return journey. Confirm the return timetable and fare.")
            else:
                lines.append("**Evening:** Return to the stay area; choose a nearby dinner option and avoid an unnecessary cross-city transfer.")
            lines.append("")
    else:
        lines.append("A dated day-by-day schedule cannot be laid out until the trip duration is confirmed.")

    lines.extend(["## 6. Restaurants & Food", ""])
    if food_places:
        lines.extend(["- " + _render_research_item(item) + ". Check cuisine, menu prices for two and current opening hours directly; search results are not reservations." for item in food_places[:8]])
    elif food_note:
        lines.append(food_note)
        lines.append("No verified restaurant photo, menu price or opening status was supplied.")
    else:
        lines.append("No named restaurant/cafe with verified menu pricing was returned. Food photos and prices are unavailable from the supplied evidence.")

    lines.extend(["", "## 7. Interactive Map and Route", ""])
    road = provider_context.get("road_route") or {}
    if road.get("status") == "estimate":
        lines.append(f"- Driving estimate: {road.get('origin', origin)} → {road.get('destination', destination)}")
        if road.get("distance_km") is not None:
            lines.append(f"- Distance: {road['distance_km']} km")
        if road.get("duration_hours") is not None:
            lines.append(f"- Estimated driving time: {road['duration_hours']} hours")
        lines.append("- This is a road-routing estimate, not a bus/train timetable or cab quote.")
    else:
        lines.append("Map pins and route geometry are unavailable because no usable provider coordinates/route were returned. No coordinates or ETAs have been guessed.")

    lines.extend(["", "## 8. Weather Cards", ""])
    weather = provider_context.get("weather") or provider_context.get("weather_forecast") or {}
    if isinstance(weather, dict) and weather.get("status") == "forecast":
        lines.append("A provider forecast was returned. Use only the dates inside its forecast horizon and recheck closer to departure.")
        daily = weather.get("daily") or {}
        dates_list = daily.get("time") or []
        mins = daily.get("temperature_2m_min") or []
        maxs = daily.get("temperature_2m_max") or []
        rain = daily.get("precipitation_probability_max") or []
        lines.extend(["| Date | Min | Max | Rain chance |", "|---|---:|---:|---:|"])
        for index, day_date in enumerate(dates_list[:16]):
            values = [day_date, mins[index] if index < len(mins) else "—",
                      maxs[index] if index < len(maxs) else "—",
                      rain[index] if index < len(rain) else "—"]
            lines.append("| " + " | ".join(str(value) for value in values) + " |")
    else:
        lines.append("Forecast not available for the requested travel dates. Check a current forecast closer to departure; historical climate information must not be presented as a forecast.")

    lines.extend(["", "## 9. Budget Dashboard", "",
                  "Budget targets are planning limits only, not supplier quotes. Verified actual costs and remaining balance are withheld when required categories are missing."])
    budget_results = state.get("budget_results")
    if isinstance(budget_results, str) and budget_results.strip():
        lines.append(compact_writer_input(budget_results, 1200))
    elif isinstance(budget_results, dict) and budget_results:
        lines.append("Budget engine returned structured results; only verified comparable costs should populate actuals.")
    if isinstance(budget, (int, float)) and budget > 0:
        try:
            from travel_planner.budget import planning_envelopes
            envelopes = planning_envelopes(float(budget), currency)
            lines.extend(["", "| Category | Planning target |", "|---|---:|"])
            lines.extend([f"| {label} | {currency} {amount:,.0f} |" for label, amount in envelopes.items()])
            lines.append(f"| **Total budget** | **{currency} {budget:,.0f}** |")
        except (ImportError, ValueError, TypeError):
            lines.append(f"Total group budget: {budget_text}. Category allocations unavailable.")
    else:
        lines.append("Total budget was not supplied; no category allocations are calculated.")

    lines.extend(["", "## 10. Final Recommendation + Booking Checklist", ""])
    area_guidance = (
        "For Goa, Baga and Calangute are in North Goa; keep them separate from South Goa stops."
        if "goa" in str(destination).casefold()
        else "Choose a stay area that reduces transfers between the verified attractions and departure point."
    )
    lines.append(area_guidance)
    lines.append("Best option cannot yet be confirmed until dated return transport, total-stay hotel pricing and local transport costs are verified.")
    lines.extend([
        "",
        "- [ ] Confirm outbound and return transport fares, schedules and availability.",
        "- [ ] Confirm the hotel for the full date range, guest count, taxes and cancellation terms.",
        "- [ ] Confirm local transport and route costs before adding distant attractions.",
        "- [ ] Check activity opening days, entry fees and timed tickets.",
        "- [ ] Recheck weather and provider availability close to departure.",
        "- [ ] Keep booking confirmations and travel documents accessible.",
        "",
        "This planner only researches and plans; it does not book, hold seats or take payments.",
        "No ticket or hotel has been booked.",
        ("Confirm the exact travel dates before booking." if not context.get("departure_date") or not context.get("return_date") else "No additional trip details are required; recheck live prices and availability before booking."),
    ])
    return "\n".join(lines)
