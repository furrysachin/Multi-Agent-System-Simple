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


def test_provider_aggregator_collects_independent_travel_categories(monkeypatch):
    monkeypatch.setattr(providers, "search_public_flight_fares", lambda *a: {"status": "public_fare_results"})
    monkeypatch.setattr(providers, "search_public_hotel_offers", lambda *a: {"status": "public_hotel_results"})
    monkeypatch.setattr(providers, "search_booking_rapidapi_hotels", lambda *a: {"status": "booking_hotel_results"})
    monkeypatch.setattr(providers, "search_indian_trains", lambda *a: {"status": "train_results"})
    monkeypatch.setattr(providers, "get_weather", lambda *a: {"status": "forecast"})
    monkeypatch.setattr(providers, "get_road_route", lambda *a: {"status": "estimate"})
    monkeypatch.setattr(providers, "get_google_maps_route", lambda *a: {"status": "route_estimate"})
    monkeypatch.setattr(providers, "search_google_maps_places", lambda *a: {"status": "place_results"})
    monkeypatch.setattr(providers, "get_places", lambda *a: {"status": "poi_results"})
    monkeypatch.setattr(providers, "search_amadeus_test_fares", lambda *a: {"status": "test_offers"})
    monkeypatch.setattr(providers, "search_amadeus_test_hotels", lambda *a: {"status": "test_offers"})

    result = providers.collect_free_travel_context(
        origin="Pune",
        destination="Goa",
        departure_date="2027-01-05",
        return_date="2027-01-10",
        travelers=2,
        origin_iata="PNQ",
        destination_iata="GOI",
    )

    for key in (
        "public_flight_fares", "public_hotel_offers", "booking_rapidapi_hotels", "indian_trains",
        "indian_return_trains", "weather", "road_route", "google_maps_route",
        "cafes", "restaurants", "attractions", "places",
        "flight_test_offers", "hotel_test_offers",
    ):
        assert key in result
        assert isinstance(result[key], dict)
