from travel_planner import providers


def test_weather_returns_unavailable_when_city_cannot_be_geocoded(monkeypatch):
    monkeypatch.setattr(providers, "geocode_city", lambda city: None)
    result = providers.get_weather("Not A Real City")
    assert result["status"] == "unavailable"
    assert result["provider"] == "Open-Meteo"


def test_amadeus_test_provider_is_optional_without_credentials(monkeypatch):
    monkeypatch.delenv("AMADEUS_CLIENT_ID", raising=False)
    monkeypatch.delenv("AMADEUS_CLIENT_SECRET", raising=False)
    result = providers.search_amadeus_test_fares("DEL", "GOI", "2027-01-10", 2)
    assert result["status"] == "not_configured"
    assert "TEST" in result["provider"].upper()


def test_amadeus_requires_route_and_date():
    result = providers.search_amadeus_test_fares("DEL", "GOI", None, 1)
    assert result["status"] == "not_requested"


def test_open_trip_map_requires_optional_key(monkeypatch):
    monkeypatch.delenv("OPENTRIPMAP_API_KEY", raising=False)
    result = providers.get_places("Goa")
    assert result["status"] == "not_configured"


def test_indian_train_provider_is_optional_without_key(monkeypatch):
    monkeypatch.delenv("APISH_API_KEY", raising=False)
    result = providers.search_indian_trains("Delhi", "Goa", "2027-01-10")
    assert result["status"] == "not_configured"
    assert result["provider"] == "API.SH Indian Railways"


def test_indian_train_provider_requires_date():
    result = providers.search_indian_trains("Delhi", "Goa", None)
    assert result["status"] == "not_requested"


def test_amadeus_hotel_test_provider_is_optional_without_credentials(monkeypatch):
    monkeypatch.delenv("AMADEUS_CLIENT_ID", raising=False)
    monkeypatch.delenv("AMADEUS_CLIENT_SECRET", raising=False)
    result = providers.search_amadeus_test_hotels("LON", "2027-01-10", "2027-01-14", 2)
    assert result["status"] == "not_configured"


def test_public_flight_fares_are_optional_without_apish_key(monkeypatch):
    monkeypatch.delenv("APISH_API_KEY", raising=False)
    result = providers.search_public_flight_fares("DEL", "GOI", "2027-01-10", "2027-01-15", 2)
    assert result["status"] == "not_configured"


def test_public_hotel_offers_are_optional_without_apish_key(monkeypatch):
    monkeypatch.delenv("APISH_API_KEY", raising=False)
    result = providers.search_public_hotel_offers("Goa", "2027-01-10", "2027-01-15", 2)
    assert result["status"] == "not_configured"


def test_google_maps_business_search_is_optional_without_key(monkeypatch):
    monkeypatch.delenv("APISH_API_KEY", raising=False)
    result = providers.search_google_maps_places("Goa", "cafes")
    assert result["status"] == "not_configured"


def test_google_maps_route_is_optional_without_key(monkeypatch):
    monkeypatch.delenv("APISH_API_KEY", raising=False)
    result = providers.get_google_maps_route("Delhi", "Goa")
    assert result["status"] == "not_configured"



def test_geocoder_ranks_indian_goa_above_similar_foreign_results(monkeypatch):
    def fake_get(url, params):
        assert params["count"] == 10
        return {"results": [
            {"name": "Genova", "admin1": "Liguria", "country": "Italy",
             "country_code": "IT", "latitude": 44.4, "longitude": 8.9},
            {"name": "Goa", "admin1": "Goa", "country": "India",
             "country_code": "IN", "latitude": 15.3, "longitude": 74.1},
        ]}

    monkeypatch.setattr(providers, "_get", fake_get)
    providers.geocode_city.cache_clear()
    try:
        result = providers.geocode_city("Goa")
    finally:
        providers.geocode_city.cache_clear()

    assert result is not None
    assert result[2] == "Goa, Goa, India"
    assert result[0] == 15.3
