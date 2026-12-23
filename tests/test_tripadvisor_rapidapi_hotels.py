from travel_planner import tripadvisor_rapidapi


def test_tripadvisor_requires_key_and_dates(monkeypatch):
    monkeypatch.delenv("TRIPADVISOR_RAPIDAPI_KEY", raising=False)
    result = tripadvisor_rapidapi.search_tripadvisor_hotels("Goa, India", "2027-01-05", "2027-01-07")
    assert result["status"] == "not_configured"

    monkeypatch.setenv("TRIPADVISOR_RAPIDAPI_KEY", "test-key")
    missing = tripadvisor_rapidapi.search_tripadvisor_hotels("Goa, India", None, "2027-01-07")
    assert missing["status"] == "invalid_dates"


def test_tripadvisor_validates_date_range(monkeypatch):
    monkeypatch.setenv("TRIPADVISOR_RAPIDAPI_KEY", "test-key")
    result = tripadvisor_rapidapi.search_tripadvisor_hotels(
        "Goa, India", "2027-01-07", "2027-01-05"
    )
    assert result["status"] == "invalid_dates"


def test_tripadvisor_lists_and_enriches_hotels(monkeypatch):
    monkeypatch.setenv("TRIPADVISOR_RAPIDAPI_KEY", "test-key")
    calls = []

    def fake_request(path, params):
        calls.append((path, params))
        if path == "/hotels/list":
            return {
                "count": 2,
                "current_page": 1,
                "total_pages": 1,
                "results": [{
                    "tripadvisor_entity_id": 114581,
                    "name": "Goa Beach Hotel",
                    "rating": 4.4,
                    "reviews": 8108,
                    "hotel_class": 4,
                    "address": "Calangute, Goa, India",
                    "featured_image": "https://images.example/hotel.jpg",
                    "link": "https://www.tripadvisor.com/Hotel_Review-example.html",
                    "price": 171.75,
                    "price_range": {"minimum": 171.75, "maximum": 174.64},
                    "coordinates": {"latitude": 15.545, "longitude": 73.755},
                }, {
                    "tripadvisor_entity_id": 555,
                    "name": "Genoa Hotel Italy",
                    "address": "Genoa, Liguria, Italy",
                    "link": "https://www.tripadvisor.com/Hotel_Review-genoa.html",
                }],
            }
        if path == "/hotels/detail":
            return {
                "tripadvisor_entity_id": 114581,
                "name": "Goa Beach Hotel",
                "rating": 4.4,
                "reviews": 8108,
                "featured_image": "https://images.example/featured.jpg",
                "amenities": {"parking": ["Valet parking"], "internet": ["Wifi"]},
                "photo_details": [{"url": "https://images.example/room.jpg", "caption": "Room"}],
                "booking_offers": [{
                    "provider_name": "BookingCom",
                    "booking_link": "https://www.tripadvisor.com/Commerce?offer=1",
                    "is_available": True,
                    "price": {"amount": 171.75, "currency": "USD"},
                }],
                "sub_ratings": {"cleanliness": 4.5},
                "initial_reviews": [{"title": "Great stay", "text": "Nice hotel", "rating": 5}],
            }
        raise AssertionError(path)

    monkeypatch.setattr(tripadvisor_rapidapi, "_request", fake_request)
    result = tripadvisor_rapidapi.search_tripadvisor_hotels(
        "Goa, India", "2027-01-05", "2027-01-07", adults=2, rooms=1
    )

    assert result["status"] == "tripadvisor_hotel_results"
    assert result["count"] == 1
    assert result["provider_count"] == 2
    assert result["rejected_destination_records"] == 1
    hotel = result["hotels"][0]
    assert hotel["hotel_id"] == 114581
    assert hotel["name"] == "Goa Beach Hotel"
    assert hotel["rating"] == 4.4
    assert hotel["review_count"] == 8108
    assert hotel["image_url"] == "https://images.example/hotel.jpg"
    assert hotel["details_status"] == "enriched"
    details = hotel["details"]
    assert details["amenities"]["parking"] == ["Valet parking"]
    assert details["photo_gallery"][0]["url"] == "https://images.example/room.jpg"
    assert details["booking_offers"][0]["price"] == 171.75
    assert details["booking_offers"][0]["available"] is True
    assert calls[0][0] == "/hotels/list"
    assert calls[0][1]["check_in_date"] == "2027-01-05"
    assert calls[0][1]["currency"] == "INR"
    assert calls[1] == ("/hotels/detail", {"query": "114581", "locale": "en-IN"})


def test_tripadvisor_details_failure_keeps_listing(monkeypatch):
    monkeypatch.setenv("TRIPADVISOR_RAPIDAPI_KEY", "test-key")

    def fake_request(path, params):
        if path == "/hotels/list":
            return {"results": [{
                "tripadvisor_entity_id": 42,
                "name": "Example Goa Hotel",
                "address": "Candolim, Goa, India",
                "link": "https://www.tripadvisor.com/example",
            }]}
        raise RuntimeError("details unavailable")

    monkeypatch.setattr(tripadvisor_rapidapi, "_request", fake_request)
    result = tripadvisor_rapidapi.search_tripadvisor_hotels("Goa", None, None, details_limit=1)
    assert result["status"] == "tripadvisor_hotel_results"
    assert result["hotels"][0]["details_status"] == "unavailable"
    assert result["details_errors"] == 1
