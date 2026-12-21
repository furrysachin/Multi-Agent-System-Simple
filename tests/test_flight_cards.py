from travel_planner.flight_cards import build_flight_cards


def test_build_flight_cards_separates_round_trip_legs_and_named_booking_offers():
    cards = build_flight_cards({
        "status": "public_fare_results",
        "currency": "INR",
        "adults": 2,
        "cached": False,
        "fetched_at": "2026-12-21T12:00:00Z",
        "flights": [{
            "price": 8200,
            "price_formatted": "₹8,200",
            "legs": [
                {
                    "origin": {"name": "Pune", "iata": "PNQ"},
                    "destination": {"name": "Goa", "iata": "GOI"},
                    "departure": "2027-01-05T08:00:00+05:30",
                    "arrival": "2027-01-05T09:10:00+05:30",
                    "duration_minutes": 70,
                    "stops": 0,
                    "airlines": [{"name": "Air India", "code": "AI"}],
                    "segments": [{"flight_number": "AI123"}],
                },
                {
                    "origin": {"name": "Goa", "iata": "GOI"},
                    "destination": {"name": "Pune", "iata": "PNQ"},
                    "departure": "2027-01-10T18:00:00+05:30",
                    "arrival": "2027-01-10T19:10:00+05:30",
                    "duration_minutes": 70,
                    "stops": 0,
                    "airlines": [{"name": "Air India", "code": "AI"}],
                    "segments": [{"flight_number": "AI124"}],
                },
            ],
            "offers": [
                {
                    "booking_sites": ["Air India"],
                    "price": 8200,
                    "url": "https://seller.example/booking",
                    "quote_age_minutes": 12,
                },
                {"booking_sites": ["bad-id"], "url": "javascript:alert(1)"},
            ],
        }],
    })

    assert len(cards) == 1
    assert cards[0]["price"] == 8200
    assert cards[0]["adults"] == 2
    assert [leg["direction"] for leg in cards[0]["legs"]] == ["Outbound", "Return"]
    assert cards[0]["legs"][0]["origin"] == {"name": "Pune", "code": "PNQ"}
    assert cards[0]["legs"][1]["destination"] == {"name": "Pune", "code": "PNQ"}
    assert cards[0]["legs"][0]["flight_numbers"] == ["AI123"]
    assert cards[0]["offers"] == [{
        "booking_sites": ["Air India"],
        "price": 8200,
        "price_formatted": None,
        "url": "https://seller.example/booking",
        "quote_time": None,
        "quote_age_minutes": 12,
    }]


def test_build_flight_cards_ignores_unexpected_payloads_and_untrusted_links():
    assert build_flight_cards("provider error") == []
    assert build_flight_cards({"status": "no_fares_found", "flights": []}) == []
    cards = build_flight_cards({
        "status": "public_fare_results",
        "flights": [{
            "price": 1500,
            "legs": [{"origin": {"name": "Pune", "iata": "PNQ"}, "destination": {"name": "Goa", "iata": "GOI"}}],
            "offers": [{"url": "javascript:alert(1)"}],
        }],
    })
    assert cards[0]["offers"] == []
    payload = {
        "status": "public_fare_results",
        "adults": 9,
        "requested_adults": 12,
        "flights": [{
            "price": 5000,
            "legs": [{"origin": {"iata": "PNQ"}, "destination": {"iata": "GOI"}}],
        }],
    }
    assert build_flight_cards(payload) == []
