"""LangGraph travel workflow with parallel specialist research and one LLM synthesis call."""
import os
import re
import uuid
import time
from datetime import date, timedelta
from typing import Annotated, TypedDict
from urllib.parse import quote
import operator
import airportsdata

import certifi
import psycopg
from psycopg.rows import dict_row
from dotenv import load_dotenv
from langchain_core.messages import AnyMessage, HumanMessage, AIMessage, SystemMessage
from langgraph.graph import StateGraph, START, END
from langgraph.checkpoint.postgres import PostgresSaver

from tools.flight_tool import parse_route
from travel_planner.budget import summarize_budget, planning_envelopes, reconcile_provider_costs
from travel_planner.quality import find_unsupported_prices, find_unsupported_route_claims, evidence_to_text, compact_writer_input, extract_writer_text, writer_model_candidates, build_research_fallback, sanitize_report_text
from travel_planner.providers import collect_free_travel_context, search_public_flight_fares
from travel_planner.busplease import search_buses
from travel_planner.date_parser import extract_trip_dates, extract_city_route, extract_trip_days, extract_traveler_count
from travel_planner.observability import summarize_provider_usage, normalize_llm_usage
from travel_planner.agent_runtime import safe_agent_node
from travel_planner.writer import invoke_freemodel_writer

AIRPORTS_BY_IATA = airportsdata.load("IATA")

def _airport_city(iata: str | None) -> str | None:
    if not iata:
        return None
    airport = AIRPORTS_BY_IATA.get(iata.upper(), {})
    return airport.get("city") or airport.get("name") or iata

load_dotenv()
os.environ["SSL_CERT_FILE"] = certifi.where()
os.environ["REQUESTS_CA_BUNDLE"] = certifi.where()

FREEMODEL_API_KEY = os.getenv("FREEMODEL_API_KEY")
if not FREEMODEL_API_KEY:
    raise ValueError("FREEMODEL_API_KEY is missing. Add it to .env.")

def _invoke_writer(messages, on_token=None):
    """Use the documented FreeModel chat endpoint with bounded model failover."""
    primary_model = os.getenv("FREEMODEL_MODEL", "deepseek-v4.1-flash-1017").strip()
    fallback_setting = os.getenv("FREEMODEL_FALLBACK_MODELS")
    models = [primary_model] + writer_model_candidates(primary_model, fallback_setting)
    try:
        timeout = int(os.getenv("FREEMODEL_WRITER_TIMEOUT", "60"))
    except (TypeError, ValueError):
        timeout = 60
    timeout = max(10, min(timeout, 180))
    return invoke_freemodel_writer(
        messages,
        api_key=FREEMODEL_API_KEY,
        base_url=os.getenv("FREEMODEL_BASE_URL", "https://freemodel.in/v1"),
        models=models,
        timeout=timeout,
        on_token=on_token,
    )


class TravelState(TypedDict, total=False):
    messages: Annotated[list[AnyMessage], operator.add]
    user_query: str
    request_context: dict
    flight_results: object
    accommodation_results: object
    transport_results: object
    food_results: object
    sightseeing_results: object
    budget_results: str
    budget_summary: dict
    live_provider_context: dict
    final_answer: str
    verification_warnings: list[str]
    llm_calls: int
    llm_usage: dict
    agent_statuses: Annotated[dict, operator.or_]

def request_analyzer(state: TravelState):
    query = state["user_query"]
    traveler_count = extract_traveler_count(query)
    budget_match = re.search(r"(₹|INR|USD|\$|EUR|€|¥)\s?([\d,]+)", query, re.I)
    origin_iata, destination_iata = parse_route(query)
    city_route = extract_city_route(query)
    trip_days = extract_trip_days(query)
    trip_dates = extract_trip_dates(query)
    departure_date = trip_dates[0] if trip_dates else None
    return_date = trip_dates[1] if len(trip_dates) > 1 else None
    checkout_date = return_date
    nights = None
    declared_days = trip_days
    duration_warning = None
    date_range_valid = True
    if departure_date and return_date:
        try:
            nights = (date.fromisoformat(return_date) - date.fromisoformat(departure_date)).days
            if nights <= 0:
                date_range_valid = False
                duration_warning = "Return date must be after departure date; date-specific transport and stay searches are withheld."
                trip_days = None
                nights = None
            else:
                calendar_days = nights + 1
                if declared_days is not None and declared_days != calendar_days:
                    duration_warning = (
                        f"User wrote {declared_days} days, but {departure_date} to {return_date} "
                        f"spans {calendar_days} calendar days and {nights} nights. "
                        "Use the inclusive date range as the schedule source of truth."
                    )
                trip_days = calendar_days
        except ValueError:
            date_range_valid = False
            duration_warning = "The supplied travel date range is invalid."
            nights = None
    if not checkout_date and departure_date and trip_days:
        try:
            checkout_date = (date.fromisoformat(departure_date) + timedelta(days=max(0, trip_days - 1))).isoformat()
            nights = max(0, (date.fromisoformat(checkout_date) - date.fromisoformat(departure_date)).days)
        except ValueError:
            checkout_date = None
    # Explicit city names are the route source of truth; IATA lookup is an enrichment.
    origin_city = city_route[0] if city_route else _airport_city(origin_iata)
    destination_city = city_route[1] if city_route else _airport_city(destination_iata)
    preflight_question = None
    if not origin_city and not destination_city:
        preflight_question = "Which city are you travelling from, and which city are you travelling to?"
    elif not origin_city:
        preflight_question = "Which city or airport will you depart from?"
    elif not destination_city:
        preflight_question = "Which city is your destination?"
    elif not departure_date:
        preflight_question = "What are your exact departure and return dates? I need the dates to search matching fares and hotel rates."
    elif not checkout_date:
        preflight_question = "What is your return date, or how many days will the trip last?"
    elif not date_range_valid:
        preflight_question = "The dates do not form a valid trip. Please share a departure date and a later return date."
    context = {
        "origin_iata": origin_iata,
        "destination_iata": destination_iata,
        "origin_city": origin_city,
        "destination_city": destination_city,
        "departure_date": departure_date,
        "return_date": return_date,
        "checkout_date": checkout_date,
        "return_date_basis": "user_provided" if return_date else ("derived_from_trip_days" if checkout_date else "not_available"),
        "travelers": traveler_count or 1,
        "budget_amount": float(budget_match.group(2).replace(",", "")) if budget_match else None,
        "budget_currency": ({"₹": "INR", "INR": "INR", "$": "USD", "USD": "USD", "€": "EUR", "EUR": "EUR", "¥": "JPY"}.get(budget_match.group(1).upper(), "INR") if budget_match else None),
        "days": trip_days,
        "declared_days": declared_days,
        "nights": nights,
        "date_range_valid": date_range_valid,
        "duration_warning": duration_warning,
        "dates": (f"{departure_date} to {return_date or checkout_date}" if departure_date and (return_date or checkout_date) else departure_date) or "not supplied",
        "preflight_question": preflight_question,
    }
    return {"request_context": context}

def flight_agent(state: TravelState):
    """Search actual displayed airfare offers; flight-status feeds are not ticket-price APIs."""
    context = state.get("request_context", {})
    return {
        "flight_results": search_public_flight_fares(
            context.get("origin_iata"),
            context.get("destination_iata"),
            context.get("departure_date"),
            context.get("return_date") or context.get("checkout_date"),
            context.get("travelers", 1),
        )
    }

def free_provider_agent(state: TravelState):
    """Collect best-effort weather, fares, hotel offers, train schedules, local places, route estimates and optional Amadeus TEST offers."""
    context = state.get("request_context", {})
    if context.get("date_range_valid") is False:
        return {"live_provider_context": {"status": "skipped", "reason": "Invalid departure/return date range."}}
    origin_city = context.get("origin_city")
    destination_city = context.get("destination_city")
    transport_destination_city = "Goa" if context.get("destination_iata") == "GOI" else destination_city
    departure_date = context.get("departure_date")
    return_date = context.get("return_date")
    checkout_date = context.get("checkout_date") or return_date
    result = collect_free_travel_context(
        origin=origin_city,
        destination=destination_city,
        departure_date=departure_date,
        travelers=context.get("travelers", 1),
        origin_iata=context.get("origin_iata"),
        destination_iata=context.get("destination_iata"),
        return_date=return_date,
        trip_days=context.get("days"),
    )
    if origin_city and destination_city and departure_date:
        result["busplease_buses"] = search_buses(
            origin_city, transport_destination_city, departure_date
        )
        if checkout_date:
            result["busplease_return_buses"] = search_buses(
                transport_destination_city, origin_city, checkout_date
            )
    else:
        result["busplease_buses"] = {
            "status": "not_requested",
            "provider": "BusPlease",
            "reason": "Recognized origin city, destination city and departure date are required.",
        }
    return {"live_provider_context": result}

def accommodation_agent(state: TravelState):
    """Produce hotel-card data only from exact-date structured provider offers."""
    return {"accommodation_results": _hotel_cards_from_provider_context(state.get("live_provider_context", {}))}


def transport_agent(state: TravelState):
    """Collect route-specific flight, bus and train provider results without web-search dumps."""
    provider = state.get("live_provider_context", {})
    return {
        "transport_results": {
            "flight_fares": state.get("flight_results"),
            "outbound_buses": provider.get("busplease_buses"),
            "return_buses": provider.get("busplease_return_buses"),
            "outbound_trains": provider.get("indian_trains"),
            "return_trains": provider.get("indian_return_trains"),
        }
    }


def food_agent(state: TravelState):
    """Select only provider-resolved restaurant and cafe cards."""
    places = _place_cards_from_provider_context(state.get("live_provider_context", {}))
    return {"food_results": [place for place in places if place.get("category") in {"restaurant", "cafe"}]}


def sightseeing_agent(state: TravelState):
    """Select only provider-resolved attraction and tour cards."""
    places = _place_cards_from_provider_context(state.get("live_provider_context", {}))
    return {"sightseeing_results": [place for place in places if place.get("category") in {"attraction", "activity"}]}


def budget_agent(state: TravelState):
    context = state.get("request_context", {})
    currency = context.get("budget_currency") or "INR"
    budget = context.get("budget_amount")
    summary = summarize_budget(
        items=[],
        travelers=context.get("travelers", 1),
        currency=currency,
        total_budget=budget,
    )
    envelope = planning_envelopes(budget, currency) if budget is not None else {}
    envelope_text = (
        " Planning envelopes (targets only, NOT provider quotes): "
        + "; ".join(f"{label}: {currency} {amount:,.0f}" for label, amount in envelope.items())
        + ". Revise these targets when verified fares and stay prices arrive."
        if envelope else ""
    )
    return {
        "budget_results": (
            f"User-stated total group budget: {budget} {currency}." if budget is not None else "No total budget supplied."
        ) + f" Travelers: {context.get('travelers', 1)}. "
          + "No provider-verified cost lines are available yet; do not calculate a remaining balance. "
          + "Missing cost categories: " + ", ".join(summary.missing_categories) + "."
          + envelope_text,
        "budget_summary": {
            "total_budget": budget,
            "currency": currency,
            "travelers": context.get("travelers", 1),
            "envelopes": envelope,
            "verified_group_total": summary.group_total,
            "remaining": summary.remaining,
            "complete": summary.complete,
            "missing_categories": summary.missing_categories,
        },
    }


def budget_reconcile_agent(state: TravelState):
    """Reconcile provider-backed hotel and bus costs after all research agents finish."""
    context = state.get("request_context", {})
    provider = state.get("live_provider_context", {})
    summary = reconcile_provider_costs(
        provider,
        travelers=context.get("travelers", 1),
        currency=context.get("budget_currency") or "INR",
        total_budget=context.get("budget_amount"),
        flight_results=state.get("flight_results"),
    )
    lines = [
        f"User-stated group budget: {summary.currency} {context.get('budget_amount'):,.2f}." if isinstance(context.get("budget_amount"), (int, float)) else "No total group budget supplied.",
        f"Provider-backed subtotal: {summary.currency} {summary.group_total:,.2f}." if summary.group_total is not None else "No comparable numeric provider costs were returned.",
        f"Provider-backed per-person subtotal: {summary.currency} {summary.per_person:,.2f}." if summary.per_person is not None else "Per-person subtotal unavailable.",
    ]
    if summary.items:
        lines.append("Sourced cost lines:")
        for item in summary.items:
            group_amount = item.amount
            if item.scope == "per_person":
                group_amount = item.amount * context.get("travelers", 1)
            lines.append(f"- {item.category}: {item.description}; {item.currency} {item.amount:,.2f} ({item.scope}; group contribution {group_amount:,.2f}; {item.evidence}). Source: {item.source_url or 'provider result without a direct URL'}.")
    food_payload = provider.get("indiarestros_restaurants") or {}
    food_references = []
    for place in food_payload.get("places") or []:
        if not isinstance(place, dict):
            continue
        name = place.get("name") or "Restaurant"
        if place.get("cost_for_two") is not None:
            food_references.append(f"- {name}: provider-listed cost for two INR {place.get('cost_for_two')} (not a full-trip food total).")
        for dish in (place.get("menu_items") or [])[:3]:
            if isinstance(dish, dict) and isinstance(dish.get("price"), (int, float)):
                food_references.append(f"- {name} — {dish.get('name')}: INR {dish.get('price')} (published menu item; date {dish.get('menu_date') or 'not returned'}).")
    if food_references:
        lines.append("Food price references (not added to the trip subtotal):")
        lines.extend(food_references[:12])
    activity_payload = provider.get("bookingcom_attractions") or {}
    ticket_references = []
    for activity in activity_payload.get("places") or []:
        if not isinstance(activity, dict) or activity.get("price") is None:
            continue
        ticket_references.append(
            f"- {activity.get('name')}: {activity.get('currency') or 'provider currency'} {activity.get('price')} (listed ticket price; date/slot availability not confirmed; not added to trip subtotal)."
        )
    if ticket_references:
        lines.append("Activity ticket price references (not added to the trip subtotal):")
        lines.extend(ticket_references[:8])
    lines.append("Missing required categories: " + (", ".join(summary.missing_categories) if summary.missing_categories else "none") + ".")
    if summary.complete and summary.remaining is not None:
        lines.append(f"Remaining after all required sourced costs: {summary.currency} {summary.remaining:,.2f}.")
    else:
        lines.append("Remaining budget is not calculated because one or more required categories lack comparable numeric provider costs.")
    return {
        "budget_results": "\\n".join(lines),
        "budget_summary": {
            "total_budget": context.get("budget_amount"),
            "currency": summary.currency,
            "travelers": context.get("travelers", 1),
            "envelopes": planning_envelopes(context.get("budget_amount"), summary.currency) if isinstance(context.get("budget_amount"), (int, float)) and context.get("budget_amount") > 0 else {},
            "verified_group_total": summary.group_total,
            "verified_per_person": summary.per_person,
            "remaining": summary.remaining,
            "complete": summary.complete,
            "missing_categories": summary.missing_categories,
            "items": [item.model_dump() for item in summary.items],
        },
    }


def _writer_safe_card(card: dict) -> dict:
    """Recursively keep factual display fields while excluding links, photos and internal metadata."""
    hidden = {
        "image_url", "booking_url", "website", "source_url", "directions_url",
        "url", "link", "photo", "photo_url", "photo_urls", "photos", "photos_sample",
        "images", "thumbnail", "thumbnail_url", "provider_photo_url",
        "route_geometry", "latitude", "longitude", "lat", "lng", "lon",
        "provider", "source", "photo_provider", "source_fetched_at", "cached", "confidence",
    }

    def clean(value):
        if isinstance(value, dict):
            return {
                key: clean(item) for key, item in value.items()
                if key not in hidden and item not in (None, "", [], {})
            }
        if isinstance(value, list):
            return [clean(item) for item in value if item not in (None, "", [], {})]
        return value

    return clean(card)


def _writer_safe_nested(value: object):
    """Allow only display-safe nested transport fields; never pass raw URLs or provider objects."""
    if isinstance(value, dict):
        allowed = {
            "name", "display_name", "airport", "station", "city", "iata", "code",
            "origin", "destination", "from", "to", "airline", "airlines", "carrier",
            "operated_by", "flight_number", "departure_date", "arrival_date",
            "departure", "arrival", "time", "scheduled", "local", "departure_time",
            "arrival_time", "duration", "duration_minutes", "stops", "legs", "segments",
            "outbound", "return", "itinerary", "offers", "booking_sites", "price_formatted",
            "quote_time", "quote_age_minutes", "amount", "value", "currency", "formatted",
            "text", "terminal",
        }
        return {
            key: _writer_safe_nested(item) for key, item in value.items()
            if key in allowed and item not in (None, "", [], {})
        }
    if isinstance(value, list):
        return [_writer_safe_nested(item) for item in value if item not in (None, "", [], {})]
    return value


def _writer_safe_transport(payload: object, item_keys: tuple[str, ...]) -> dict:
    """Project provider transport payloads onto a small set of user-facing fields."""
    if not isinstance(payload, dict):
        return {}
    result = {
        key: payload[key] for key in (
            "origin", "destination", "departure_date",
            "return_date", "journey_date", "currency", "complete", "cached", "fetched_at",
        ) if payload.get(key) not in (None, "", [], {})
    }
    fields = (
        "name", "airline", "flight_number", "operator", "bus_type", "train_name",
        "train_number", "departure", "arrival", "departure_time", "arrival_time",
        "duration", "price", "fare", "currency", "seats_left",
        "from", "to", "origin", "destination", "departure_station", "arrival_station",
        "legs", "segments", "outbound", "return", "itinerary", "offers",
        "price_formatted", "quote_time", "quote_age_minutes",
    )
    for key in item_keys:
        rows = payload.get(key)
        if not isinstance(rows, list):
            continue
        result[key] = [
            {field: _writer_safe_nested(row[field]) for field in fields
             if row.get(field) not in (None, "", [], {})}
            for row in rows[:6] if isinstance(row, dict)
        ]
    return result


def _writer_source_names(provider_context: dict, flight_results: object) -> list[str]:
    """Expose familiar source names, never API gateway/internal provider labels, to the writer."""
    sources = set()
    if isinstance(flight_results, dict) and flight_results.get("status") == "public_fare_results":
        sources.add("Skyscanner")
    for key, label in (
        ("public_hotel_offers", "Skyscanner"),
        ("bookingcom_hotels", "Booking.com"),
        ("bookingcom_attractions", "Booking.com"),
        ("busplease_buses", "BusPlease"),
        ("busplease_return_buses", "BusPlease"),
        ("indian_trains", "Indian Railways"),
        ("indian_return_trains", "Indian Railways"),
        ("weather", "Open-Meteo"),
        ("road_route", "OpenStreetMap routing"),
        ("indiarestros_restaurants", "IndiaRestros"),
        ("indiarestros_dishes", "IndiaRestros"),
        ("attractions", "Google Maps"),
        ("restaurants", "Google Maps"),
        ("cafes", "Google Maps"),
    ):
        payload = provider_context.get(key)
        if isinstance(payload, dict) and payload.get("status") not in {"not_requested", "not_configured", "provider_error"}:
            if payload.get("status") not in (None, "", "no_fares_found", "no_hotels_found", "no_places_found", "no_dishes_found"):
                sources.add(label)
    return sorted(sources)


def final_agent(state: TravelState):
    """Synthesize a clean report from compact, structured evidence; never stream partial model output."""
    context = state.get("request_context", {})
    provider = state.get("live_provider_context", {})
    hotel_cards = _hotel_cards_from_provider_context(provider)
    place_cards = _place_cards_from_provider_context(provider)
    evidence = {
        "request": {
            key: context.get(key) for key in (
                "origin_city", "destination_city", "departure_date", "return_date",
                "checkout_date", "days", "nights", "travelers", "budget_amount",
                "budget_currency", "duration_warning",
            ) if context.get(key) is not None
        },
        "flight_fares": _writer_safe_transport(state.get("flight_results"), ("flights", "itineraries")),
        "buses_outbound": _writer_safe_transport(provider.get("busplease_buses"), ("buses",)),
        "buses_return": _writer_safe_transport(provider.get("busplease_return_buses"), ("buses",)),
        "trains_outbound": _writer_safe_transport(provider.get("indian_trains"), ("trains",)),
        "trains_return": _writer_safe_transport(provider.get("indian_return_trains"), ("trains",)),
        "hotels": [_writer_safe_card(card) for card in (state.get("accommodation_results") or hotel_cards)[:6]],
        "places": [_writer_safe_card(card) for card in (
            (state.get("sightseeing_results") or []) + (state.get("food_results") or [])
        )[:18]],
        "weather": _writer_safe_transport(provider.get("weather"), ("daily", "forecast")),
        "road_route": _writer_safe_transport(provider.get("road_route"), ("routes",)),
        "sources": _writer_source_names(provider, state.get("flight_results")),
        "budget": {
            key: (state.get("budget_summary") or {}).get(key)
            for key in ("total_budget", "currency", "travelers", "verified_group_total",
                        "verified_per_person", "remaining", "complete")
            if (state.get("budget_summary") or {}).get(key) not in (None, "", [], {})
        } | {
            "items": [
                {field: item.get(field) for field in ("category", "description", "amount", "currency", "scope", "evidence")
                 if item.get(field) not in (None, "", [], {})}
                for item in (state.get("budget_summary") or {}).get("items", [])
                if isinstance(item, dict) and item.get("amount") is not None
                and item.get("evidence") != "unknown"
            ]
        },
    }
    prompt = f"""
Create the final travel plan for this exact request. The evidence object is the ONLY factual source.
EVIDENCE:
{compact_writer_input(evidence, 8500)}

OUTPUT CONTRACT:
- Begin with the exact title "# {context.get('origin_city')} → {context.get('destination_city')}".
- Use these sections in this order:
  ## 1. Trip Overview
  ## 2. Destination Photo Gallery
  ## 3. Outbound and Return Transport
  ## 4. Hotel Options
  ## 5. Sightseeing
  ## 6. Restaurants and Cafes
  ## 7. Interactive Map
  ## 8. Day-wise Itinerary
  ## 9. Local Transport
  ## 10. Complete Group Budget
  ## 11. Sources and Verification
- State dates, inclusive calendar days, nights, traveller count and the user-provided budget accurately.
- Write a useful dated itinerary for every calendar day. Use only named attractions and restaurants in the evidence. Where evidence has no named stop, use practical time blocks such as arrival, check-in, rest, meal break and transfer buffer; do not invent venues.
- Mention only transport options actually present in the structured evidence. Separate outbound from return. For a round-trip flight itinerary, its first leg is outbound and its second leg is return; never split one round-trip fare into invented per-leg prices. Include provider-returned booking-site names and quote age/time where present. A flight result is a fare search, not a confirmed booking. Train schedules are not seat availability. Bus fares/seats are provider listings that can change.
- Mention only hotels present in the evidence. Do not call a listing an available room unless the evidence explicitly says so. Exact-date totals must not be confused with per-night prices.
- Mention only places present in the evidence. Ratings, opening hours, ticket prices, restaurant prices and distances must be copied exactly from matching evidence fields.
- Use provider-backed numeric prices only. Do not create estimates, allocations, averages, totals or remaining budget from missing categories. Show the user-provided group budget and per-person budget if supplied. If provider costs are partial, label their sum "partial provider-backed subtotal" and never present it as the full trip cost. Show a remaining balance only when the budget evidence marks it complete.
- Do not output raw URLs, raw JSON, code blocks, API payloads, citation counters, source dumps, model names, API gateway labels, diagnostics, "not available", "not provided", "not verified", "unknown", or generic fallback disclaimers. Missing fields must simply be omitted.
- In Sources and Verification, use only the human-readable names in evidence.sources. Never expose internal API gateway names or raw provider keys.
- Do not output Markdown image embeds or HTML image tags. The client renders the exact provider photo on the matching structured hotel/place card.
- Do not claim that the map, a photo, a booking or a ticket exists unless the structured evidence supports it. The client renders provider-backed cards, photos and map pins separately.
- Keep the language polished, concise and specific. No generic filler, no duplicated facts, no extra sections and no text outside the report.
"""
    try:
        writer_messages = [
            SystemMessage(content=(
                "You are a precise travel report writer. Follow the output contract exactly. "
                "Never invent facts, never expose raw tool data, and never output missing-data placeholders."
            )),
            HumanMessage(content=prompt),
        ]
        response, writer_fallback, writer_attempts = _invoke_writer(writer_messages)
        answer = extract_writer_text(response.content)
        if not answer or answer.lstrip().startswith(("{", "```json")):
            raise ValueError("Writer returned an empty or raw-data response.")
        expected_title = f"# {context.get('origin_city')} → {context.get('destination_city')}"
        lines = answer.splitlines()
        if lines and lines[0].startswith("# "):
            lines[0] = expected_title
        else:
            lines.insert(0, expected_title)
        answer = "\n".join(lines).strip()
    except Exception:
        answer = build_research_fallback(state)
        response = AIMessage(content=answer)
        writer_fallback = True
        writer_attempts = 0
    raw_usage = getattr(response, "usage_metadata", None)
    if not raw_usage:
        raw_usage = (getattr(response, "response_metadata", {}) or {}).get("token_usage")
    return {
        "final_answer": answer,
        "messages": [AIMessage(content=answer)],
        "llm_calls": state.get("llm_calls", 0) + writer_attempts,
        "llm_usage": normalize_llm_usage(raw_usage) or {},
        "writer_fallback": writer_fallback,
        "agent_statuses": {"final_agent": {"status": "degraded" if writer_fallback else "success"}},
    }


def verification_agent(state: TravelState):
    context = state.get("request_context", {})
    user_budget_evidence = ""
    if isinstance(context.get("budget_amount"), (int, float)):
        user_budget_evidence = (
            f"{context.get('budget_currency') or 'INR'} {context['budget_amount']:,.0f}"
        )
    # Only structured provider records and the user's own budget can verify live prices.
    # Unstructured Tavily snippets are research leads, never proof of a quote or route.
    evidence = evidence_to_text(
        state.get("flight_results", ""),
        state.get("live_provider_context", {}),
        state.get("budget_results", ""),
        user_budget_evidence,
    )
    final_answer = state.get("final_answer", "")
    price_warnings = find_unsupported_prices(final_answer, evidence)
    route_warnings = find_unsupported_route_claims(
        final_answer, "", state.get("live_provider_context", {}),
    )
    warnings = price_warnings + [f"Unsupported distance/time claim: {item}" for item in route_warnings]
    if warnings:
        # Remove the affected sentence/line instead of showing a warning or retaining an unsupported claim.
        for warning in warnings:
            marker = warning.split(": ", 1)[-1].casefold()
            final_answer = "\n".join(
                line for line in final_answer.splitlines()
                if marker not in line.casefold()
            )

    # Keep the report clean even when the synthesis model emits raw payloads or placeholders.
    final_answer = sanitize_report_text(final_answer)
    required_sections = [
        f"## {number}. {heading}" for number, heading in [
            (1, "Trip Overview"), (2, "Destination Photo Gallery"),
            (3, "Outbound and Return Transport"), (4, "Hotel Options"),
            (5, "Sightseeing"), (6, "Restaurants and Cafes"),
            (7, "Interactive Map"), (8, "Day-wise Itinerary"),
            (9, "Local Transport"), (10, "Complete Group Budget"),
            (11, "Sources and Verification"),
        ]
    ]
    if not all(section in final_answer for section in required_sections):
        final_answer = sanitize_report_text(build_research_fallback(state))
    expected_title = f"# {context.get('origin_city')} → {context.get('destination_city')}"
    lines = final_answer.splitlines()
    if lines and lines[0].startswith("# "):
        lines[0] = expected_title
    else:
        lines.insert(0, expected_title)
    final_answer = "\n".join(lines).strip()
    return {"verification_warnings": warnings, "final_answer": final_answer}

workflow = StateGraph(TravelState)
workflow.add_node("request_analyzer", request_analyzer)
# Independent research workers run concurrently with bounded retries and deadlines.
workflow.add_node("flight_agent", safe_agent_node(
    "flight_agent", flight_agent, "flight_results", timeout_seconds=25, max_attempts=2,
    fallback="[Flight research unavailable; no fare or seat availability verified.]",
))
workflow.add_node("free_provider_agent", safe_agent_node(
    "free_provider_agent", free_provider_agent, "live_provider_context", timeout_seconds=120, max_attempts=1,
    fallback={"status": "provider_error"},
))
workflow.add_node("accommodation_agent", accommodation_agent)
workflow.add_node("transport_agent", transport_agent)
workflow.add_node("food_agent", food_agent)
workflow.add_node("sightseeing_agent", sightseeing_agent)
workflow.add_node("budget_agent", safe_agent_node(
    "budget_agent", budget_agent, "budget_results", timeout_seconds=5, max_attempts=1,
    fallback="Budget validation unavailable; do not calculate a total or remaining balance.",
))
# The final writer returns a complete response; the stream emits it only after verification.
workflow.add_node("budget_reconcile_agent", budget_reconcile_agent)
workflow.add_node("final_agent", final_agent)
workflow.add_node("verification_agent", verification_agent)
workflow.add_edge(START, "request_analyzer")
# Provider calls run in parallel first. Deterministic specialist agents then
# normalize only those structured results; Tavily search snippets are not treated as live inventory.
for specialist in ["flight_agent", "free_provider_agent", "budget_agent"]:
    workflow.add_edge("request_analyzer", specialist)
for specialist in ["accommodation_agent", "transport_agent", "food_agent", "sightseeing_agent"]:
    workflow.add_edge(["flight_agent", "free_provider_agent", "budget_agent"], specialist)
workflow.add_edge(
    ["accommodation_agent", "transport_agent", "food_agent", "sightseeing_agent"],
    "budget_reconcile_agent",
)
workflow.add_edge("budget_reconcile_agent", "final_agent")
workflow.add_edge("final_agent", "verification_agent")
workflow.add_edge("verification_agent", END)

DATABASE_URL = os.getenv("DATABASE_URL")
if not DATABASE_URL:
    raise ValueError("DATABASE_URL is missing. Add your PostgreSQL connection string to .env.")
_conn = psycopg.connect(DATABASE_URL, autocommit=True, row_factory=dict_row)
checkpointer = PostgresSaver(_conn)
checkpointer.setup()
travel_graph = workflow.compile(checkpointer=checkpointer)

def _initial_state(user_input: str):
    return {
        "messages": [HumanMessage(content=user_input)],
        "user_query": user_input,
        "request_context": {},
        "flight_results": "",
        "accommodation_results": "",
        "transport_results": "",
        "food_results": "",
        "sightseeing_results": "",
        "budget_results": "",
        "live_provider_context": {},
        "final_answer": "",
        "verification_warnings": [],
        "llm_calls": 0,
        "agent_statuses": {},
    }

def run_travel_agent(user_input: str, thread_id: str | None = None):
    started_at = time.perf_counter()
    user_input = user_input.strip()
    if not user_input:
        raise ValueError("Travel request cannot be empty.")
    thread_id = thread_id or f"user_{uuid.uuid4().hex}"
    context = request_analyzer(_initial_state(user_input))["request_context"]
    if context.get("preflight_question"):
        return {
            "thread_id": thread_id, "answer": context["preflight_question"],
            "metrics": {"latency_ms": round((time.perf_counter() - started_at) * 1000, 1)},
            "hotel_results": "", "transport_results": "", "food_results": "",
            "sightseeing_results": "", "budget_results": "", "live_provider_context": {},
            "verification_warnings": [], "llm_calls": 0, "agent_statuses": {},
        }
    config = {"configurable": {"thread_id": thread_id}}
    result = travel_graph.invoke(_initial_state(user_input), config=config)
    provider_usage = summarize_provider_usage(result.get("live_provider_context", {}))
    metrics = {
        **provider_usage,
        "latency_ms": round((time.perf_counter() - started_at) * 1000, 1),
        "llm_calls": result.get("llm_calls", 0),
        "llm_usage": result.get("llm_usage") or None,
        "estimated_llm_cost_usd": None,
        "cost_note": "The model gateway does not expose a verified per-request price; token usage is reported only when returned by the provider.",
    }
    return {
        "thread_id": thread_id,
        "metrics": metrics,
        "answer": result.get("final_answer", ""),
        "flight_results": result.get("flight_results", ""),
        "hotel_results": result.get("accommodation_results", ""),
        "transport_results": result.get("transport_results", ""),
        "food_results": result.get("food_results", ""),
        "sightseeing_results": result.get("sightseeing_results", ""),
        "budget_results": result.get("budget_results", ""),
        "live_provider_context": result.get("live_provider_context", {}),
        "verification_warnings": result.get("verification_warnings", []),
        "llm_calls": result.get("llm_calls", 0),
        "agent_statuses": result.get("agent_statuses", {}),
    }


def _friendly_hotel_source(value: object, default: str = "Skyscanner") -> str:
    text = str(value or "").casefold()
    for key, label in (
        ("booking.com", "Booking.com"), ("bookingcom", "Booking.com"),
        ("agoda", "Agoda"), ("expedia", "Expedia"), ("hotels.com", "Hotels.com"),
        ("trip.com", "Trip.com"), ("skyscanner", "Skyscanner"),
    ):
        if key in text:
            return label
    return default


def _hotel_cards_from_provider_context(provider_context: dict) -> list[dict]:
    """Normalize exact-date Booking.com rates and Skyscanner hotel offers into visual cards."""
    cards: list[dict] = []
    seen_names: set[str] = set()

    booking_payload = provider_context.get("bookingcom_hotels") or {}
    if booking_payload.get("status") == "hotel_results":
        for hotel in (booking_payload.get("hotels") or [])[:4]:
            if not isinstance(hotel, dict):
                continue
            name = hotel.get("name") or hotel.get("title")
            if not isinstance(name, str) or not name.strip():
                continue
            status = str(hotel.get("room_rate_status") or "").casefold()
            if status in {"sold_out", "unavailable", "not_available", "no_availability"}:
                continue
            offer = hotel.get("best_room_offer") or {}
            amount = offer.get("price")
            currency = offer.get("currency") or booking_payload.get("currency", "INR")
            price = f"{currency} {amount:,.2f}" if isinstance(amount, (int, float)) else None
            price_label = "Total stay (taxes included)" if isinstance(amount, (int, float)) and offer.get("tax_inclusive") is True else "Total stay price"
            tax_inclusive = offer.get("tax_inclusive") is True
            rating_value = hotel.get("review_score")
            rating = f"Rating {rating_value}/10" if rating_value is not None else None
            reviews = hotel.get("review_count")
            if rating and reviews:
                rating += f" · {reviews} reviews"
            latitude = hotel.get("latitude")
            longitude = hotel.get("longitude")
            try:
                latitude, longitude = float(latitude), float(longitude)
                if not (-90 <= latitude <= 90 and -180 <= longitude <= 180):
                    latitude = longitude = None
            except (TypeError, ValueError):
                latitude = longitude = None
            status = hotel.get("room_rate_status") or "rate_not_confirmed"
            cards.append({
                "name": name.strip(),
                "image_url": next((value for value in (
                    hotel.get("image"), hotel.get("image_url"), hotel.get("photo_url"),
                    hotel.get("thumbnail_url"), hotel.get("thumbnail")
                ) if isinstance(value, str) and value.startswith(("https://", "http://"))), None),
                "booking_url": next((value for value in (
                    hotel.get("url"), hotel.get("booking_url"), hotel.get("deep_link"),
                    hotel.get("hotel_url"), hotel.get("link")
                ) if isinstance(value, str) and value.startswith(("https://", "http://"))), None),
                "price": price, "price_label": price_label,
                "price_with_taxes": amount if tax_inclusive else None,
                "tax_status": "tax_inclusive" if tax_inclusive else ("tax_excluded" if offer.get("excluded_charges") else "tax_status_not_returned"),
                "currency": currency,
                "rating": rating,
                "area": hotel.get("neighborhood") or hotel.get("district") or hotel.get("address"),
                "latitude": latitude,
                "longitude": longitude,
                "check_in": booking_payload.get("check_in"),
                "check_out": booking_payload.get("check_out"),
                "booking_provider": "Booking.com",
                "provider": "Booking.com via API.SH",
                "room_rate_status": status or "rate_not_confirmed",
                "room_name": offer.get("room_name"),
                "cancellation_type": offer.get("cancellation_type"),
                "free_cancellation": offer.get("free_cancellation"),
                "meal_plan": offer.get("meal_plan"),
                "source_fetched_at": hotel.get("room_rate_retrieved_at") or booking_payload.get("source_fetched_at"),
                "cached": booking_payload.get("cached"),
            })
            if isinstance(amount, (int, float)) and tax_inclusive:
                seen_names.add(name.casefold().strip())

    payload = provider_context.get("public_hotel_offers") or {}
    if payload.get("status") == "public_hotel_results":
        for hotel in payload.get("hotels") or []:
            if not isinstance(hotel, dict):
                continue
            name = hotel.get("name") or hotel.get("hotel_name") or hotel.get("title") or hotel.get("property_name")
            if not isinstance(name, str) or not name.strip() or name.casefold().strip() in seen_names:
                continue
            images = hotel.get("images") or hotel.get("photos") or []
            image_url = hotel.get("image_url") or hotel.get("photo_url") or hotel.get("thumbnail_url") or hotel.get("image") or hotel.get("photo") or hotel.get("thumbnail")
            if not image_url and isinstance(images, list) and images:
                first = images[0]
                image_url = first if isinstance(first, str) else (
                    first.get("photo_url_large") or first.get("photo_url") or first.get("url") or first.get("image_url")
                    if isinstance(first, dict) else None
                )
            offers = hotel.get("offers") or []
            offer_url = next((offer.get("url") for offer in offers if isinstance(offer, dict) and isinstance(offer.get("url"), str) and offer.get("url").startswith(("https://", "http://"))), None) if isinstance(offers, list) else None
            booking_url = offer_url or hotel.get("booking_url") or hotel.get("deep_link") or hotel.get("hotel_url") or hotel.get("url") or hotel.get("link")
            if not isinstance(image_url, str) or not image_url.startswith(("https://", "http://")):
                image_url = None
            if not isinstance(booking_url, str) or not booking_url.startswith(("https://", "http://")):
                booking_url = None
            if hotel.get("price_with_taxes") is not None:
                amount, price_label = hotel.get("price_with_taxes"), "Total stay"
            elif hotel.get("total_price") is not None:
                amount, price_label = hotel.get("total_price"), "Total stay"
            elif hotel.get("price_type") == "total" and hotel.get("price") is not None:
                amount, price_label = hotel.get("price"), "Total stay"
            elif hotel.get("price_per_night") is not None:
                amount, price_label = hotel.get("price_per_night"), "Per night"
            elif hotel.get("price") is not None:
                amount, price_label = hotel.get("price"), "Displayed price"
            else:
                amount, price_label = hotel.get("lowest_price"), "Displayed price"
            price = f"{payload.get('currency', 'INR')} {amount}" if amount is not None else None
            rating_value = hotel.get("rating") or hotel.get("stars")
            rating = f"Rating {rating_value}" if rating_value is not None else None
            reviews = hotel.get("reviews") or hotel.get("review_count")
            if rating and reviews:
                rating += f" · {reviews} reviews"
            gps = hotel.get("gps_coordinates") or hotel.get("coordinates") or hotel.get("location") or {}
            if isinstance(gps, dict):
                latitude = gps.get("latitude", gps.get("lat"))
                longitude = gps.get("longitude", gps.get("lng", gps.get("lon")))
            else:
                latitude = hotel.get("latitude", hotel.get("lat"))
                longitude = hotel.get("longitude", hotel.get("lng", hotel.get("lon")))
            try:
                latitude, longitude = float(latitude), float(longitude)
                if not (-90 <= latitude <= 90 and -180 <= longitude <= 180):
                    latitude = longitude = None
            except (TypeError, ValueError):
                latitude = longitude = None
            cards.append({
                "name": name.strip(), "image_url": image_url, "booking_url": booking_url,
                "price": price, "price_label": price_label,
                "price_with_taxes": hotel.get("price_with_taxes"),
                "tax_status": "tax_inclusive" if hotel.get("price_with_taxes") is not None else "tax_status_not_returned",
                "currency": payload.get("currency", "INR"), "rating": rating,
                "area": hotel.get("area") or hotel.get("address") or hotel.get("location") or hotel.get("neighborhood"),
                "latitude": latitude, "longitude": longitude,
                "check_in": payload.get("check_in"), "check_out": payload.get("check_out"),
                "source_fetched_at": hotel.get("retrieved_at") or payload.get("source_fetched_at"),
                "cached": payload.get("cached"),
                "booking_provider": _friendly_hotel_source(
                    next((offer.get("site") for offer in offers if isinstance(offer, dict) and offer.get("url") == booking_url), None)
                    if isinstance(offers, list) else None
                ),
                "provider": payload.get("provider") or "API.SH Skyscanner",
                "room_rate_status": "public_displayed_offer",
            })
            seen_names.add(name.casefold().strip())
            if len(cards) >= 12:
                break
    return cards


def _place_cards_from_provider_context(provider_context: dict) -> list[dict]:
    """Normalize only provider-returned Google Maps places; never invent coordinates or photos."""
    cards: list[dict] = []
    seen_places: dict[str, dict] = {}
    for category in ("attractions", "cafes", "restaurants", "indiarestros_restaurants", "bookingcom_attractions", "airports", "railway_stations"):
        payload = provider_context.get(category) or {}
        if payload.get("status") != "place_results":
            continue
        for place in payload.get("places") or []:
            if not isinstance(place, dict):
                continue
            name = place.get("name") or place.get("title") or place.get("business_name")
            if not name:
                continue
            place_category = ("restaurant" if category == "indiarestros_restaurants" else "activity" if category == "bookingcom_attractions" else (category[:-1] if category.endswith("s") else category))
            address = place.get("address") or place.get("full_address") or place.get("formatted_address") or place.get("vicinity")
            place_key = "|".join((
                place_category,
                " ".join(str(name).casefold().split()),
                " ".join(str(address or "").casefold().split()),
            ))
            gps = place.get("gps_coordinates") or place.get("coordinates") or place.get("location") or {}
            if isinstance(gps, dict):
                lat = gps.get("latitude", gps.get("lat")) or place.get("latitude", place.get("lat"))
                lon = gps.get("longitude", gps.get("lng", gps.get("lon"))) or place.get("longitude", place.get("lng", place.get("lon")))
            elif isinstance(gps, (list, tuple)) and len(gps) >= 2:
                lat, lon = gps[0], gps[1]
            else:
                lat = place.get("latitude", place.get("lat"))
                lon = place.get("longitude", place.get("lng", place.get("lon")))
            try:
                lat, lon = float(lat), float(lon)
                if not (-90 <= lat <= 90 and -180 <= lon <= 180):
                    lat = lon = None
            except (TypeError, ValueError):
                lat = lon = None
            photos = place.get("photos") or place.get("images") or place.get("photos_sample") or []
            photo = (
                place.get("provider_photo_url") or place.get("photo_url") or place.get("image_url") or place.get("thumbnail")
                or place.get("thumbnail_url") or place.get("image") or place.get("image_url")
            )
            if not photo and isinstance(photos, list) and photos:
                first = photos[0]
                photo = first if isinstance(first, str) else (
                    first.get("photo_url_large") or first.get("photo_url") or first.get("url") or first.get("image_url")
                    if isinstance(first, dict) else None
                )
            if not isinstance(photo, str) or not photo.startswith(("https://", "http://")):
                photo = None
            rating = place.get("rating") or place.get("stars")
            reviews = place.get("reviews") or place.get("review_count") or place.get("user_ratings_total")
            website = place.get("website") or place.get("url") or place.get("place_url")
            if not isinstance(website, str) or not website.startswith(("https://", "http://")):
                website = None
            directions = ("https://www.google.com/maps/dir/?api=1&destination=" +
                          quote(str(lat) + "," + str(lon)) if lat is not None else
                          "https://www.google.com/maps/search/?api=1&query=" + quote(str(name) + " " + str(payload.get("destination") or "")))
            card = {
                "name": str(name), "category": place_category,
                "address": address, "latitude": lat, "longitude": lon, "image_url": photo,
                "rating": rating, "reviews": reviews, "website": website,
                "open_status": place.get("open_status") or place.get("opening_status"),
                "hours": place.get("hours") or place.get("working_hours"),
                "price_level": place.get("price_level"),
                "directions_url": directions, "source": payload.get("provider") or "API.SH Google Maps",
                "route_from_reference": place.get("route_from_reference"),
                "route_geometry": place.get("route_geometry"),
                "route_geometry_provider": place.get("route_geometry_provider"),
                "route_geometry_distance_km": place.get("route_geometry_distance_km"),
                "route_geometry_duration_minutes": place.get("route_geometry_duration_minutes"),
                "route_geometry_origin": place.get("route_geometry_origin"),
                "photo_provider": place.get("photo_provider") or payload.get("provider"),
                "menu_items": place.get("menu_items") or [], "cost_for_two": place.get("cost_for_two"),
                "cuisine": place.get("cuisine"), "source_url": place.get("url"),
                "menu_updated": place.get("menu_updated") or place.get("updated"), "confidence": place.get("confidence"),
                "ticket_price": place.get("price"), "ticket_currency": place.get("currency"),
                "activity_duration": place.get("duration"), "free_cancellation": place.get("free_cancellation"),
                "activity_labels": place.get("labels") or [],
                "cached": payload.get("cached"), "source_fetched_at": payload.get("source_fetched_at"),
            }
            existing = seen_places.get(place_key)
            if existing is not None:
                # Merge richer fields from another provider record for the same named place.
                for field, value in card.items():
                    if existing.get(field) in (None, "", [], {}) and value not in (None, "", [], {}):
                        existing[field] = value
                continue
            seen_places[place_key] = card
            cards.append(card)
            if len(cards) >= 24:
                return cards
    return cards


def _flight_cards_from_results(payload: object) -> list[dict]:
    """Build safe flight cards with separate legs and exact provider booking links."""
    if not isinstance(payload, dict) or payload.get("status") != "public_fare_results":
        return []
    rows = payload.get("flights") or payload.get("itineraries") or []
    cards = []

    def location(value):
        if not isinstance(value, dict):
            return {"name": str(value)} if value else {}
        name = value.get("name") or value.get("city") or value.get("iata") or value.get("code")
        code = value.get("iata") or value.get("code")
        return {"name": name, "code": code} if name else {}

    def display_time(value):
        return str(value) if isinstance(value, str) else None

    for itinerary in rows:
        if not isinstance(itinerary, dict):
            continue
        legs = []
        for index, leg in enumerate(itinerary.get("legs") or []):
            if not isinstance(leg, dict):
                continue
            origin = location(leg.get("origin"))
            destination = location(leg.get("destination"))
            airlines = leg.get("airlines") or []
            airline_names = [
                item.get("name") or item.get("display_name") or item.get("code")
                for item in airlines if isinstance(item, dict)
            ]
            segments = leg.get("segments") or []
            flight_numbers = [
                str(item.get("flight_number") or item.get("flightNumber"))
                for item in segments if isinstance(item, dict)
                and (item.get("flight_number") or item.get("flightNumber"))
            ]
            legs.append({
                "direction": "Outbound" if index == 0 else "Return" if index == 1 else f"Leg {index + 1}",
                "origin": origin,
                "destination": destination,
                "departure": display_time(leg.get("departure")),
                "arrival": display_time(leg.get("arrival")),
                "duration_minutes": leg.get("duration_minutes"),
                "stops": leg.get("stops"),
                "airlines": list(dict.fromkeys(str(name) for name in airline_names if name)),
                "flight_numbers": flight_numbers[:4],
            })
        offers = []
        for offer in (itinerary.get("offers") or [])[:4]:
            if not isinstance(offer, dict):
                continue
            url = offer.get("url")
            if not isinstance(url, str) or not url.startswith("https://"):
                continue
            booking_sites = offer.get("booking_sites") or []
            offers.append({
                "booking_sites": [str(site) for site in booking_sites if site][:3] if isinstance(booking_sites, list) else [],
                "price": offer.get("price"),
                "price_formatted": offer.get("price_formatted"),
                "url": url,
                "quote_time": offer.get("quote_time"),
                "quote_age_minutes": offer.get("quote_age_minutes"),
            })
        price = itinerary.get("price")
        if price is None and offers:
            offer_prices = [offer.get("price") for offer in offers if isinstance(offer.get("price"), (int, float))]
            price = min(offer_prices) if offer_prices else None
        cards.append({
            "price": price,
            "price_formatted": itinerary.get("price_formatted"),
            "currency": payload.get("currency") or "INR",
            "adults": payload.get("adults"),
            "legs": legs,
            "offers": offers,
            "total_duration_minutes": itinerary.get("total_duration_minutes"),
            "max_stops": itinerary.get("max_stops"),
            "tags": itinerary.get("tags") or [],
            "cached": payload.get("cached"),
            "fetched_at": payload.get("fetched_at") or payload.get("retrieved_at"),
        })
        if len(cards) >= 6:
            break
    return cards


def stream_travel_agent(user_input: str, thread_id: str | None = None):
    """Yield stage updates, LLM token chunks and final usage metrics over SSE."""
    started_at = time.perf_counter()
    provider_context: dict = {}
    flight_results: object = {}
    budget_summary: dict = {}
    llm_usage: dict = {}
    llm_calls = 0
    user_input = user_input.strip()
    if not user_input:
        raise ValueError("Travel request cannot be empty.")
    thread_id = thread_id or f"user_{uuid.uuid4().hex}"
    context = request_analyzer(_initial_state(user_input))["request_context"]
    if context.get("preflight_question"):
        yield {"type": "token", "content": context["preflight_question"]}
        yield {"type": "done", "thread_id": thread_id, "needs_input": True,
               "flight_cards": [], "hotel_cards": [], "place_cards": [], "map_points": [], "road_route": {},
               "budget_summary": {}, "agent_statuses": {},
               "metrics": {"latency_ms": round((time.perf_counter() - started_at) * 1000, 1)}}
        return
    config = {"configurable": {"thread_id": thread_id}}
    yield {"type": "status", "stage": "analysis", "content": "Understanding your route, dates, group size and budget…"}
    completed = set()
    agent_statuses: dict = {}
    stage_names = {
        "flight_agent": "Flight fare research",
        "free_provider_agent": "Flight/hotel fares, trains, buses, weather, places and route APIs",
        "accommodation_agent": "Date-matched hotel options",
        "transport_agent": "Outbound and return transport options",
        "food_agent": "Provider-backed restaurants and cafes",
        "sightseeing_agent": "Provider-backed sightseeing options",
        "budget_agent": "Initial budget validation",
        "budget_reconcile_agent": "Provider-backed budget reconciliation",
    }
    provider_stage = {"flight_agent", "free_provider_agent", "budget_agent"}
    specialist_stage = {"accommodation_agent", "transport_agent", "food_agent", "sightseeing_agent"}
    reconcile_stage = {"budget_reconcile_agent"}
    for agent, label in stage_names.items():
        is_provider_stage = agent in provider_stage
        queued_message = (
            " queued until provider results are ready." if agent in specialist_stage
            else " queued until specialist results are normalized."
        )
        yield {
            "type": "status", "stage": "research", "agent": agent,
            "status": "running" if is_provider_stage else "queued",
            "content": label + (" started in parallel." if is_provider_stage else queued_message),
        }
    specialists_started = False
    reconcile_started = False
    for mode, chunk in travel_graph.stream(_initial_state(user_input), config=config, stream_mode=["updates", "custom"]):
        if mode == "custom" and isinstance(chunk, dict):
            if chunk.get("type") == "token" and chunk.get("content"):
                yield chunk
        elif mode == "updates" and isinstance(chunk, dict):
            completed.update(chunk.keys())
            for node, node_update in chunk.items():
                if node == "free_provider_agent":
                    provider_context = node_update.get("live_provider_context", {})
                if node == "flight_agent":
                    flight_results = node_update.get("flight_results", {})
                if node in {"budget_agent", "budget_reconcile_agent"}:
                    budget_summary = node_update.get("budget_summary", budget_summary)
                agent_statuses.update(node_update.get("agent_statuses") or {})
                if node == "final_agent":
                    llm_usage = node_update.get("llm_usage", {})
                    llm_calls = node_update.get("llm_calls", 0)
                if node in stage_names:
                    agent_status = agent_statuses.get(node, {})
                    outcome = agent_status.get("status", "success")
                    display_status = "success" if outcome == "success" else "partial"
                    message = (stage_names[node] + " completed.") if outcome == "success" else (
                        "Continuing with verified results for " + stage_names[node].lower() + "."
                    )
                    yield {"type": "status", "stage": "research", "agent": node,
                           "status": display_status, "content": message}
                if node == "verification_agent" and node_update.get("final_answer"):
                    # Send only the final answer after deterministic verification has removed unsupported lines.
                    yield {"type": "token", "content": node_update["final_answer"]}
            if provider_stage.issubset(completed) and not specialists_started:
                specialists_started = True
                for specialist in specialist_stage:
                    yield {
                        "type": "status", "stage": "research", "agent": specialist,
                        "status": "running", "content": stage_names[specialist] + " started from structured provider results.",
                    }
            if specialist_stage.issubset(completed) and not reconcile_started:
                reconcile_started = True
                for specialist in reconcile_stage:
                    yield {
                        "type": "status", "stage": "research", "agent": specialist,
                        "status": "running", "content": stage_names[specialist] + " started after specialist normalization.",
                    }
            required = set(stage_names)
            if required.issubset(completed):
                yield {"type": "status", "stage": "writing", "content": "Provider results normalized. Writing and verifying your trip plan…"}
    provider_usage = summarize_provider_usage(provider_context)
    yield {
        "type": "done",
        "thread_id": thread_id,
        "needs_input": False,
        "flight_cards": _flight_cards_from_results(flight_results),
        "hotel_cards": _hotel_cards_from_provider_context(provider_context),
        "place_cards": _place_cards_from_provider_context(provider_context),
        "map_points": [
            {"name": p["name"], "latitude": p["latitude"], "longitude": p["longitude"],
             "category": p.get("category", "place"), "directions_url": p.get("directions_url")}
            for p in (
                _place_cards_from_provider_context(provider_context)
                + _hotel_cards_from_provider_context(provider_context)
            )
            if p.get("latitude") is not None and p.get("longitude") is not None
        ],
        "road_route": provider_context.get("road_route", {}),
        "budget_summary": budget_summary,
        "agent_statuses": agent_statuses,
        "metrics": {
            **provider_usage,
            "latency_ms": round((time.perf_counter() - started_at) * 1000, 1),
            "llm_calls": llm_calls,
            "llm_usage": llm_usage or None,
            "estimated_llm_cost_usd": None,
            "cost_note": "Model cost is not calculated because the gateway does not expose a verified per-request price.",
        },
    }
