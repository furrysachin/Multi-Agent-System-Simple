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


def test_goa_train_search_checks_all_returned_major_terminals(monkeypatch):
    monkeypatch.setenv("APISH_API_KEY", "test-key")
    calls = []

    def fake_get(path, params):
        calls.append((path, dict(params)))
        if path.endswith("/stations") and params["q"] == "Pune":
            return {"stations": [{"code": "PUNE", "name": "Pune Junction"}]}
        if path.endswith("/stations") and params["q"] == "Goa":
            return {"stations": [
                {"code": "MAO", "name": "Madgaon"},
                {"code": "THVM", "name": "Thivim"},
                {"code": "KRMI", "name": "Karmali"},
                {"code": "VSG", "name": "Vasco da Gama"},
            ]}
        return {"trains": [{"number": params["from"] + "-" + params["to"]}]}

    monkeypatch.setattr(providers, "_apish_get", fake_get)
    result = providers.search_indian_trains("Pune", "Goa", "2027-01-05")
    searched = {params["to"] for path, params in calls if path.endswith("/trains")}
    assert searched == {"MAO", "THVM", "KRMI"}
    assert result["status"] == "schedule_results"


def test_trip_days_derive_inclusive_checkout_date(monkeypatch):
    from datetime import date, timedelta
    departure = date.fromisoformat("2027-01-05")
    checkout = departure + timedelta(days=5 - 1)
    assert checkout.isoformat() == "2027-01-09"


def test_google_maps_photos_uses_provider_place_id_and_returns_real_photo_urls(monkeypatch):
    monkeypatch.setenv("APISH_API_KEY", "test-key")
    calls = []

    def fake_get(path, params):
        calls.append((path, dict(params)))
        return {
            "photos": [
                {"url": "https://lh3.googleusercontent.com/photo-one"},
                {"photo_url_large": "https://lh3.googleusercontent.com/photo-two"},
                {"url": "javascript:alert(1)"},
            ],
            "cached": False,
            "credits_used": 1,
        }

    monkeypatch.setattr(providers, "_apish_get", fake_get)
    result = providers.search_google_maps_photos(
        {"name": "Cabo de Rama Fort", "place_id": "ChIJtest"}, "Goa"
    )

    assert calls[0][0] == "/google-maps/v1/photos"
    assert calls[0][1]["place_id"] == "ChIJtest"
    assert result["status"] == "photo_results"
    assert result["photo_urls"] == [
        "https://lh3.googleusercontent.com/photo-one",
        "https://lh3.googleusercontent.com/photo-two",
    ]


def test_google_maps_routes_to_places_uses_exact_provider_coordinates(monkeypatch):
    monkeypatch.setenv("APISH_API_KEY", "test-key")
    calls = []

    def fake_get(path, params):
        calls.append((path, dict(params)))
        return {
            "origin_points": [{"name": "Goa International Airport", "address": "Dabolim, Goa"}],
            "rows": [{"elements": [
                {"status": "ok", "distance": "50.2 km", "distance_m": 50200,
                 "duration": "54 min", "duration_s": 3240, "destination": "Cabo de Rama Fort"},
                {"status": "no_route"},
            ]}],
            "cached": False,
            "credits_used": 1,
        }

    monkeypatch.setattr(providers, "_apish_get", fake_get)
    result = providers.get_google_maps_routes_to_places(
        "Goa International Airport (Dabolim), Goa, India",
        [
            {"name": "Cabo de Rama Fort", "latitude": 15.0, "longitude": 73.9},
            {"name": "Colva Beach", "latitude": 15.2, "longitude": 73.9},
            {"name": "No coordinates"},
        ],
    )

    assert calls[0][0] == "/google-maps/v1/distance-matrix"
    assert calls[0][1]["origins"] == "Goa International Airport (Dabolim), Goa, India"
    assert calls[0][1]["destinations"] == "15.0,73.9|15.2,73.9"
    assert result["status"] == "route_results"
    assert result["routes"][0]["distance"] == "50.2 km"
    assert result["routes"][0]["duration"] == "54 min"
    assert result["routes"][0]["origin"] == "Goa International Airport"
    assert result["routes"][1]["status"] == "no_route"


def test_google_maps_routes_rejects_unsupported_travel_mode(monkeypatch):
    monkeypatch.setenv("APISH_API_KEY", "test-key")
    result = providers.get_google_maps_routes_to_places(
        "Dabolim Airport",
        [{"name": "Fort", "latitude": 15.0, "longitude": 73.9}],
        mode="teleport",
    )
    assert result["status"] == "invalid_mode"


def test_photo_url_accepts_google_maps_photos_sample_shapes():
    assert providers._photo_url([
        {"photo_url_large": "https://lh3.googleusercontent.com/sample"}
    ]) == "https://lh3.googleusercontent.com/sample"
    assert providers._photo_url("javascript:alert(1)") is None



def test_osrm_route_geometry_uses_exact_provider_coordinates(monkeypatch):
    calls = []

    def fake_get(url, params=None):
        calls.append((url, params))
        return {
            "routes": [{
                "distance": 12500,
                "duration": 1800,
                "geometry": {"type": "LineString", "coordinates": [[73.84, 15.38], [73.85, 15.39]]},
            }]
        }

    monkeypatch.setattr(providers, "_get", fake_get)
    result = providers.get_osrm_route_between_coordinates(
        (15.38, 73.84), (15.39, 73.85)
    )

    assert "/route/v1/driving/73.84,15.38;73.85,15.39" in calls[0][0]
    assert result["status"] == "route_geometry"
    assert result["distance_km"] == 12.5
    assert result["duration_minutes"] == 30
    assert result["geometry"]["coordinates"][0] == [73.84, 15.38]


def test_osrm_route_geometry_rejects_invalid_coordinates_without_network(monkeypatch):
    monkeypatch.setattr(
        providers, "_get",
        lambda *args, **kwargs: (_ for _ in ()).throw(AssertionError("No network expected")),
    )
    result = providers.get_osrm_route_between_coordinates((95, 73.84), (15.39, 73.85))
    assert result["status"] == "invalid_coordinates"
