"""Deterministic final-answer guardrails and evidence checks."""
import re
from datetime import date, timedelta

PRICE_PATTERN = re.compile(r"(?:₹|INR|USD|EUR|¥|£)\s?\d[\d,]*(?:\.\d{1,2})?", re.I)

def sanitize_report_text(answer: str) -> str:
    """Remove raw payloads, naked URLs and missing-data placeholders from user-facing prose."""
    if not isinstance(answer, str):
        return ""
    answer = re.sub(r"(?s)\x60\x60\x60.*?\x60\x60\x60", "", answer)
    answer = re.sub(r"(?is)<img\b[^>]*>", "", answer)
    answer = re.sub(r"!\[[^\]]*\]\((?:<[^>]+>|[^)]+)\)", "", answer)
    missing_data = re.compile(
        r"\b(?:not available|not provided|not supplied|not returned|not verified|"
        r"not confirmed|unavailable|unknown|not configured|not requested|"
        r"no results found|no fares found|no hotels found)\b",
        re.I,
    )
    cleaned = []
    for line in answer.splitlines():
        stripped = line.strip()
        if not stripped:
            cleaned.append("")
            continue
        if missing_data.search(stripped):
            continue
        if stripped.startswith(("{", "}", "[{", "\x60\x60\x60")):
            continue
        if re.match(r"^\s*['\"]?(?:flight_results|accommodation_results|transport_results|food_results|sightseeing_results|writer diagnostic|writer status)\b", stripped, re.I):
            continue
        if "raw json" in stripped.casefold() or "api payload" in stripped.casefold():
            continue
        line = re.sub(r"(?<!\]\()https?://[^\s)]+", "", line)
        if line.strip(" .:·-—").casefold() not in {"", "see", "source", "link"}:
            cleaned.append(line)
    return re.sub(r"\n{3,}", "\n\n", "\n".join(cleaned)).strip()


def find_unsupported_prices(answer: str, source_text: str) -> list[str]:
    """Compare normalized amounts so provider JSON numbers match formatted report prices."""
    from decimal import Decimal, InvalidOperation

    def amount_key(value: str):
        try:
            return Decimal(value.replace(",", "").strip()).quantize(Decimal("0.01"))
        except (InvalidOperation, AttributeError):
            return None

    evidence = source_text or ""
    supported = {
        amount_key(match.group(0).split()[-1].replace("₹", "").replace("$", "").replace("€", "").replace("¥", "").replace("£", ""))
        for match in PRICE_PATTERN.finditer(evidence)
    }
    field_pattern = re.compile(
        r"(?i)[\"']?(?:price|estimated_price|price_estimate|fare|amount|cost_for_two|ticket_price|total_price|budget_amount)[\"']?\s*:\s*[\"']?([\d,]+(?:\.\d{1,2})?)"
    )
    supported.update(amount_key(match.group(1)) for match in field_pattern.finditer(evidence))
    supported.discard(None)

    warnings = []
    for match in PRICE_PATTERN.finditer(answer or ""):
        token = re.search(r"[\d,]+(?:\.\d{1,2})?", match.group(0))
        if not token or amount_key(token.group(0)) not in supported:
            warnings.append(match.group(0))
    return warnings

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
            summary_parts.append(f"listed ticket price {place.get('currency')} {place.get('price')}")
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
            summary = [str(value) for value in (hotel.get("neighborhood"), hotel.get("district"), hotel.get("address")) if value]
            if offer.get("price") is not None:
                if offer.get("tax_inclusive") is True:
                    summary.append(f"Booking.com exact-date room rate INR {offer.get('price')} (taxes included)")
                else:
                    summary.append(f"Booking.com total stay price INR {offer.get('price')}")
                if offer.get("room_name"):
                    summary.append(str(offer["room_name"]))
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
            tax_inclusive_amount = hotel.get("price_with_taxes")
            total_amount = hotel.get("total_price")
            amount = tax_inclusive_amount if tax_inclusive_amount is not None else (
                total_amount if total_amount is not None else (
                    hotel.get("price") if hotel.get("price_type") == "total" else None
                )
            )
            currency = payload.get("currency") or "INR"
            summary = [str(value) for value in (hotel.get("area"), hotel.get("address")) if value]
            if amount is not None:
                if tax_inclusive_amount is not None:
                    summary.append(f"provider total stay price {currency} {amount} (taxes included)")
                elif total_amount is not None:
                    summary.append(f"provider total stay price {currency} {amount}")
                else:
                    summary.append(f"displayed provider total {currency} {amount}")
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
    title = str(item.get("title") or "Research result").replace("[", "\\[").replace("]", "\\]")
    url = item.get("url")
    # Keep booking/venue links clickable without exposing a raw URL as report text.
    display_title = f"[{title}]({url})" if isinstance(url, str) and url.startswith(("https://", "http://")) else title
    summary = item.get("summary")
    details = f" — {summary}" if summary else ""
    rating = f" · provider rating {item['rating']}" if item.get("rating") is not None else ""
    return f"{display_title}{details}{rating}"


def _friendly_source_name(value: object) -> str | None:
    name = str(value or "").casefold()
    if "booking.com" in name or "bookingcom" in name:
        return "Booking.com"
    if "skyscanner" in name:
        return "Skyscanner"
    if "google maps" in name:
        return "Google Maps"
    if "indiarestros" in name:
        return "IndiaRestros"
    if "busplease" in name:
        return "BusPlease"
    if "indian rail" in name or "railway" in name:
        return "Indian Railways"
    if "open-meteo" in name:
        return "Open-Meteo"
    if "osrm" in name:
        return "OpenStreetMap routing"
    if "opentripmap" in name:
        return "OpenTripMap"
    return None


def _display_provider_value(value: object) -> str:
    """Turn nested provider fields into short display text instead of Python dict dumps."""
    if isinstance(value, dict):
        parts = []
        for key in ("name", "display_name", "iata", "code", "airport", "station", "city",
                    "origin", "destination", "from", "to", "airline", "airlines", "carrier",
                    "operated_by", "flight_number", "departure_date", "arrival_date",
                    "departure", "arrival", "time", "scheduled", "local", "departure_time",
                    "arrival_time", "duration", "duration_minutes", "stops", "legs",
                    "segments", "outbound", "return", "itinerary", "offers", "booking_sites",
                    "price_formatted", "quote_time", "quote_age_minutes", "amount", "value",
                    "currency", "formatted", "text", "terminal"):
            if value.get(key) not in (None, ""):
                rendered = _display_provider_value(value[key])
                if rendered and rendered not in parts:
                    parts.append(rendered)
        return " · ".join(parts)
    if isinstance(value, (list, tuple)):
        return " · ".join(part for part in (_display_provider_value(item) for item in value) if part)
    if value in (None, "") or isinstance(value, (dict, list, tuple)):
        return ""
    return str(value)


def _transport_fallback_lines(label: str, payload: object, list_keys: tuple[str, ...]) -> list[str]:
    """Render selected provider transport fields; never dump provider JSON or raw links."""
    if not isinstance(payload, dict) or payload.get("status") not in {
        "public_fare_results", "bus_results", "schedule_results"
    }:
        return []
    provider = _friendly_source_name(payload.get("provider")) or label
    route = " → ".join(str(value) for value in (
        payload.get("origin"), payload.get("destination")
    ) if value)
    lines = [f"### {label}"]
    if route:
        lines.append(f"- Route: {route}")
    if payload.get("journey_date") or payload.get("departure_date"):
        lines.append(f"- Date: {payload.get('journey_date') or payload.get('departure_date')}")
    rows = []
    for key in list_keys:
        value = payload.get(key)
        if isinstance(value, list):
            rows.extend(row for row in value if isinstance(row, dict))
    for row in rows[:5]:
        name = row.get("name") or row.get("airline") or row.get("operator") or row.get("train_name") or row.get("flight_number") or row.get("train_number")
        name_text = _display_provider_value(name)
        details = [name_text] if name_text else []
        for field, label_text in (
            ("departure_time", "Departs"), ("arrival_time", "Arrives"),
            ("departure", "Departs"), ("arrival", "Arrives"),
            ("duration", "Duration"), ("bus_type", "Type"),
            ("legs", "Legs"), ("segments", "Segments"),
            ("outbound", "Outbound"), ("return", "Return"),
            ("offers", "Booking offers"), ("quote_age_minutes", "Quote age (minutes)"),
            ("quote_time", "Quote time"), ("price_formatted", "Displayed fare"),
            ("fare", "Fare"), ("price", "Price"), ("seats_left", "Seats"),
        ):
            rendered = _display_provider_value(row.get(field))
            if rendered:
                details.append(f"{label_text}: {rendered}")
        if details:
            lines.append("- " + " · ".join(details))
    if len(lines) == 1:
        return []
    lines.append(f"- Source: {provider}")
    return lines


def build_research_fallback(state: dict) -> str:
    """Build a clean report from structured provider evidence when synthesis is unavailable."""
    context = state.get("request_context") or {}
    origin = context.get("origin_city") or context.get("origin_iata") or "Origin"
    destination = context.get("destination_city") or context.get("destination_iata") or "Destination"
    days = context.get("days")
    try:
        days = int(days) if days is not None else None
    except (TypeError, ValueError):
        days = None
    travelers = max(1, int(context.get("travelers") or 1))
    nights = context.get("nights")
    departure = context.get("departure_date")
    return_date = context.get("return_date") or context.get("checkout_date")
    budget = context.get("budget_amount")
    currency = context.get("budget_currency") or "INR"
    provider = state.get("live_provider_context") or {}
    datasets = provider.get("datasets") or {}
    def prepare_dataset_item(item):
        if not isinstance(item, dict):
            return {}
        row = dict(item)
        row["title"] = row.get("title") or row.get("name") or row.get("train_name") or row.get("bus_name") or row.get("operator") or "Dataset record"
        details = [
            row.get("city"), row.get("location"), row.get("category_detail"),
            row.get("operator"), row.get("train_number"), row.get("flight_number"),
        ]
        summary = " · ".join(str(value) for value in details if value not in (None, ""))
        if row.get("price") is not None:
            summary = (summary + " · " if summary else "") + f"Historical dataset value: INR {row['price']}"
        if row.get("fare_max") is not None:
            summary += f"–INR {row['fare_max']}"
        if row.get("price_label"):
            summary = (summary + " · " if summary else "") + str(row["price_label"])
        row["summary"] = row.get("summary") or summary
        row["url"] = row.get("url") or row.get("booking_url") or row.get("map_url")
        return row

    hotels = [prepare_dataset_item(item) for item in (datasets.get("hotels") or {}).get("items", [])] if datasets else _provider_hotels(provider)
    attractions = [prepare_dataset_item(item) for item in (datasets.get("sightseeing") or {}).get("items", [])] if datasets else (_provider_places(provider, "attractions") + _provider_places(provider, "bookingcom_attractions"))
    food = [prepare_dataset_item(item) for item in (datasets.get("food") or {}).get("items", [])] if datasets else (_provider_places(provider, "restaurants") + _provider_places(provider, "indiarestros_restaurants") + _provider_places(provider, "cafes"))
    def unique(items):
        result, seen = [], set()
        for item in items:
            key = str(item.get("title") or item.get("name") or "").casefold().strip()
            if key and key not in seen:
                seen.add(key)
                result.append(item)
        return result
    attractions = unique(attractions)[:16]
    food = unique(food)[:12]
    duration_label = f"{days} days" if days else "Trip plan"
    if isinstance(nights, int):
        duration_label += f" / {nights} nights"
    title = f"# {origin} → {destination} | {duration_label} | {travelers} traveller(s)"
    if isinstance(budget, (int, float)):
        title += f" | {currency} {budget:,.0f}"
    lines = [title]
    if departure and return_date:
        lines.append(f"**{departure} to {return_date}** · {travelers} traveller(s)")
    elif departure:
        lines.append(f"**Departure: {departure}** · {travelers} traveller(s)")
    else:
        lines.append(f"**{travelers} traveller(s)**")
    lines.extend(["", "## 1. Trip Overview", "", f"- Route: {origin} → {destination}", f"- Travellers: {travelers}"])
    if departure and return_date:
        lines.append(f"- Travel dates: {departure} to {return_date}")
    elif departure:
        lines.append(f"- Departure date: {departure}")
    if days:
        lines.append(f"- Duration: {days} calendar days")
    if isinstance(nights, int):
        lines.append(f"- Nights: {nights}")
    if isinstance(budget, (int, float)):
        lines.extend([
            f"- Group budget: {currency} {budget:,.0f}",
            f"- Budget per person: {currency} {budget / travelers:,.0f}",
        ])
    if context.get("duration_warning"):
        lines.extend(["", f"> **Date/duration validation:** {context['duration_warning']}"])

    lines.extend(["", "## 2. Destination Photo Gallery", ""])
    lines.extend("- " + _render_research_item(item) for item in attractions[:6])
    if "goa" in str(destination).casefold():
        lines.append("Geography: Baga and Calangute are in North Goa; group South Goa stops separately.")

    lines.extend(["", "## 3. Outbound and Return Transport", ""])
    if datasets:
        transport_datasets = {
            "Flight": state.get("flight_results") or {},
            "Train": datasets.get("trains") or {},
            "Bus": datasets.get("buses") or {},
            "Cab": datasets.get("cabs") or {},
        }
        for label, payload in transport_datasets.items():
            items = payload.get("items", []) if isinstance(payload, dict) else []
            for item in items[:5]:
                route_text = " → ".join(str(item.get(key)) for key in ("origin", "destination") if item.get(key))
                detail = " · ".join(str(item.get(key)) for key in ("operator", "train_number", "flight_number", "departure_time", "arrival_time", "duration") if item.get(key))
                price = item.get("price")
                if price is not None:
                    detail = (detail + " · " if detail else "") + f"Historical dataset value: INR {price}"
                lines.append(f"- {label}: {item.get('name') or item.get('airline') or item.get('train_name') or item.get('bus_name') or item.get('cab_type') or 'Dataset record'}" + (f" · {route_text}" if route_text else "") + (f" · {detail}" if detail else "") + " · Historical record; not live inventory.")
    else:
        legacy_transport = [
            ("Flight — Outbound / Return", state.get("flight_results"), ("flights", "itineraries")),
            ("Bus — Outbound", provider.get("busplease_buses"), ("buses",)),
            ("Bus — Return", provider.get("busplease_return_buses"), ("buses",)),
            ("Train — Outbound", provider.get("indian_trains"), ("trains",)),
            ("Train — Return", provider.get("indian_return_trains"), ("trains",)),
        ]
        for label, payload, keys in legacy_transport:
            lines.extend(_transport_fallback_lines(label, payload, keys))

    lines.extend(["", "## 4. Hotel Options", ""])
    lines.extend("- " + _render_research_item(item) for item in hotels[:6])

    lines.extend(["", "## 5. Sightseeing", ""])
    lines.extend("- " + _render_research_item(item) for item in attractions)

    lines.extend(["", "## 6. Restaurants and Cafes", ""])
    lines.extend("- " + _render_research_item(item) for item in food)

    lines.extend([
        "",
        "## 7. Interactive Map",
        "",
    ])
    def has_coordinates(item: object) -> bool:
        if not isinstance(item, dict):
            return False
        gps = item.get("gps_coordinates") or item.get("coordinates") or item.get("location") or {}
        if isinstance(gps, dict):
            lat = gps.get("latitude", gps.get("lat")) or item.get("latitude", item.get("lat"))
            lon = gps.get("longitude", gps.get("lng", gps.get("lon"))) or item.get("longitude", item.get("lng", item.get("lon")))
        elif isinstance(gps, (list, tuple)) and len(gps) >= 2:
            lat, lon = gps[0], gps[1]
        else:
            lat = item.get("latitude", item.get("lat"))
            lon = item.get("longitude", item.get("lng", item.get("lon")))
        try:
            return lat is not None and lon is not None and -90 <= float(lat) <= 90 and -180 <= float(lon) <= 180
        except (TypeError, ValueError):
            return False

    map_has_coordinates = any(
        has_coordinates(item)
        for payload in datasets.values()
        for item in (payload.get("items") or [])
        if isinstance(payload, dict)
    ) if datasets else False
    route = provider.get("road_route") or {}
    if map_has_coordinates:
        lines.append("Map pins use coordinates included in the downloaded local datasets.")
    if isinstance(route.get("geometry"), dict) and route["geometry"].get("coordinates"):
        lines.append("Road lines use provider-returned route geometry.")
    if route.get("status") in {"route_geometry", "route_estimate"}:
        lines.append(f"Road route source: {route.get('provider') or 'routing provider'}.")

    lines.extend(["", "## 8. Day-wise Itinerary", ""])
    if days and departure:
        for day_number in range(1, days + 1):
            try:
                day_date = date.fromisoformat(departure) + timedelta(days=day_number - 1)
            except (TypeError, ValueError):
                day_date = None
            label = f"### Day {day_number} — {destination}"
            if day_date:
                label += f" — {day_date.isoformat()}"
            lines.extend([label, ""])
            if day_number == 1:
                lines.append("**Morning:** Begin the outbound journey and allow time for arrival, transfer and check-in.")
            else:
                lines.append("**Morning:** Breakfast and a relaxed start.")
            day_attractions = attractions[(day_number - 1) * 2:day_number * 2]
            if day_attractions:
                lines.append("**Afternoon:** " + " · ".join(item["title"] for item in day_attractions))
            else:
                lines.append("**Afternoon:** Keep time flexible for rest and exploring near the confirmed stay.")
            if food:
                meal = food[(day_number - 1) % len(food)]
                lines.append(f"**Meal stop:** {meal['title']}")
            if day_number == days:
                lines.append("**Evening:** Check out and allow transfer time for the return journey.")
            else:
                lines.append("**Evening:** Return to the stay area and keep the evening unhurried.")
            lines.append("")
    lines.extend(["", "## 9. Local Transport", ""])
    if datasets:
        for category, label in (("cabs", "Cab sample"), ("buses", "Intercity bus sample")):
            payload = datasets.get(category) or {}
            for item in payload.get("items", [])[:5]:
                name = item.get("title") or item.get("name") or item.get("operator") or label
                route_text = " → ".join(str(item.get(key)) for key in ("origin", "destination") if item.get(key))
                price = item.get("price")
                detail = f" — Historical dataset value: INR {price}" if price is not None else ""
                lines.append(f"- {label}: {name}" + (f" · {route_text}" if route_text else "") + detail + " · Not a live quote.")
    elif route.get("status") in {"route_geometry", "route_estimate"}:
        lines.append(f"Road routing: {route.get('provider')}. Use this as a driving reference, not a public-transport timetable.")
    for key in ("busplease_buses", "busplease_return_buses"):
        payload = provider.get(key) or {}
        if payload.get("status") == "bus_results":
            lines.append(f"Intercity bus results: {payload.get('provider')}; recheck fares and seats on the provider before travel.")

    lines.extend(["", "## 10. Complete Group Budget", ""])
    if isinstance(budget, (int, float)):
        lines.append(f"- Group budget: {currency} {budget:,.0f}")
        lines.append(f"- Per-person budget: {currency} {budget / travelers:,.0f}")
    budget_summary = state.get("budget_summary") or {}
    verified_total = budget_summary.get("verified_group_total")
    budget_currency = budget_summary.get("currency") or currency
    if isinstance(verified_total, (int, float)):
        subtotal_label = "Provider-backed trip total" if budget_summary.get("complete") else "Provider-backed partial subtotal"
        lines.append(f"- {subtotal_label}: {budget_currency} {verified_total:,.0f}")
    for item in budget_summary.get("items") or []:
        if not isinstance(item, dict) or not isinstance(item.get("amount"), (int, float)):
            continue
        amount = float(item["amount"])
        scope = item.get("scope") or "group"
        group_amount = amount * travelers if scope == "per_person" else amount
        description = item.get("description") or item.get("category") or "Provider cost"
        item_currency = item.get("currency") or budget_currency
        lines.append(
            f"- {item.get('category', 'cost')}: {description} — "
            f"{item_currency} {amount:,.0f} ({scope}; group contribution {item_currency} {group_amount:,.0f})"
        )
    if budget_summary.get("complete") and isinstance(budget_summary.get("remaining"), (int, float)):
        lines.append(f"- Remaining budget: {budget_currency} {budget_summary['remaining']:,.0f}")

    lines.extend(["", "## 11. Sources and Verification", ""])
    sources = ["Local downloaded Indian travel datasets (historical snapshots)"] if datasets else []
    for payload in [
        state.get("flight_results"), provider.get("public_hotel_offers"),
        provider.get("busplease_buses"), provider.get("busplease_return_buses"),
        provider.get("indian_trains"), provider.get("indian_return_trains"),
        provider.get("bookingcom_hotels"), provider.get("bookingcom_attractions"),
        provider.get("attractions"), provider.get("restaurants"), provider.get("cafes"),
        provider.get("indiarestros_restaurants"), provider.get("weather"),
        provider.get("road_route"),
    ]:
        if isinstance(payload, dict):
            source_name = _friendly_source_name(payload.get("provider"))
            if source_name:
                sources.append(source_name)
    for source in dict.fromkeys(sources):
        lines.append(f"- {source}")
    lines.extend(["", "This planner researches and organizes options; it does not make bookings or payments."])
    return "\n".join(line for line in lines if line is not None).strip()
