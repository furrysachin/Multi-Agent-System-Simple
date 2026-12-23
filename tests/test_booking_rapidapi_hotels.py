from travel_planner import booking_rapidapi


def test_booking_hotel_provider_requires_credentials_and_dates(monkeypatch):
    monkeypatch.delenv("BOOKING_RAPIDAPI_KEY", raising=False)
    missing = booking_rapidapi.search_booking_rapidapi_hotels("Pune, India", "2027-01-05", "2027-01-07", 2)
    assert missing["status"] == "not_configured"
    no_dates = booking_rapidapi.search_booking_rapidapi_hotels("Pune, India", None, None, 2)
    assert no_dates["status"] == "not_requested"


def test_booking_hotel_provider_validates_date_range(monkeypatch):
    monkeypatch.setenv("BOOKING_RAPIDAPI_KEY", "test-key")
    result = booking_rapidapi.search_booking_rapidapi_hotels("Pune, India", "2027-01-07", "2027-01-05", 2)
    assert result["status"] == "invalid_dates"


def test_booking_hotel_provider_resolves_search_and_enriches_results(monkeypatch):
    monkeypatch.setenv("BOOKING_RAPIDAPI_KEY", "test-key")
    calls = []

    def fake_request(path, params):
        calls.append((path, params))
        if path.endswith("searchDestination"):
            return {"status": True, "data": [
                {"dest_id": "-1", "search_type": "city", "name": "Pune, India", "country": "in"}
            ]}
        if path.endswith("searchHotels"):
            return {"status": True, "data": {"hotels": [{
                "hotel_id": 123,
                "property": {"name": "Test Hotel", "reviewScore": 8.7, "reviewCount": 42},
                "priceBreakdown": {"grossPrice": {"value": 6000, "currency": "INR"}},
                "address": "Koregaon Park, Pune, Maharashtra, India",
                "photoUrls": ["https://images.example/hotel.jpg"],
                "url": "https://www.booking.com/hotel/in/test.html",
            }, {
                "hotel_id": 999,
                "property": {"name": "Wrong City Hotel"},
                "priceBreakdown": {"grossPrice": {"value": 4000, "currency": "INR"}},
                "address": "Chicago, Illinois, USA",
                "url": "https://www.booking.com/hotel/us/wrong.html",
            }]}}
        if path.endswith("getHotelDetails"):
            return {"status": True, "data": {
                "description": "Provider description",
                "facilities": ["WiFi", "Parking"],
                "photos": [{"url_max": "https://images.example/room.jpg"}],
            }}
        if path.endswith("getHotelReviews"):
            return {"status": True, "data": {"result": [{"average_score": 9}]}}
        raise AssertionError(path)

    monkeypatch.setattr(booking_rapidapi, "_request", fake_request)
    result = booking_rapidapi.search_booking_rapidapi_hotels(
        "Pune, India", "2027-01-05", "2027-01-07", adults=2, rooms=1
    )

    assert result["status"] == "booking_hotel_results"
    assert result["rejected_destination_records"] == 1
    assert len(result["hotels"]) == 1
    hotel = result["hotels"][0]
    assert hotel["name"] == "Test Hotel"
    assert hotel["total_price"] == 6000
    assert hotel["price_per_night"] == 3000
    assert hotel["rating"] == 8.7
    assert hotel["review_count"] == 42
    assert hotel["image_url"] == "https://images.example/hotel.jpg"
    assert hotel["booking_url"].startswith("https://www.booking.com/")
    assert hotel["amenities"] == ["WiFi", "Parking"]
    assert len(calls) == 4



def test_booking_hotel_provider_does_not_fall_back_to_non_india_destination(monkeypatch):
    monkeypatch.setenv("BOOKING_RAPIDAPI_KEY", "test-key")
    calls = []

    def fake_request(path, params):
        calls.append(path)
        if path.endswith("searchDestination"):
            return {"status": True, "data": [
                {"dest_id": "999", "search_type": "city", "name": "Pune", "country": "us"}
            ]}
        raise AssertionError("hotel search must not run for a non-India destination match")

    monkeypatch.setattr(booking_rapidapi, "_request", fake_request)
    result = booking_rapidapi.search_booking_rapidapi_hotels(
        "Pune, India", "2027-01-05", "2027-01-07", adults=2
    )

    assert result["status"] == "no_destination_match"
    assert calls == ["/api/v1/hotels/searchDestination"]
