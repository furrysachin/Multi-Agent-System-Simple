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

    assert calls[0][1]["city"] == "goa"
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
