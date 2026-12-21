from travel_planner.quality import build_research_fallback


def test_writer_fallback_uses_tax_inclusive_provider_hotel_and_indiarestros_menu():
    report = build_research_fallback({
        "request_context": {
            "origin_city": "Pune",
            "destination_city": "Goa",
            "days": 2,
            "nights": 1,
            "travelers": 2,
            "departure_date": "2027-01-05",
            "return_date": "2027-01-06",
            "dates": "2027-01-05 to 2027-01-06",
        },
        "live_provider_context": {
            "public_hotel_offers": {
                "status": "public_hotel_results",
                "currency": "INR",
                "check_in": "2027-01-05",
                "check_out": "2027-01-06",
                "hotels": [{
                    "name": "Real Goa Guest House",
                    "area": "Dabolim",
                    "price": 1000,
                    "price_with_taxes": 1120,
                    "offers": [{"site": "Seller", "url": "https://example.com/hotel"}],
                }],
            },
            "indiarestros_restaurants": {
                "status": "place_results",
                "provider": "IndiaRestros",
                "places": [{
                    "name": "Real Goa Cafe",
                    "address": "Dabolim, Goa",
                    "url": "https://indiarestros.com/r/real-goa-cafe",
                    "menu_items": [{"name": "Fish Thali", "price": 280}],
                }],
            },
        },
    })

    assert "Real Goa Guest House" in report
    assert "INR 1120 (taxes included)" in report
    assert "Real Goa Cafe" in report
    assert "Fish Thali ₹280" in report
    assert "[Real Goa Cafe](https://indiarestros.com/r/real-goa-cafe)" in report
    assert "not available" not in report.casefold()
    assert "not provided" not in report.casefold()
    assert "not returned" not in report.casefold()



def test_writer_fallback_shows_exact_date_bookingcom_room_rate():
    report = build_research_fallback({
        "request_context": {
            "origin_city": "Pune",
            "destination_city": "Goa",
            "days": 2,
            "nights": 1,
            "travelers": 2,
            "departure_date": "2027-01-05",
            "return_date": "2027-01-06",
            "dates": "2027-01-05 to 2027-01-06",
        },
        "live_provider_context": {
            "bookingcom_hotels": {
                "status": "hotel_results",
                "check_in": "2027-01-05",
                "check_out": "2027-01-06",
                "hotels": [{
                    "name": "Exact Booking Hotel",
                    "url": "https://www.booking.com/hotel/in/exact-booking-hotel.html",
                    "room_rate_status": "available",
                    "best_room_offer": {
                        "price": 2400,
                        "tax_inclusive": True,
                        "room_name": "Double Room",
                    },
                }],
            },
        },
    })

    assert "Exact Booking Hotel" in report
    assert "Booking.com exact-date room rate INR 2400 (taxes included)" in report
    assert "[Exact Booking Hotel](https://www.booking.com/hotel/in/exact-booking-hotel.html)" in report
    assert "not available" not in report.casefold()
    assert "not provided" not in report.casefold()
    assert "not returned" not in report.casefold()


def test_fallback_without_dates_never_prints_none_or_not_provided():
    report = build_research_fallback({
        "request_context": {
            "origin_city": "Pune",
            "destination_city": "Goa",
            "days": 4,
            "travelers": 1,
        },
        "live_provider_context": {},
    })

    assert "Pune → Goa" in report
    assert "None" not in report
    assert "not provided" not in report.casefold()
    assert "not available" not in report.casefold()


def test_source_labels_hide_api_gateway_names():
    from travel_planner.quality import _friendly_source_name

    assert _friendly_source_name("Booking.com via API.SH") == "Booking.com"
    assert _friendly_source_name("API.SH Google Maps Places") == "Google Maps"
    assert _friendly_source_name("API.SH Skyscanner Flights") == "Skyscanner"
    assert _friendly_source_name("IndiaRestros") == "IndiaRestros"


def test_nested_transport_provider_fields_render_as_readable_text():
    from travel_planner.quality import _display_provider_value

    assert _display_provider_value({
        "name": "Air India",
        "iata": "AI",
        "airport": {"name": "Pune Airport", "iata": "PNQ"},
    }) == "Air India · AI · Pune Airport · PNQ"
