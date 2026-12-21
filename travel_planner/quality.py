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
    for place in (provider_context.get("attractions") or {}).get("places", []):
        if not isinstance(place, dict) or not place.get("route_geometry"):
            continue
        place_name = str(place.get("name") or place.get("title") or "").strip()
        if not place_name:
            continue
        routes.append({
            "place_name": place_name,
            "distance": f"{place.get('route_geometry_distance_km')} km" if place.get("route_geometry_distance_km") is not None else None,
            "duration": f"{place.get('route_geometry_duration_minutes')} min" if place.get("route_geometry_duration_minutes") is not None else None,
            "status": "route_estimate",
            "provider": place.get("route_geometry_provider") or "OSRM",
        })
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
        if place.get("price") is not None and place.get("currency"):
            summary_parts.append(f"listed ticket price {place.get('currency')} {place.get('price')} (date/slot availability not confirmed)")
        if place.get("duration"):
            summary_parts.append(f"duration {place.get('duration')}")
        if place.get("free_cancellation") is True:
            summary_parts.append("free cancellation listed")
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
    """Extract exact-date Booking.com room offers and date-specific Skyscanner stay totals."""
    hotels: list[dict] = []
    seen: set[str] = set()
    booking = provider_context.get("bookingcom_hotels") or {}
    if booking.get("status") == "hotel_results":
        for hotel in booking.get("hotels") or []:
            if not isinstance(hotel, dict):
                continue
            name = hotel.get("name") or hotel.get("title")
            if not isinstance(name, str) or not name.strip():
                continue
            offer = hotel.get("best_room_offer") or {}
            summary = [str(hotel.get("neighborhood") or hotel.get("district") or hotel.get("address") or "Area not returned")]
            if offer.get("price") is not None:
                tax = "taxes included" if offer.get("tax_inclusive") is True else "taxes/fees not fully returned"
                summary.append(f"Booking.com exact-date room rate INR {offer.get('price')} ({tax})")
                summary.append(str(offer.get("room_name") or "Room type not returned"))
            else:
                summary.append(f"Exact-date room status: {hotel.get('room_rate_status') or 'not verified'}")
            summary.append(f"dates {booking.get('check_in')} to {booking.get('check_out')}")
            url = hotel.get("url")
            item = {"title": name.strip(), "summary": "; ".join(summary)}
            if isinstance(url, str) and url.startswith("https://"):
                item["url"] = url
            if hotel.get("review_score") is not None:
                item["rating"] = hotel.get("review_score")
            hotels.append(item)
            seen.add(name.casefold().strip())

    payload = provider_context.get("public_hotel_offers") or {}
    if payload.get("status") == "public_hotel_results":
        for hotel in payload.get("hotels") or []:
            if not isinstance(hotel, dict):
                continue
            name = hotel.get("name") or hotel.get("hotel_name") or hotel.get("title")
            if not isinstance(name, str) or not name.strip() or name.casefold().strip() in seen:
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
            seen.add(name.casefold().strip())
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
    """Render the same premium report contract when all synthesis models fail."""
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
    activity_places = _provider_places(provider_context, "bookingcom_attractions")
    food_places = (
        _provider_places(provider_context, "restaurants")
        + _provider_places(provider_context, "indiarestros_restaurants")
        + _provider_places(provider_context, "cafes")
    ) or _tavily_items(state.get("food_results"))
    # Remove duplicate restaurant names while preserving provider order.
    seen_food = set()
    food_places = [
        item for item in food_places
        if not (str(item.get("title", "")).casefold() in seen_food
                or seen_food.add(str(item.get("title", "")).casefold()))
    ]
    hotels = _provider_hotels(provider_context) or _hotel_research_items(state.get("accommodation_results"))
    has_goa = "goa" in str(destination).casefold() or context.get("destination_iata") == "GOI"

    lines = [
        f"# {origin} → {destination} | {duration} | {travelers} traveler(s) | {budget_text}",
        f"**Travel dates:** {dates} · **Group size:** {travelers} · **Nights:** {nights if nights is not None else 'Not provided'}",
        "",
        "> **Evidence-backed fallback:** the itinerary writer was unavailable. This report keeps the same sections and renders only names, prices, photos, coordinates and route details present in provider/web results.",
        "",
        "## 1. Trip Overview",
        "",
        f"- Route: {origin} → {destination}",
        f"- Dates: {dates}",
        f"- Duration: {duration}; nights: {nights if nights is not None else 'Not provided'}",
        f"- Travelers: {travelers}",
        f"- Total group budget: {budget_text}",
    ]
    if context.get("duration_warning"):
        lines.extend(["", f"> **Date/duration validation:** {context['duration_warning']}"])
    if context.get("date_range_valid") is False:
        lines.extend(["", "> **Invalid date range:** date-specific transport and stay searches were skipped until dates are corrected."])

    lines.extend([
        "",
        "## 2. Destination Photo Gallery",
        "",
        "The client displays only provider-returned photos matched to their exact hotel, attraction or restaurant cards. Missing source photos remain clearly marked; no stock or unrelated images are substituted.",
        "",
        "## 3. Transport Options",
        "",
        "Flight-status records are not ticket fares. Public schedules and displayed fares are not confirmed seats or bookings.",
    ])
    for label, key, limit in (
        ("Flight research", "flight_results", 1800),
        ("Outbound/return transport research", "transport_results", 2200),
    ):
        value = state.get(key)
        if value:
            lines.extend(["", f"**{label}**", compact_writer_input(value, limit)])
    for key, label in (
        ("busplease_buses", "BusPlease outbound"),
        ("busplease_return_buses", "BusPlease return"),
        ("indian_trains", "Indian Railways outbound schedules"),
        ("indian_return_trains", "Indian Railways return schedules"),
    ):
        value = provider_context.get(key)
        if value and value.get("status") not in {"not_requested", "not_configured"}:
            lines.extend(["", f"**{label}**", compact_writer_input(value, 1100)])

    lines.extend(["", "## 4. Hotel Cards with Photos", ""])
    if hotels:
        for hotel in hotels[:6]:
            lines.append("- " + _render_research_item(hotel) + ". Provider display only; recheck exact dates, occupancy, taxes and room availability before booking.")
    else:
        lines.append("No named date-matched property with a reliable total price was extracted. Hotel availability and price are not verified.")
        if state.get("accommodation_results"):
            lines.append(compact_writer_input(state["accommodation_results"], 1400))

    lines.extend(["", "## 5. Day-wise Itinerary with Photos", ""])
    if days:
        for day in range(1, days + 1):
            day_date = None
            if context.get("departure_date"):
                try:
                    day_date = date.fromisoformat(context["departure_date"]) + timedelta(days=day - 1)
                except (TypeError, ValueError):
                    day_date = None
            day_label = f"### Day {day} — {destination}"
            if day_date:
                day_label += f" — {day_date.isoformat()}"
            lines.extend([day_label, ""])
            if day == 1:
                lines.append("**Morning:** Outbound journey, arrival transfer and check-in/luggage drop. Keep this slot flexible around the actual arrival time.")
            elif day == days:
                lines.append("**Morning:** Breakfast, pack and check out or leave luggage; keep the final activity close to the departure point.")
            else:
                lines.append("**Morning:** Breakfast and begin with the next provider-researched nearby attraction. Group stops by locality; no unverified travel time is added.")
            day_attractions = attractions[(day - 1) * 2:day * 2]
            if day_attractions:
                lines.append("**Sightseeing:** " + " Then consider ".join(_render_research_item(item) for item in day_attractions) + ". Confirm opening days, entry rules and route timing with the source.")
            elif attractions:
                lines.append("**Sightseeing:** Keep the day flexible and choose another named place from the collected shortlist; do not add an unverified stop.")
            else:
                lines.append("**Sightseeing:** No named attraction was returned by the available sources, so no stop is invented.")
            if food_places:
                lines.append("**Food:** " + _render_research_item(food_places[(day - 1) % len(food_places)]) + ". Menu and current opening details must be reconfirmed.")
            else:
                lines.append("**Food:** No named restaurant/cafe evidence was returned; no venue or menu price is invented.")
            if day == days:
                lines.append("**Evening / return:** Allow checkout and transfer time, then take the provider-listed return option that matches the confirmed schedule.")
            else:
                lines.append("**Evening:** Return to the stay area; keep dinner nearby and avoid a long cross-region transfer.")
            lines.append("")
    else:
        lines.append("A dated day-wise schedule cannot be laid out until trip duration is confirmed.")

    lines.extend(["", "## 6. Restaurants & Food", ""])
    if food_places:
        for item in food_places[:12]:
            lines.append("- " + _render_research_item(item))
        lines.append("Menu prices and cost-for-two values are displayed only when returned by the source; periodically refreshed menu data is not live POS pricing.")
    elif state.get("food_results"):
        lines.append(compact_writer_input(state["food_results"], 1600))
    else:
        lines.append("No restaurant or cafe result with source evidence was returned.")
    if activity_places:
        lines.extend(["", "### Tours & ticket prices (listed prices, not date-specific availability)", ""])
        for item in activity_places[:10]:
            lines.append("- " + _render_research_item(item))

    lines.extend([
        "",
        "## 7. Interactive Travel Map",
        "",
        "The client map uses provider-returned coordinates for pins. Road lines are drawn only when a routing provider returns geometry; point-to-point estimates are labelled with their actual reference point and mode. A map pin alone is not a route.",
        "",
        "## 8. Weather Cards",
        "",
    ])
    weather = provider_context.get("weather") or {}
    if weather.get("status") == "forecast":
        lines.append(f"Weather provider: {weather.get('provider')}; location: {weather.get('location')}; retrieved: {weather.get('retrieved_at')}. Forecast is shown only for dates inside the provider horizon.")
    else:
        lines.append("No destination forecast was returned for the full trip date range. Historical averages are not substituted for a forecast.")

    lines.extend(["", "## 9. Budget Dashboard", ""])
    if state.get("budget_results"):
        lines.append(compact_writer_input(state["budget_results"], 2200))
    else:
        lines.append("No comparable provider cost lines were returned. Remaining balance is not calculated.")
    if budget is not None:
        lines.append(f"Planning budget: {budget_text}. Planning envelopes are targets only, NOT provider quotes or actual prices.")
    lines.append("")

    lines.extend([
        "## 10. Final Recommendation",
        "",
        "Choose only the transport and hotel options whose provider results match the exact dates and group size. The trip cannot be confirmed as within budget until outbound transport, return transport, stay, food, local transport and activities all have comparable numeric costs.",
    ])
    if has_goa:
        lines.append("Geography check: Baga and Calangute are in North Goa, not South Goa. Keep North and South Goa visits on separate area-based days.")
    lines.extend([
        "",
        "## 11. Booking Checklist",
        "",
        "- [ ] Recheck outbound and return fares, schedules and seat availability with the provider.",
        "- [ ] Confirm hotel dates, occupancy, taxes, cancellation rules and room availability.",
        "- [ ] Confirm restaurant menu prices, opening hours and dietary options with the venue.",
        "- [ ] Confirm local transport and activity/entry costs before finalizing the budget.",
        "- [ ] Recheck route conditions, weather and attraction opening days before departure.",
        "",
        "This application researches and plans only; it does not book, hold seats or make payments.",
        "",
        "**No ticket or hotel has been booked.**",
        "",
        "**Writer status:** synthesis model unavailable; this report was assembled from retrieved provider and web evidence without inventing missing facts.",
        "",
        ("No additional trip details are required; recheck live prices and availability before booking."
         if context.get("departure_date") and context.get("return_date")
         else "Confirm the exact travel dates before booking."),
    ])
    if state.get("sightseeing_results"):
        lines.extend(["", "**Collected sightseeing sources**", compact_writer_input(state["sightseeing_results"], 1400)])
    if state.get("food_results"):
        lines.extend(["", "**Collected food sources**", compact_writer_input(state["food_results"], 1200)])
    return "\n".join(lines)

