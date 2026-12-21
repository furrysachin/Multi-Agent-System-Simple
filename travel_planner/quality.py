"""Deterministic final-answer guardrails and evidence checks."""
import re
from datetime import date, timedelta

PRICE_PATTERN = re.compile(r"(?:₹|INR|USD|EUR|¥|£)\s?\d[\d,]*(?:\.\d{1,2})?", re.I)

def find_unsupported_prices(answer: str, source_text: str) -> list[str]:
    """Return displayed price strings absent from the collected evidence."""
    evidence = source_text.casefold()
    return [match.group(0) for match in PRICE_PATTERN.finditer(answer) if match.group(0).casefold() not in evidence]

ROUTE_CLAIM_PATTERN = re.compile(
    r"\b(?P<value>\d+(?:\.\d+)?)\s*[- ]?\s*"
    r"(?P<unit>km|kilomet(?:er|re)s?|miles?|mi|minutes?|mins?|hours?|hrs?)\b",
    re.I,
)


def _route_unit_kind(unit: str) -> str:
    unit = unit.casefold()
    return "distance" if unit in {"km", "kilometer", "kilometers", "kilometre", "kilometres", "mile", "miles", "mi"} else "duration"


def _route_value_matches(claim: re.Match, evidence_value: object) -> bool:
    if not isinstance(evidence_value, str):
        return False
    for candidate in ROUTE_CLAIM_PATTERN.finditer(evidence_value):
        if _route_unit_kind(claim.group("unit")) != _route_unit_kind(candidate.group("unit")):
            continue
        if abs(float(claim.group("value")) - float(candidate.group("value"))) < 0.011:
            return True
    return False


def find_unsupported_route_claims(
    answer: str, sightseeing_evidence: str, provider_context: dict
) -> list[str]:
    """Flag numeric distance/time claims not tied to a named place and matching route evidence."""
    route_payload = provider_context.get("sightseeing_routes") or {}
    routes = [
        route for route in route_payload.get("routes", [])
        if isinstance(route, dict) and route.get("status") == "route_estimate"
    ]
    warnings = []
    evidence_text = sightseeing_evidence if isinstance(sightseeing_evidence, str) else str(sightseeing_evidence or "")
    for claim in ROUTE_CLAIM_PATTERN.finditer(answer or ""):
        nearby = (answer[max(0, claim.start() - 140):min(len(answer), claim.end() + 140)]).casefold()
        if _route_unit_kind(claim.group("unit")) == "duration" and not re.search(
            r"\b(drive|driving|walk|walking|ride|route|transfer|away|from|travel|journey)\b",
            nearby,
        ):
            continue
        supported = False
        for route in routes:
            place_name = str(route.get("place_name") or "").strip()
            if not place_name or place_name.casefold() not in nearby:
                continue
            route_value = route.get("distance") if _route_unit_kind(claim.group("unit")) == "distance" else route.get("duration")
            if _route_value_matches(claim, route_value):
                supported = True
                break
        if not supported:
            for item in _tavily_items(evidence_text):
                place_name = str(item.get("title") or "").strip()
                if not place_name or place_name.casefold() not in nearby:
                    continue
                item_text = str(item.get("summary") or "")
                if _route_value_matches(claim, item_text):
                    supported = True
                    break
        if not supported:
            warnings.append(f"{claim.group('value')} {claim.group('unit')}")
    return list(dict.fromkeys(warnings))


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
    lines = value.splitlines()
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
    """Read named places from the configured public provider results only."""
    payload = provider_context.get(category) or {}
    if payload.get("status") != "place_results" and category == "restaurants":
        payload = provider_context.get("indiarestros_restaurants") or {}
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
        summary_parts = [str(address)] if address else []
        menu_items = place.get("menu_items") or []
        priced_items = [
            f"{dish.get('name')} ₹{dish.get('price')}"
            for dish in menu_items
            if isinstance(dish, dict) and isinstance(dish.get("price"), (int, float))
        ][:4]
        if priced_items:
            summary_parts.append("published menu prices: " + ", ".join(priced_items))
        cost_for_two = place.get("cost_for_two")
        if cost_for_two is not None:
            summary_parts.append(f"provider cost for two ₹{cost_for_two}")
        if summary_parts:
            item["summary"] = "; ".join(summary_parts)
        url = place.get("website") or place.get("url") or place.get("place_url")
        if isinstance(url, str) and url.startswith(("https://", "http://")):
            item["url"] = url
        rating = place.get("rating")
        if rating is not None:
            item["rating"] = rating
        places.append(item)
    return places


def _provider_hotels(provider_context: dict) -> list[dict]:
    """Extract date-specific public hotel offers without losing tax-inclusive totals."""
    payload = provider_context.get("public_hotel_offers") or {}
    if payload.get("status") != "public_hotel_results":
        return []
    hotels = []
    for hotel in payload.get("hotels") or []:
        if not isinstance(hotel, dict):
            continue
        name = hotel.get("name") or hotel.get("hotel_name") or hotel.get("title")
        if not isinstance(name, str) or not name.strip():
            continue
        amount = hotel.get("price_with_taxes")
        tax_label = "taxes included" if amount is not None else "tax status not returned"
        if amount is None:
            amount = hotel.get("price")
        currency = payload.get("currency") or "INR"
        summary = [str(hotel.get("area") or hotel.get("address") or "Area not returned")]
        if amount is not None:
            summary.append(f"provider total stay price {currency} {amount} ({tax_label})")
        summary.append(f"dates {payload.get('check_in')} to {payload.get('check_out')}")
        offers = hotel.get("offers") or []
        offer_url = next((offer.get("url") for offer in offers if isinstance(offer, dict) and isinstance(offer.get("url"), str) and offer.get("url").startswith("https://")), None) if isinstance(offers, list) else None
        url = offer_url or hotel.get("booking_url") or hotel.get("url")
        item = {"title": name.strip(), "summary": "; ".join(summary)}
        if isinstance(url, str) and url.startswith(("https://", "http://")):
            item["url"] = url
        if hotel.get("rating") is not None:
            item["rating"] = hotel.get("rating")
        hotels.append(item)
    return hotels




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
    hotels = _provider_hotels(provider_context) or _hotel_research_items(state.get("accommodation_results"))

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
    for label, key, limit in (
        ("Transport research", "transport_results", 3000),
        ("Flight-status research", "flight_results", 3000),
        ("Provider transport data", "live_provider_context", 5000),
    ):
        value = state.get(key)
        if value:
            lines.extend(["", f"**{label}**", compact_writer_input(value, limit)])

    lines.extend(["", "## 3. Budget Breakdown", "", "No trip total or remaining balance is calculated without comparable, sourced costs for the required categories. Budget envelopes are adjustable planning targets only, not provider quotes."])
    if state.get("budget_results"):
        lines.extend(["", compact_writer_input(state["budget_results"], 1200)])
    lines.extend(["", "## 4. Hotel Shortlist", ""])
    if hotels:
        for hotel in hotels[:6]:
            lines.append("- " + _render_research_item(hotel) + ". Search result only; verify property, dates, taxes and room availability directly.")
    elif state.get("accommodation_results"):
        lines.append("Accommodation research was returned, but no individual property could be reliably extracted.\\n" + compact_writer_input(state["accommodation_results"], 1800))
    else:
        lines.append("No named accommodation evidence was returned. Room inventory and live rates are not verified.")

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

    if state.get("sightseeing_results"):
        lines.extend(["", "**Collected sightseeing research**", compact_writer_input(state["sightseeing_results"], 3000)])
    if state.get("food_results"):
        lines.extend(["", "**Collected food research**", compact_writer_input(state["food_results"], 2000)])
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
