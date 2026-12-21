from travel_planner import indiarestros


class FakeResponse:
    def __init__(self, payload):
        self.payload = payload

    def raise_for_status(self):
        return None

    def json(self):
        return self.payload


def test_restaurant_search_normalizes_place_photo_menu_and_sources(monkeypatch):
    calls = []

    def fake_get(url, params=None, headers=None, timeout=None):
        calls.append((url, params, headers, timeout))
        return FakeResponse({
            "results": [{
                "id": "IRR-1234567890",
                "name": "Goa Cafe",
                "kind": "cafe",
                "cuisine": "Goan",
                "address": "Dabolim, Goa",
                "latitude": 15.38,
                "longitude": 73.84,
                "cost_for_two": 500,
                "photo_url": "https://images.example/cafe.jpg",
                "url": "https://indiarestros.com/r/goa-cafe-dabolim-1234567890",
                "updated": "2026-12-01",
            }]
        })

    monkeypatch.setattr(indiarestros.requests, "get", fake_get)
    result = indiarestros.search_restaurants("Goa")

    assert calls[0][1]["near"] == "Goa"
    assert calls[0][2]["User-Agent"].startswith("AgenticTravelPlanner/")
    assert result["status"] == "place_results"
    assert result["places"][0]["photo_url"] == "https://images.example/cafe.jpg"
    assert result["places"][0]["cost_for_two"] == 500
    assert result["places"][0]["url"].startswith("https://indiarestros.com/")


def test_dish_search_keeps_only_numeric_menu_prices(monkeypatch):
    def fake_get(url, params=None, headers=None, timeout=None):
        return FakeResponse({
            "results": [
                {"name": "Fish Thali", "price": "280", "r_name": "Goa Cafe",
                 "restaurant_url": "https://indiarestros.com/r/goa-cafe", "veg": False,
                 "menu_date": "2026-11-01"},
                {"name": "Unknown Special", "price": None, "r_name": "Goa Cafe"},
            ]
        })

    monkeypatch.setattr(indiarestros.requests, "get", fake_get)
    result = indiarestros.search_dishes("Goa")

    assert result["status"] == "dish_results"
    assert result["dishes"][0]["price"] == 280.0
    assert result["dishes"][0]["currency"] == "INR"
    assert result["dishes"][1]["price"] is None


def test_menu_endpoint_preserves_source_and_menu_date(monkeypatch):
    def fake_get(url, params=None, headers=None, timeout=None):
        assert url.endswith("/restaurants/IRR-1234567890/menu")
        return FakeResponse({
            "sections": [{"name": "Main", "items": [{"name": "Thali", "price": 250}]}],
            "source": "Published menu",
            "date": "2026-10-15",
        })

    monkeypatch.setattr(indiarestros.requests, "get", fake_get)
    result = indiarestros.get_restaurant_menu("IRR-1234567890")

    assert result["status"] == "menu_results"
    assert result["source"] == "Published menu"
    assert result["menu_date"] == "2026-10-15"



def test_restaurant_search_fetches_exact_menu_for_first_four_venues(monkeypatch):
    calls = []

    def fake_get(url, params=None, headers=None, timeout=None):
        calls.append(url)
        if url.endswith("/restaurants"):
            return FakeResponse({"results": [{
                "id": "IRR-1234567890",
                "name": "Dabolim Cafe",
                "url": "https://indiarestros.com/r/dabolim-cafe",
                "address": "Dabolim, Goa",
            }]})
        if url.endswith("/restaurants/IRR-1234567890"):
            return FakeResponse({
                "id": "IRR-1234567890",
                "name": "Dabolim Cafe",
                "lat": 15.38,
                "lon": 73.84,
            })
        if url.endswith("/restaurants/IRR-1234567890/menu"):
            return FakeResponse({
                "sections": [{
                    "name": "Mains",
                    "items": [{"name": "Fish Thali", "price": 320, "veg": False}],
                }],
                "source": "Restaurant published menu",
                "date": "2026-12-01",
            })
        raise AssertionError("Unexpected API endpoint: " + url)

    monkeypatch.setattr(indiarestros.requests, "get", fake_get)
    result = indiarestros.search_restaurants("Dabolim, Goa")

    place = result["places"][0]
    assert place["latitude"] == 15.38
    assert place["longitude"] == 73.84
    assert place["menu_items"][0]["name"] == "Fish Thali"
    assert place["menu_items"][0]["price"] == 320
    assert place["menu_updated"] == "2026-12-01"
    assert len(calls) == 3



def test_dish_search_can_use_exact_coordinate_radius_without_city_slug(monkeypatch):
    calls = []

    def fake_get(url, params=None, headers=None, timeout=None):
        calls.append(dict(params or {}))
        return FakeResponse({"results": [{
            "name": "Fish Thali",
            "price": 300,
            "r_name": "Dabolim Cafe",
        }]})

    monkeypatch.setattr(indiarestros.requests, "get", fake_get)
    result = indiarestros.search_dishes(
        "Goa", latitude=15.38, longitude=73.84, radius_m=15000
    )

    assert "city" not in calls[0]
    assert calls[0]["lat"] == 15.38
    assert calls[0]["lon"] == 73.84
    assert calls[0]["radius_m"] == 15000
    assert result["dishes"][0]["price"] == 300
