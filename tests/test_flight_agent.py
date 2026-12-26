from __future__ import annotations

import json
from datetime import date, timedelta
from pathlib import Path

import httpx
import pytest
from pydantic import ValidationError

from flight_agent.agent import FlightAgent, parse_flight
from flight_agent.models import FlightRequest
from flight_agent.serpapi_provider import SerpApiError, SerpApiFlightProvider

GOLDEN_PATH = Path(__file__).parent.parent / "evals" / "flight_golden.jsonl"
GOLDENS = [
    json.loads(line)
    for line in GOLDEN_PATH.read_text(encoding="utf-8").splitlines()
    if line.strip()
]


def row(number, price, legs=1):
    leg = {
        "airline": "Example Air",
        "flight_number": number,
        "departure_airport": {"id": "PNQ", "time": "2027-03-03 10:10"},
        "arrival_airport": {"id": "GOI", "time": "2027-03-03 16:50"},
    }
    return {
        "flights": [leg.copy() for _ in range(legs)],
        "price": price,
        "total_duration": 820,
    }


def request(**extra):
    return {
        "departure_id": "PNQ",
        "arrival_id": "GOI",
        "outbound_date": date.today() + timedelta(days=30),
        **extra,
    }


class FakeProvider:
    def __init__(self, *responses):
        self.responses = list(responses)
        self.requests = []

    def search(self, req):
        self.requests.append(req)
        value = self.responses.pop(0)
        if isinstance(value, Exception):
            raise value
        return value


def agent(status=200, body=None):
    transport = httpx.MockTransport(
        lambda _: httpx.Response(status, json=body if body is not None else {})
    )
    client = httpx.Client(transport=transport)
    return FlightAgent(SerpApiFlightProvider("test-secret", client))


@pytest.mark.parametrize("case", GOLDENS, ids=lambda case: case["id"])
def test_golden_cases(case):
    body = {
        f"{key}_flights": [row(*values) for values in case.get(key, [])]
        for key in ("best", "other")
    }
    result = FlightAgent(FakeProvider(body)).run(request(**case.get("request", {})))
    assert result.status == case["expected"]["status"]
    assert [flight.segments[0].flight_number for flight in result.flights] == (
        case["expected"]["numbers"]
    )


def test_provider_sends_google_flights_parameters():
    captured = {}

    def handler(http_request):
        captured.update(dict(http_request.url.params))
        return httpx.Response(200, json={})

    client = httpx.Client(transport=httpx.MockTransport(handler))
    req = FlightRequest.model_validate(
        request(return_date=date.today() + timedelta(days=35), adults=2,
                max_price=25000, max_stops=0)
    )
    SerpApiFlightProvider("test-secret", client).search(req)
    assert captured["engine"] == "google_flights"
    assert captured["departure_id"] == "PNQ"
    assert captured["arrival_id"] == "GOI"
    assert captured["type"] == "1"
    assert captured["return_date"] == req.return_date.isoformat()
    assert captured["adults"] == "2"
    assert captured["currency"] == "INR"
    assert captured["max_price"] == "25000"
    assert captured["stops"] == "1"
    assert captured["api_key"] == "test-secret"


def test_provider_requires_api_key(monkeypatch):
    monkeypatch.delenv("SERPAPI_API_KEY", raising=False)
    with pytest.raises(SerpApiError, match="not configured"):
        SerpApiFlightProvider().search(FlightRequest.model_validate(request()))


@pytest.mark.parametrize(
    ("status", "retryable"),
    [(401, False), (403, False), (429, False), (503, True)],
)
def test_provider_handles_http_status(status, retryable):
    client = httpx.Client(
        transport=httpx.MockTransport(lambda _: httpx.Response(status, json={}))
    )
    with pytest.raises(SerpApiError) as exc:
        SerpApiFlightProvider("test-secret", client).search(
            FlightRequest.model_validate(request())
        )
    assert exc.value.retryable is retryable
    assert "test-secret" not in str(exc.value)


def test_provider_handles_invalid_json():
    client = httpx.Client(
        transport=httpx.MockTransport(lambda _: httpx.Response(200, text="not-json"))
    )
    with pytest.raises(SerpApiError, match="invalid JSON"):
        SerpApiFlightProvider("test-secret", client).search(
            FlightRequest.model_validate(request())
        )


def test_agent_retries_temporary_provider_error_once():
    provider = FakeProvider(
        SerpApiError("temporary", True),
        {"best_flights": [row("AI 101", 6000)]},
    )
    result = FlightAgent(provider).run(request())
    assert result.status == "success"
    assert result.attempts == 2
    assert len(provider.requests) == 2


@pytest.mark.parametrize("message", ["authentication failed", "quota reached"])
def test_agent_does_not_retry_non_retryable_error(message):
    provider = FakeProvider(SerpApiError(message, False))
    result = FlightAgent(provider).run(request())
    assert result.status == "error"
    assert result.attempts == 1
    assert len(provider.requests) == 1


def test_agent_retries_unexpected_provider_error_once():
    provider = FakeProvider(RuntimeError("private detail"), {"best_flights": []})
    result = FlightAgent(provider).run(request())
    assert result.status == "no_results"
    assert result.attempts == 2
    assert "private detail" not in result.model_dump_json()


def test_same_airport_is_rejected():
    result = FlightAgent(FakeProvider({})).run(request(arrival_id="PNQ"))
    assert result.status == "error"
    assert "ValidationError" in result.warnings[0]


def test_past_outbound_date_is_rejected_without_search():
    provider = FakeProvider({})
    past = date.today() - timedelta(days=1)
    result = FlightAgent(provider).run(request(outbound_date=past))
    assert result.status == "error"
    assert result.attempts == 0
    assert provider.requests == []


def test_request_rejects_invalid_iata_codes_and_dates():
    with pytest.raises(ValidationError):
        FlightRequest.model_validate(request(departure_id="PUNE"))
    with pytest.raises(ValidationError, match="return_date"):
        FlightRequest.model_validate(
            request(return_date=date.today() + timedelta(days=2),
                    outbound_date=date.today() + timedelta(days=3))
        )


def test_parser_drops_malformed_rows_and_preserves_layovers():
    item = row("AI 101", 6000)
    item["layovers"] = [{"id": "BOM", "duration": 95, "overnight": True}]
    item["flights"][0]["often_delayed_by_over_30_min"] = True
    flight = parse_flight(item, "INR")
    assert flight is not None
    assert flight.layovers == ["BOM 95 min overnight"]
    assert flight.often_delayed is True
    assert parse_flight({"price": 100, "flights": [{}], "total_duration": 10}, "INR") is None


def test_round_trip_warning_is_explicit():
    result = FlightAgent(FakeProvider({"best_flights": [row("AI 101", 6000)]})).run(
        request(return_date=date.today() + timedelta(days=35))
    )
    assert result.status == "success"
    assert any("outbound options only" in warning for warning in result.warnings)
