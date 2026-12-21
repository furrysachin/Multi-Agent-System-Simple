"""Pure normalization for provider-returned Skyscanner flight cards."""

def build_flight_cards(payload: object) -> list[dict]:
    """Build safe flight cards with separate legs and exact provider booking links."""
    if not isinstance(payload, dict) or payload.get("status") != "public_fare_results":
        return []
    if payload.get("requested_adults") not in (None, payload.get("adults")):
        return []
    rows = payload.get("flights") or payload.get("itineraries") or []
    cards = []

    def location(value):
        if not isinstance(value, dict):
            return {"name": str(value)} if value else {}
        name = value.get("name") or value.get("city") or value.get("iata") or value.get("code")
        code = value.get("iata") or value.get("code")
        return {"name": name, "code": code} if name else {}

    for itinerary in rows:
        if not isinstance(itinerary, dict):
            continue
        legs = []
        for index, leg in enumerate(itinerary.get("legs") or []):
            if not isinstance(leg, dict):
                continue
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
                "origin": location(leg.get("origin")),
                "destination": location(leg.get("destination")),
                "departure": leg.get("departure") if isinstance(leg.get("departure"), str) else None,
                "arrival": leg.get("arrival") if isinstance(leg.get("arrival"), str) else None,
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
        if not legs or (price is None and not itinerary.get("price_formatted")):
            continue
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
