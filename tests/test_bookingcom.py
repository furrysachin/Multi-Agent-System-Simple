from travel_planner import bookingcom


class FakeResponse:
    def __init__(self, payload):
        self.payload = payload

    def raise_for_status(self):
        return None

    def json(self):
        return self.payload


def test_bookingcom_search_checks_exact_date_room_rates_and_tax_total(monkeypatch):
    monkeypatch.setenv("APISH_API_KEY", "test-key")
    calls = []

    def fake_get(url, params=None, headers=None, timeout=None):
        calls.append((url, dict(params or {}), dict(headers or {})))
        if url.endswith("/booking/v1/search"):
            return FakeResponse({
                "hotels": [{
                    "name": "Dabolim Guest House",
                    "url": "https://www.booking.com/hotel/in/dabolim-guest-house.html",
                    "image": "https://cf.bstatic.com/hotel.jpg",
                    "latitude": 15.38,
                    "longitude": 73.84,
                    "review_score": 8.2,
                    "review_count": 100,
                }],
                "credits_used": 1,
                "cached": False,
            })
        if url.endswith("/booking/v1/hotel-rooms"):
            return FakeResponse({
                "available": True,
                "currency": "INR",
                "stay": {"checkin": "2027-01-05", "checkout": "2027-01-10", "adults": 2, "rooms": 1},
                "rooms": [{
                    "name": "Deluxe Double",
                    "room_id": 10,
                    "offers": [{
                        "price": 8000,
                        "currency": "INR",
                        "total_with_taxes": {"amount": 8500, "currency": "INR"},
                        "cancellation_type": "free_cancellation",
                        "free_cancellation": True,
                        "meal_plan": "Breakfast included",
                        "max_persons": 2,
                    }],
                }],
                "credits_used": 1,
                "cached": False,
            })
        raise AssertionError("Unexpected URL " + url)

    monkeypatch.setattr(bookingcom.requests, "get", fake_get)
    result = bookingcom.search_bookingcom_hotels(
        "Dabolim, Goa", "2027-01-05", "2027-01-10", adults=2, rooms=1
    )

    hotel = result["hotels"][0]
    assert result["status"] == "hotel_results"
    assert hotel["room_rate_status"] == "available"
    assert hotel["best_room_offer"]["price"] == 8500
    assert hotel["best_room_offer"]["tax_inclusive"] is True
    assert hotel["best_room_offer"]["free_cancellation"] is True
    assert calls[0][1]["q"] == "Dabolim, Goa"
    assert calls[1][1]["checkin"] == "2027-01-05"
    assert calls[1][1]["checkout"] == "2027-01-10"
    assert calls[1][1]["adults"] == 2
    assert calls[1][2]["x-api-key"] == "test-key"


def test_bookingcom_does_not_mark_base_price_as_tax_inclusive(monkeypatch):
    monkeypatch.setenv("APISH_API_KEY", "test-key")
    responses = iter([
        {"hotels": [{
            "name": "No Tax Detail Hotel",
            "url": "https://www.booking.com/hotel/in/no-tax.html",
        }]},
        {"available": True, "rooms": [{
            "name": "Room",
            "offers": [{"price": 5000, "currency": "INR", "max_persons": 2}],
        }]},
    ])

    monkeypatch.setattr(
        bookingcom.requests, "get",
        lambda *args, **kwargs: FakeResponse(next(responses)),
    )
    result = bookingcom.search_bookingcom_hotels(
        "Goa", "2027-01-05", "2027-01-10", adults=2
    )

    offer = result["hotels"][0]["best_room_offer"]
    assert offer["price"] == 5000
    assert offer["tax_inclusive"] is False


def test_bookingcom_search_skips_when_api_key_is_missing(monkeypatch):
    monkeypatch.delenv("APISH_API_KEY", raising=False)
    result = bookingcom.search_bookingcom_hotels("Goa", "2027-01-05", "2027-01-10")
    assert result["status"] == "not_configured"



def test_bookingcom_attractions_preserves_ticket_price_photo_and_date_caveat(monkeypatch):
    monkeypatch.setenv("APISH_API_KEY", "test-key")

    def fake_get(url, params=None, headers=None, timeout=None):
        assert url.endswith("/booking/v1/attractions")
        assert params["q"] == "Goa"
        return FakeResponse({
            "items": [{
                "name": "Goa Heritage Walk",
                "short_description": "Guided heritage walk",
                "url": "https://www.booking.com/attractions/in/goa-walk.html",
                "rating": 4.7,
                "review_count": 120,
                "price": 850,
                "currency": "INR",
                "duration": "2 hours",
                "free_cancellation": True,
                "image": "https://images.example/goa-walk.jpg",
            }],
            "credits_used": 1,
        })

    monkeypatch.setattr(bookingcom.requests, "get", fake_get)
    result = bookingcom.search_bookingcom_attractions("Goa", limit=10)

    assert result["status"] == "place_results"
    activity = result["places"][0]
    assert activity["price"] == 850
    assert activity["currency"] == "INR"
    assert activity["image_url"] == "https://images.example/goa-walk.jpg"
    assert activity["free_cancellation"] is True
