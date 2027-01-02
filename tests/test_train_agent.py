import json
from datetime import date, timedelta
from pathlib import Path

import httpx
import pytest
from pydantic import ValidationError

from train_agent import TrainAgent, resolve_station

GOLDEN_PATH = Path(__file__).parent.parent / "evals" / "train_golden.jsonl"
GOLDENS = [
    json.loads(line)
    for line in GOLDEN_PATH.read_text("utf-8").splitlines()
    if line.strip()
]


def row(number, minutes):
    return {
        "train": {"number": number, "name": "Test Express"},
        "duration": minutes,
        "from": {"code": "PUNE", "departure": "10:00"},
        "to": {"code": "NDLS", "arrival": "12:00"},
    }


@pytest.mark.parametrize("case", GOLDENS, ids=lambda case: case["id"])
def test_golden_cases(case):
    calls = {"fare": 0}

    def handler(request):
        if request.url.path.endswith("/lookup/search/stations"):
            query = request.url.params["q"].casefold()
            data = [{"code": "PUNE", "name": "Pune Jn", "city": "Pune", "popularity": 100, "isActive": True}] if query in {"pune", "pune jn"} else [{"code": "NDLS", "name": "New Delhi", "city": "Delhi", "popularity": 200, "isActive": True}]
            code = 200
        elif request.url.path.endswith("/fare"):
            calls["fare"] += 1
            code = case.get("fare_status", 200)
            data = {"breakdown": {"totalFare": "1447"}}
        else:
            code = case.get("search_status", 200)
            data = {"trains": [row(*item) for item in case["trains"]]}
        return httpx.Response(
            code,
            json={"success": code == 200, "data": data},
        )

    client = httpx.Client(transport=httpx.MockTransport(handler))
    with TrainAgent("test-secret", client) as agent:
        result = agent.run(
            "Pune",
            "Delhi",
            date.today() + timedelta(days=10),
            **case.get("args", {}),
        )

    expected = case["expected"]
    assert result["status"] == expected["status"]
    assert [train["number"] for train in result["trains"]] == expected["numbers"]
    assert [train["fare"] for train in result["trains"]] == expected["fares"]
    assert calls["fare"] == min(
        case.get("args", {}).get("fares", 3), len(case["trains"])
    ) if expected["status"] == "success" else calls["fare"] == 0
    assert "test-secret" not in str(result)


def test_station_resolver_uses_live_station_search():
    class Provider:
        def search_stations(self, query, limit=10):
            assert query == "Pune"
            assert limit == 10
            return [
                {"code": "PUNE", "name": "Pune Jn", "city": "Pune", "popularity": 100, "isActive": True},
                {"code": "HDP", "name": "Hadapsar", "city": "Pune", "popularity": 20, "isActive": True},
            ]

    assert resolve_station(Provider(), "Pune") == {
        "code": "PUNE", "name": "Pune Jn", "city": "Pune"
    }


def test_station_resolver_prefers_exact_code():
    class Provider:
        def search_stations(self, query, limit=10):
            return [
                {"code": "NDLS", "name": "New Delhi", "city": "Delhi"},
                {"code": "DLI", "name": "Delhi Junction", "city": "Delhi"},
            ]

    assert resolve_station(Provider(), "NDLS")["code"] == "NDLS"

@pytest.mark.parametrize(
    ("city", "expected_code", "other_code", "expected_name"),
    [
        ("Chennai", "MAS", "MS", "Chennai Central"),
        ("Delhi", "NDLS", "DLI", "New Delhi"),
        ("Mumbai", "CSMT", "LTT", "Mumbai CSMT"),
        ("Bombay", "CSMT", "LTT", "Mumbai CSMT"),
    ],
)
def test_ambiguous_city_defaults_to_primary_station_code(
    city, expected_code, other_code, expected_name
):
    class Provider:
        def search_stations(self, query, limit=10):
            assert query == expected_code
            assert limit == 10
            return [
                {"code": other_code, "name": "Other Station", "city": city},
                {"code": expected_code, "name": expected_name, "city": city},
            ]

    result = resolve_station(Provider(), city)
    assert result["code"] == expected_code
    assert result["name"] == expected_name


@pytest.mark.parametrize(
    "alias",
    ["Kolkata", "kolkatta", "Calcutta"],
)
def test_kolkata_spelling_aliases_default_to_howrah_junction(alias):
    class Provider:
        def search_stations(self, query, limit=10):
            assert query == "HWH"
            assert limit == 10
            return [
                {
                    "code": "HWH",
                    "name": "Howrah Junction",
                    "city": "Howrah",
                    "isActive": True,
                }
            ]

    result = resolve_station(Provider(), alias)
    assert result["code"] == "HWH"
    assert result["name"] == "Howrah Junction"


@pytest.mark.parametrize(
    ("alias", "canonical"),
    [
        ("Bengaluru", "Bangalore"),
        ("Madras", "Chennai"),
        ("Gurgaon", "Gurugram"),
        ("Trivandrum", "Thiruvananthapuram"),
        ("Cochin", "Kochi"),
        ("Allahabad", "Prayagraj"),
        ("Banaras", "Varanasi"),
        ("Baroda", "Vadodara"),
        ("Belgaum", "Belagavi"),
        ("Mysore", "Mysuru"),
        ("Mangalore", "Mangaluru"),
        ("Trichy", "Tiruchirappalli"),
    ],
)
def test_common_indian_city_aliases_are_normalized(alias, canonical):
    class Provider:
        def search_stations(self, query, limit=10):
            assert query == canonical
            return [
                {
                    "code": "TEST",
                    "name": canonical,
                    "city": canonical,
                    "isActive": True,
                }
            ]

    assert resolve_station(Provider(), alias)["name"] == canonical


@pytest.mark.parametrize(
    "state",
    [
        "Bihar",
        "Rajasthan",
        "Uttar Pradesh",
        "Maharashtra",
        "West Bengal",
        "Tamil Nadu",
        "Karnataka",
        "Assam",
        "Orissa",
        "Pondicherry",
    ],
)
def test_state_or_union_territory_input_requires_a_city_or_station(state):
    class Provider:
        def search_stations(self, query, limit=10):
            raise AssertionError("state-only input must be rejected before API call")

    with pytest.raises(ValueError, match="state/UT"):
        resolve_station(Provider(), state)


def test_goa_city_alias_resolves_to_madgaon_not_gohad_road():
    class Provider:
        def search_stations(self, query, limit=10):
            assert query == "Madgaon"
            return [
                {
                    "code": "MAO",
                    "name": "Madgaon",
                    "city": "Madgaon",
                    "isActive": True,
                }
            ]

    assert resolve_station(Provider(), "Goa")["code"] == "MAO"


def test_north_goa_alias_resolves_to_thivim():
    class Provider:
        def search_stations(self, query, limit=10):
            assert query == "Thivim"
            return [
                {
                    "code": "THVM",
                    "name": "Thivim",
                    "city": "Thivim",
                    "isActive": True,
                }
            ]

    assert resolve_station(Provider(), "North Goa")["code"] == "THVM"


def test_city_prefix_resolves_unique_main_station_when_city_metadata_missing():
    class Provider:
        def search_stations(self, query, limit=10):
            assert query == "Pune"
            return [
                {"code": "PUNE", "name": "Pune Jn", "city": None},
                {"code": "HDP", "name": "Hadapsar", "city": None},
            ]

    assert resolve_station(Provider(), "Pune")["code"] == "PUNE"


def test_coincidentally_matching_station_code_is_not_used_for_city_name():
    class Provider:
        def search_stations(self, query, limit=10):
            assert query == "Madgaon"
            return [
                {"code": "MAO", "name": "Madgaon", "city": "Madgaon"}
            ]

    assert resolve_station(Provider(), "Goa")["name"] == "Madgaon"

def test_station_resolver_rejects_ambiguous_matches():
    class Provider:
        def search_stations(self, query, limit=10):
            return [
                {"code": "FAN", "name": "Fatehnagar", "city": "Rajasthan"},
                {"code": "FNB", "name": "Fatehnagar", "city": "Telangana"},
            ]

    with pytest.raises(ValueError, match="Multiple stations"):
        resolve_station(Provider(), "Fatehnagar")


@pytest.mark.parametrize("value", ["new delhi/..", "", "x" * 101])
def test_station_resolver_rejects_invalid_queries(value):
    class Provider:
        def search_stations(self, query, limit=10):
            raise AssertionError("invalid query must be rejected before API call")

    with pytest.raises(ValueError):
        resolve_station(Provider(), value)


def test_missing_api_key_returns_safe_error(monkeypatch):
    monkeypatch.delenv("RAILRADAR_API_KEY", raising=False)
    with TrainAgent(api_key="") as agent:
        result = agent.run("Pune", "Delhi", date.today() + timedelta(days=1))
    assert result["status"] == "error"
    assert result["warnings"] == ["RAILRADAR_API_KEY set nahi hai"]


@pytest.mark.parametrize(
    "placeholder",
    ["your_railradar_api_key_here", "replace_me", "your_api_key"],
)
def test_placeholder_api_keys_are_rejected_without_network(placeholder, monkeypatch):
    monkeypatch.setenv("RAILRADAR_API_KEY", placeholder)
    with TrainAgent() as agent:
        result = agent.run(
            "Pune", "Delhi", date.today() + timedelta(days=1)
        )
    assert result["status"] == "error"
    assert result["warnings"] == ["Valid RAILRADAR_API_KEY set nahi hai"]


def test_same_station_is_rejected():
    calls = {"count": 0}

    def handler(_request):
        calls["count"] += 1
        return httpx.Response(401, json={"success": False, "data": {}})

    client = httpx.Client(transport=httpx.MockTransport(handler))
    with TrainAgent("test-secret", client) as agent:
        result = agent.run("Pune", "PUNE", date.today() + timedelta(days=1))

    assert result["status"] == "error"
    assert "same station" in result["warnings"][0].casefold()
    assert calls["count"] == 0


def test_invalid_limits_are_rejected():
    with TrainAgent("test-secret") as agent:
        result = agent.run(
            "Pune", "Delhi", date.today() + timedelta(days=1), fares=-1
        )
    assert result["status"] == "error"


def test_server_error_retries_once():
    calls = {"count": 0}

    def handler(_request):
        calls["count"] += 1
        return httpx.Response(503, json={"success": False, "data": {}})

    client = httpx.Client(transport=httpx.MockTransport(handler))
    with TrainAgent("test-secret", client) as agent:
        result = agent.run("Pune", "Delhi", date.today() + timedelta(days=1))
    assert result["status"] == "error"
    assert calls["count"] == 2



def test_fare_lookup_uses_requested_station_codes_not_train_terminal_codes():
    class Provider:
        api_key = "test-secret"

        def __init__(self):
            self.fare_route = None

        def search_stations(self, query, limit=10):
            if query == "Pune":
                return [{"code": "PUNE", "name": "Pune Jn", "city": "Pune"}]
            return [{"code": "THVM", "name": "Thivim", "city": "Thivim"}]

        def search_trains(self, origin, destination, journey_date):
            assert (origin, destination) == ("PUNE", "THVM")
            return {"trains": [row("12345", 100)]}

        def get_fare(self, number, source, destination, journey_date, travel_class):
            self.fare_route = (source, destination)
            return {"breakdown": {"totalFare": "500"}}

    provider = Provider()
    with TrainAgent(provider=provider) as agent:
        result = agent.run(
            "Pune", "Thivim", date.today() + timedelta(days=1), fares=1
        )

    assert result["status"] == "success"
    assert result["trains"][0]["fare"] == 500
    assert provider.fare_route == ("PUNE", "THVM")


def test_malformed_train_rows_are_skipped():
    body = {"success": True, "data": {"trains": [None, {}, row("12345", 90)]}}

    def handler(request):
        if request.url.path.endswith("/lookup/search/stations"):
            query = request.url.params["q"].casefold()
            data = [{"code": "PUNE", "name": "Pune Jn", "city": "Pune"}] if query == "pune" else [{"code": "NDLS", "name": "New Delhi", "city": "Delhi"}]
            return httpx.Response(200, json={"success": True, "data": data})
        return httpx.Response(200, json=body)

    client = httpx.Client(transport=httpx.MockTransport(handler))
    with TrainAgent("test-secret", client) as agent:
        result = agent.run("Pune", "Delhi", date.today() + timedelta(days=1))
    assert [train["number"] for train in result["trains"]] == ["12345"]


def test_station_board_fallback_finds_train_through_intermediate_station():
    journey_day = date.today() + timedelta(days=10)
    weekday = journey_day.strftime("%a").lower()[:3]

    class Provider:
        api_key = "test-secret"

        def search_stations(self, query, limit=10):
            if query == "Pune":
                return [{"code": "PUNE", "name": "Pune Jn", "city": "Pune"}]
            return [{"code": "THVM", "name": "Thivim", "city": "Thivim"}]

        def search_trains(self, origin, destination, requested_day):
            assert (origin, destination) == ("PUNE", "THVM")
            return {"trains": []}

        def get_station_trains(self, station_code):
            if station_code == "PUNE":
                return {"trains": [{
                    "train": {"number": "17380", "name": "Goa Express", "runDays": [weekday]},
                    "stop": {"sequence": 10, "departure": "17:10", "departureDay": 1},
                }]}
            assert station_code == "THVM"
            return {"trains": [{
                "train": {"number": "17380", "name": "Goa Express"},
                "stop": {"sequence": 25, "arrival": "05:40", "arrivalDay": 2},
            }]}

        def get_fare(self, number, source, destination, requested_day, travel_class):
            assert (number, source, destination) == ("17380", "PUNE", "THVM")
            return {"breakdown": {"totalFare": "900"}}

    with TrainAgent(provider=Provider()) as agent:
        result = agent.run("Pune", "Thivim", journey_day, fares=1)

    assert result["status"] == "success"
    assert result["trains"][0]["number"] == "17380"
    assert result["trains"][0]["from"] == "PUNE"
    assert result["trains"][0]["to"] == "THVM"
    assert result["trains"][0]["duration"] == "12h 30m"
    assert result["trains"][0]["fare"] == 900
    assert any("Intermediate-station" in warning for warning in result["warnings"])


def test_station_board_fallback_rejects_reversed_or_non_operating_trains():
    journey_day = date.today() + timedelta(days=10)

    class Provider:
        api_key = "test-secret"

        def search_stations(self, query, limit=10):
            return [{"code": "PUNE", "name": "Pune Jn"}] if query == "Pune" else [
                {"code": "THVM", "name": "Thivim"}
            ]

        def search_trains(self, origin, destination, requested_day):
            return {"trains": []}

        def get_station_trains(self, station_code):
            if station_code == "PUNE":
                return {"trains": [
                    {
                        "train": {"number": "11111", "name": "Wrong direction", "runDays": ["mon","tue","wed","thu","fri","sat","sun"]},
                        "stop": {"sequence": 20, "departure": "10:00", "departureDay": 1},
                    },
                    {
                        "train": {"number": "22222", "name": "Not running", "runDays": ["never"]},
                        "stop": {"sequence": 1, "departure": "10:00", "departureDay": 1},
                    },
                ]}
            return {"trains": [
                {
                    "train": {"number": "11111", "name": "Wrong direction"},
                    "stop": {"sequence": 10, "arrival": "12:00", "arrivalDay": 1},
                },
                {
                    "train": {"number": "22222", "name": "Not running"},
                    "stop": {"sequence": 2, "arrival": "12:00", "arrivalDay": 1},
                },
            ]}

    with TrainAgent(provider=Provider()) as agent:
        result = agent.run("Pune", "Thivim", journey_day, fares=0)

    assert result["status"] == "no_results"
    assert result["trains"] == []


def test_fare_api_error_is_reported_and_general_quota_is_explicit():
    requested_fare_params = {}

    def handler(request):
        if request.url.path.endswith("/lookup/search/stations"):
            query = request.url.params["q"].casefold()
            data = (
                [{"code": "PUNE", "name": "Pune Jn", "city": "Pune"}]
                if query == "pune"
                else [{"code": "MAO", "name": "Madgaon Jn", "city": "Madgaon"}]
            )
            return httpx.Response(200, json={"success": True, "data": data})
        if "/trains/between/" in request.url.path:
            return httpx.Response(
                200,
                json={"success": True, "data": {"trains": [row("22150", 655)]}},
            )
        requested_fare_params.update(dict(request.url.params))
        return httpx.Response(
            403,
            json={
                "success": False,
                "error": {
                    "code": "FORBIDDEN",
                    "message": "Fare endpoint is not enabled for this subscription",
                },
                "meta": {"traceId": "test-trace-id"},
            },
        )

    client = httpx.Client(transport=httpx.MockTransport(handler))
    with TrainAgent("test-secret", client) as agent:
        result = agent.run(
            "Pune",
            "Goa",
            date.today() + timedelta(days=10),
            travel_class="3A",
            fares=1,
        )

    assert requested_fare_params["source"] == "PUNE"
    assert requested_fare_params["destination"] == "MAO"
    assert requested_fare_params["classCode"] == "3A"
    assert requested_fare_params["quotaCode"] == "GN"
    assert any("FORBIDDEN" in warning for warning in result["warnings"])
    assert any("test-trace-id" in warning for warning in result["warnings"])
    assert "test-secret" not in str(result)



def test_agent_uses_public_listed_fare_when_railradar_fare_is_forbidden():
    from train_agent.provider import RailRadarError

    class Provider:
        api_key = "test-secret"

        def search_stations(self, query, limit=10):
            return [{"code": "PUNE", "name": "Pune Jn"}] if query == "Pune" else [
                {"code": "MAO", "name": "Madgaon"}
            ]

        def search_trains(self, origin, destination, requested_day):
            return {"trains": [row("12780", 750)]}

        def get_fare(self, *args):
            raise RailRadarError("PLAN_UPGRADE_REQUIRED")

        def get_public_fares(self, origin, destination, requested_day, passengers=1):
            assert (origin, destination, passengers) == ("Pune", "Goa", 1)
            assert requested_day == (date.today() + timedelta(days=10)).isoformat()
            return {
                "12780:3A": {
                    "amount": 990,
                    "fare_type": "listed",
                    "source": "ConfirmTkt",
                    "source_url": "https://www.confirmtkt.com/",
                    "read_at": "2026-12-27T10:00:00+05:30",
                    "data_status": "live",
                    "booking_links": [],
                    "attribution": "Data via Yaanmitra",
                    "price_note": "3A WL 12",
                }
            }

    with TrainAgent(provider=Provider()) as agent:
        result = agent.run(
            "Pune", "Goa", date.today() + timedelta(days=10), fares=1
        )

    train = result["trains"][0]
    assert train["fare"] == 990
    assert train["fare_source"] == "ConfirmTkt"
    assert train["fare_type"] == "listed"
    assert train["fare_data_status"] == "live"
    assert train["fare_attribution"] == "Data via Yaanmitra"


def test_public_fare_lookup_uses_requested_passenger_count():
    from train_agent.provider import RailRadarError

    class Provider:
        api_key = "test-secret"

        def search_stations(self, query, limit=10):
            return [{"code": "PUNE", "name": "Pune Jn"}] if query == "Pune" else [{"code": "MAO", "name": "Madgaon"}]

        def search_trains(self, origin, destination, requested_day):
            return {"trains": [row("12780", 750)]}

        def get_fare(self, *args):
            raise RailRadarError("PLAN_UPGRADE_REQUIRED")

        def get_public_fares(self, origin, destination, requested_day, passengers=1):
            assert passengers == 4
            return {"12780:3A": {"amount": 2400, "passengers": 4, "journey_date": requested_day, "travel_class": "3A", "source": "ConfirmTkt"}}

    with TrainAgent(provider=Provider()) as agent:
        result = agent.run("Pune", "Goa", date.today() + timedelta(days=10), fares=1, passengers=4)

    assert result["trains"][0]["fare"] == 2400
    assert result["trains"][0]["fare_passengers"] == 4


def test_train_request_rejects_more_than_six_passengers_and_boolean():
    from train_agent.agent import TrainRequest

    with pytest.raises(ValidationError):
        TrainRequest(origin="Pune", destination="Goa", day=date.today() + timedelta(days=1), passengers=7)
    with pytest.raises(ValidationError):
        TrainRequest(origin="Pune", destination="Goa", day=date.today() + timedelta(days=1), passengers=True)
