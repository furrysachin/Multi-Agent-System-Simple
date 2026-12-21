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
    assert "https://indiarestros.com/r/real-goa-cafe" in report
