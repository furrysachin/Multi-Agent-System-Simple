from travel_planner import busplease


def test_search_requires_route_and_date():
    result = busplease.search_buses("Pune", "Mumbai", None)
    assert result["status"] == "not_requested"


def test_search_rejects_same_city_without_network():
    result = busplease.search_buses("Pune", "pune", "2027-01-10")
    assert result["status"] == "invalid_route"


def test_search_validates_date_before_network(monkeypatch):
    def fail_if_called(_):
        raise AssertionError("MCP must not be called for an invalid date.")

    monkeypatch.setattr(busplease, "_call_search_buses", fail_if_called)
    result = busplease.search_buses("Pune", "Mumbai", "10-01-2027")
    assert result["status"] == "invalid_date"


def test_search_maps_live_bus_results_and_exact_mcp_arguments(monkeypatch):
    calls = []

    def fake_call(arguments):
        calls.append(arguments)
        return {
            "structuredContent": {
                "from": "Pune",
                "to": "Mumbai",
                "date": "2027-01-10",
                "count": 1,
                "total_buses": 2,
                "buses": [{
                    "operator": "Example Travels",
                    "departs": "22:00",
                    "fare_inr": 650,
                    "seats_left": 4,
                    "book_url": "https://busplease.com/bus/example",
                }],
                "search_url": "https://busplease.com/buses/pune/mumbai",
            }
        }

    monkeypatch.setattr(busplease, "_call_search_buses", fake_call)
    result = busplease.search_buses(
        "Pune", "Mumbai", "2027-01-10", bus_kind="sleeper", ac=True, sort="fare"
    )

    assert result["status"] == "bus_results"
    assert result["count"] == 1
    assert result["buses"][0]["seats_left"] == 4
    assert calls == [{
        "from": "Pune", "to": "Mumbai", "date": "2027-01-10",
        "sort": "fare", "bus_kind": "sleeper", "ac": True,
    }]


def test_extracts_json_from_mcp_text_content():
    import json
    payload = {"buses": [{"operator": "Example"}], "count": 1}
    result = busplease._extract_bus_data({
        "content": [{"type": "text", "text": json.dumps(payload)}]
    })
    assert result == payload


def test_mcp_tool_error_is_not_reported_as_empty_inventory(monkeypatch):
    monkeypatch.setattr(
        busplease, "_call_search_buses",
        lambda args: {"isError": True, "content": [{"type": "text", "text": "rate limited"}]},
    )
    result = busplease.search_buses("Pune", "Mumbai", "2027-01-10")
    assert result["status"] == "provider_error"
    assert "rate limited" in result["reason"]



def test_mismatched_provider_route_is_rejected(monkeypatch):
    monkeypatch.setattr(busplease, "_call_search_buses", lambda args: {
        "structuredContent": {
            "from": "Pune",
            "to": "Genoa",
            "buses": [{"operator": "Wrong route"}],
        }
    })
    result = busplease.search_buses("Pune", "Goa", "2027-01-05")
    assert result["status"] == "destination_mismatch"
    assert result["buses"] == []



def test_individual_bus_with_wrong_destination_is_discarded(monkeypatch):
    monkeypatch.setattr(busplease, "_call_search_buses", lambda args: {
        "structuredContent": {
            "from": "Pune",
            "to": "Goa",
            "buses": [
                {"operator": "Correct route"},
                {"operator": "Wrong route", "from": "Pune", "to": "Genoa, Italy"},
            ],
        }
    })
    result = busplease.search_buses("Pune", "Goa", "2027-01-05")
    assert result["status"] == "bus_results"
    assert [bus["operator"] for bus in result["buses"]] == ["Correct route"]
    assert result["rejected_destination_records"] == 1
