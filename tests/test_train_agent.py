import json
from datetime import date, timedelta
from pathlib import Path

import httpx
import pytest

from train_agent import TrainAgent, station_code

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
        if request.url.path.endswith("/fare"):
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


def test_station_code_accepts_city_and_station_codes():
    assert station_code("Delhi") == "NDLS"
    assert station_code("nzm") == "NZM"


@pytest.mark.parametrize("value", ["new delhi/..", "", "a"])
def test_station_code_rejects_invalid_values(value):
    with pytest.raises(ValueError):
        station_code(value)


def test_missing_api_key_returns_safe_error(monkeypatch):
    monkeypatch.delenv("RAILRADAR_API_KEY", raising=False)
    with TrainAgent(api_key="") as agent:
        result = agent.run("Pune", "Delhi", date.today() + timedelta(days=1))
    assert result["status"] == "error"
    assert result["warnings"] == ["RAILRADAR_API_KEY set nahi hai"]


def test_same_station_is_rejected():
    with TrainAgent("test-secret") as agent:
        result = agent.run("Pune", "PUNE", date.today() + timedelta(days=1))
    assert result["status"] == "error"
    assert "same station" in result["warnings"][0]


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


def test_malformed_train_rows_are_skipped():
    body = {"success": True, "data": {"trains": [None, {}, row("12345", 90)]}}
    client = httpx.Client(
        transport=httpx.MockTransport(
            lambda _request: httpx.Response(200, json=body)
        )
    )
    with TrainAgent("test-secret", client) as agent:
        result = agent.run("Pune", "Delhi", date.today() + timedelta(days=1))
    assert [train["number"] for train in result["trains"]] == ["12345"]
