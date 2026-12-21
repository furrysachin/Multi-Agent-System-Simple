from travel_planner.budget import reconcile_provider_costs


def test_provider_budget_uses_tax_inclusive_hotel_and_live_bus_fares():
    result = reconcile_provider_costs(
        {
            "public_hotel_offers": {
                "status": "public_hotel_results",
                "currency": "INR",
                "check_in": "2027-01-05",
                "check_out": "2027-01-10",
                "hotels": [
                    {
                        "name": "Guest House A",
                        "price": 1000,
                        "price_with_taxes": 1120,
                        "price_type": "total",
                        "offers": [{"url": "https://example.com/hotel-a"}],
                    },
                    {
                        "name": "Guest House B",
                        "price": 1200,
                        "price_with_taxes": 1344,
                        "price_type": "total",
                    },
                ],
            },
            "busplease_buses": {
                "status": "bus_results",
                "buses": [
                    {"operator": "Bus A", "fare_inr": 650, "book_url": "https://busplease.com/a"},
                    {"operator": "Bus B", "fare_inr": 700, "book_url": "https://busplease.com/b"},
                ],
            },
            "busplease_return_buses": {
                "status": "bus_results",
                "buses": [{"operator": "Return Bus", "fare_inr": 700}],
            },
        },
        travelers=2,
        currency="INR",
        total_budget=25000,
    )

    assert result.group_total == 3820
    assert result.per_person == 1910
    assert result.remaining is None
    assert result.complete is False
    assert set(result.missing_categories) == {"food", "local_transport", "activities"}
    hotel_line = next(item for item in result.items if item.category == "stay")
    transport_line = next(item for item in result.items if item.category == "round_trip_transport")
    assert hotel_line.amount == 1120
    assert transport_line.amount == 2700
    assert hotel_line.source_url == "https://example.com/hotel-a"
    assert transport_line.source_url == "https://busplease.com/a"


def test_provider_budget_does_not_invent_missing_costs_or_remaining():
    result = reconcile_provider_costs({}, travelers=2, currency="INR", total_budget=25000)

    assert result.group_total is None
    assert result.remaining is None
    assert result.complete is False
    assert set(result.missing_categories) == {
        "outbound_transport", "return_transport", "stay",
        "food", "local_transport", "activities",
    }



def test_provider_budget_prefers_exact_date_tax_inclusive_bookingcom_room_rate():
    result = reconcile_provider_costs(
        {
            "bookingcom_hotels": {
                "status": "hotel_results",
                "currency": "INR",
                "check_in": "2027-01-05",
                "check_out": "2027-01-10",
                "hotels": [
                    {
                        "name": "Booking Exact Stay",
                        "url": "https://www.booking.com/hotel/in/exact-stay.html",
                        "room_rate_status": "available",
                        "best_room_offer": {
                            "price": 6500,
                            "currency": "INR",
                            "tax_inclusive": True,
                            "room_name": "Double Room",
                        },
                    },
                    {
                        "name": "Pre-tax Only Stay",
                        "url": "https://www.booking.com/hotel/in/pre-tax.html",
                        "room_rate_status": "available",
                        "best_room_offer": {
                            "price": 5000,
                            "currency": "INR",
                            "tax_inclusive": False,
                            "room_name": "Double Room",
                        },
                    },
                ],
            },
            "public_hotel_offers": {
                "status": "public_hotel_results",
                "currency": "INR",
                "check_in": "2027-01-05",
                "check_out": "2027-01-10",
                "hotels": [{"name": "Skyscanner backup", "price_with_taxes": 7000, "price_type": "total"}],
            },
        },
        travelers=2,
        currency="INR",
        total_budget=25000,
    )

    stay = next(item for item in result.items if item.category == "stay")
    assert stay.amount == 6500
    assert stay.description.startswith("Booking Exact Stay")
    assert stay.source_url == "https://www.booking.com/hotel/in/exact-stay.html"
