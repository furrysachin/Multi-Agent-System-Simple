from travel_planner import etravelsmart


def test_bus_search_is_optional_without_ets_credentials(monkeypatch):
    monkeypatch.delenv("ETRAVELSMART_API_BASE_URL", raising=False)
    monkeypatch.delenv("ETRAVELSMART_USERNAME", raising=False)
    monkeypatch.delenv("ETRAVELSMART_PASSWORD", raising=False)

    result = etravelsmart.search_available_buses("Pune", "Mumbai", "2027-01-10")

    assert result["status"] == "not_configured"
    assert result["provider"] == "eTravelSmart"


def test_bus_search_validates_date_before_provider_call(monkeypatch):
    def fail_if_called(*args, **kwargs):
        raise AssertionError("Provider should not be called for an invalid date.")

    monkeypatch.setattr(etravelsmart, "_get", fail_if_called)
    result = etravelsmart.search_available_buses("Pune", "Mumbai", "10-01-2027")

    assert result["status"] == "invalid_date"


def test_bus_search_maps_provider_inventory(monkeypatch):
    monkeypatch.setattr(etravelsmart, "_get", lambda path, params: {
        "apiStatus": {"success": True, "message": "SUCCESS"},
        "apiAvailableBuses": [{"operatorName": "Example Bus", "fare": "500.00"}],
    })

    result = etravelsmart.search_available_buses("Pune", "Mumbai", "2027-01-10")

    assert result["status"] == "bus_results"
    assert result["count"] == 1
    assert result["buses"][0]["operatorName"] == "Example Bus"


def test_bus_layout_is_read_only_and_returns_seats(monkeypatch):
    monkeypatch.setattr(etravelsmart, "_get", lambda path, params: {
        "apiStatus": {"success": True, "message": "SUCCESS"},
        "inventoryType": 1,
        "boardingPoints": [{"id": "B1", "pointName": "Pune Station"}],
        "droppingPoints": [{"id": "D1", "pointName": "Dadar"}],
        "seats": [{"id": "A1", "available": True, "fare": 500}],
        "serviceTaxApplicable": False,
    })

    result = etravelsmart.get_bus_layout("Pune", "Mumbai", "2027-01-10", 1, "route-123")

    assert result["status"] == "seat_layout"
    assert result["seats"][0]["available"] is True
    assert "No booking is performed" in result["note"]


def test_stations_are_cached(monkeypatch):
    calls = []
    monkeypatch.setattr(etravelsmart, "_get", lambda path, params=None: (
        calls.append(path) or {"apiStatus": {"success": True}, "stationList": [{"stationId": 1, "stationName": "Pune"}]}
    ))
    etravelsmart._station_cache.update({"expires_at": 0.0, "data": None})

    first = etravelsmart.get_stations()
    second = etravelsmart.get_stations()

    assert first["cached"] is False
    assert second["cached"] is True
    assert len(calls) == 1
