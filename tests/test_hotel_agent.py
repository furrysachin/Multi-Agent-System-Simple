from __future__ import annotations

from datetime import date, timedelta

import httpx
import pytest

from hotel_agent.agent import HotelAgent, parse_hotel
from hotel_agent.models import HotelRequest
from hotel_agent.serpapi_provider import SerpApiError, SerpApiHotelProvider


def make_request(**overrides):
    check_in = date.today() + timedelta(days=30)
    data = {
        "origin": "Pune", "destination": "Goa", "country": "India",
        "start_date": check_in, "end_date": check_in + timedelta(days=3),
        "travelers": 2,
    }
    data.update(overrides)
    return HotelRequest(**data)


def property_row(name="Palm Bay Hotel", **overrides):
    row = {
        "name": name, "rate_per_night": {"extracted_lowest": 4000},
        "total_rate": {"extracted_lowest": 12000}, "overall_rating": 4.4,
        "reviews": 120, "extracted_hotel_class": 4,
        "amenities": ["Free Wi-Fi", "Pool"],
        "images": [{"thumbnail": "https://images.example/hotel.jpg"}],
        "link": "https://booking.example/hotel",
        "gps_coordinates": {"latitude": 15.5, "longitude": 73.8},
    }
    row.update(overrides)
    return row


class FakeProvider:
    def __init__(self, *responses):
        self.responses = list(responses)
        self.requests = []

    def search(self, request):
        self.requests.append(request)
        value = self.responses.pop(0)
        if isinstance(value, Exception):
            raise value
        return value


def test_provider_sends_google_hotels_parameters():
    captured = {}
    def handler(request):
        captured.update(dict(request.url.params))
        return httpx.Response(200, json={"properties": []})
    client = httpx.Client(transport=httpx.MockTransport(handler))
    provider = SerpApiHotelProvider("test-secret", client)
    request = make_request(max_nightly_price=5000)
    provider.search(request)
    assert captured["engine"] == "google_hotels"
    assert captured["q"] == "hotels in Goa, India"
    assert captured["check_in_date"] == request.start_date.isoformat()
    assert captured["check_out_date"] == request.end_date.isoformat()
    assert captured["adults"] == "2"
    assert captured["currency"] == "INR"
    assert captured["max_price"] == "5000"
    assert captured["api_key"] == "test-secret"


def test_provider_requires_api_key(monkeypatch):
    monkeypatch.delenv("SERPAPI_API_KEY", raising=False)
    with pytest.raises(SerpApiError, match="not configured"):
        SerpApiHotelProvider().search(make_request())


@pytest.mark.parametrize(("status", "retryable", "message"), [
    (401, False, "authentication"), (403, False, "authentication"),
    (429, False, "limit"), (503, True, "temporary"),
])
def test_provider_handles_http_status(status, retryable, message):
    client = httpx.Client(transport=httpx.MockTransport(
        lambda request: httpx.Response(status, json={})
    ))
    provider = SerpApiHotelProvider("test-secret", client)
    with pytest.raises(SerpApiError) as exc:
        provider.search(make_request())
    assert exc.value.retryable is retryable
    assert message in str(exc.value)


def test_provider_does_not_leak_api_key():
    client = httpx.Client(transport=httpx.MockTransport(
        lambda request: httpx.Response(401, json={})
    ))
    with pytest.raises(SerpApiError) as exc:
        SerpApiHotelProvider("do-not-leak", client).search(make_request())
    assert "do-not-leak" not in str(exc.value)


def test_provider_handles_invalid_json():
    client = httpx.Client(transport=httpx.MockTransport(
        lambda request: httpx.Response(200, text="not-json")
    ))
    with pytest.raises(SerpApiError, match="invalid JSON"):
        SerpApiHotelProvider("key", client).search(make_request())


def test_parse_hotel_normalizes_google_hotels_result():
    hotel = parse_hotel(property_row(), make_request())
    assert hotel is not None
    assert hotel.name == "Palm Bay Hotel"
    assert hotel.nightly_price == 4000
    assert hotel.stay_total == 12000
    assert hotel.rating == 4.4
    assert hotel.reviews == 120
    assert hotel.image_url == "https://images.example/hotel.jpg"
    assert hotel.source_url == "https://booking.example/hotel"
    assert hotel.latitude == 15.5


def test_parse_hotel_ignores_malformed_optional_fields():
    hotel = parse_hotel(property_row(
        images="not-a-list", amenities="not-a-list",
        gps_coordinates={"latitude": 999, "longitude": "west"},
        reviews="many", overall_rating=8.8, link="javascript:alert(1)",
    ), make_request())
    assert hotel is not None
    assert hotel.image_url is None
    assert hotel.amenities == []
    assert hotel.latitude is None and hotel.longitude is None
    assert hotel.reviews is None and hotel.rating is None
    assert hotel.source_url is None


def test_parse_hotel_rejects_missing_name():
    assert parse_hotel({"name": " "}, make_request()) is None


def test_agent_returns_ranked_deduplicated_hotels():
    provider = FakeProvider({"properties": [
        property_row("Low rating", overall_rating=3.2),
        property_row("Top rated", overall_rating=4.9),
        property_row("top rated", overall_rating=4.9),
    ]})
    result = HotelAgent(provider).run(make_request())
    assert result.status == "success"
    assert [hotel.name for hotel in result.hotels] == ["Top rated", "Low rating"]
    assert result.attempts == 1


def test_agent_filters_hotels_above_nightly_budget_and_missing_prices():
    provider = FakeProvider({"properties": [
        property_row("Within budget", rate_per_night={"extracted_lowest": 4500}),
        property_row("Over budget", rate_per_night={"extracted_lowest": 7000}),
        property_row("No price", rate_per_night=None),
    ]})
    result = HotelAgent(provider).run(make_request(max_nightly_price=5000))
    assert [hotel.name for hotel in result.hotels] == ["Within budget"]


def test_agent_marks_missing_evidence_as_partial():
    result = HotelAgent(FakeProvider({"properties": [property_row(link=None)]})).run(make_request())
    assert result.status == "partial"
    assert "source_url" in result.hotels[0].missing_fields


def test_agent_retries_one_temporary_provider_error():
    provider = FakeProvider(SerpApiError("temporary", True), {"properties": [property_row()]})
    result = HotelAgent(provider).run(make_request())
    assert result.status == "success"
    assert result.attempts == 2
    assert len(provider.requests) == 2


def test_agent_does_not_retry_authentication_or_quota_errors():
    for message in ("authentication failed", "request limit reached"):
        provider = FakeProvider(SerpApiError(message, False))
        result = HotelAgent(provider).run(make_request())
        assert result.status == "error"
        assert result.attempts == 1
        assert len(provider.requests) == 1


def test_agent_retries_unexpected_provider_exception_once():
    provider = FakeProvider(RuntimeError("unexpected"), {"properties": []})
    result = HotelAgent(provider).run(make_request())
    assert result.status == "no_results"
    assert result.attempts == 2


def test_agent_returns_no_results_for_empty_properties():
    result = HotelAgent(FakeProvider({"properties": []})).run(make_request())
    assert result.status == "no_results"
    assert result.hotels == []


def test_agent_rejects_past_checkin_without_api_call():
    provider = FakeProvider({"properties": []})
    old = date.today() - timedelta(days=1)
    result = HotelAgent(provider).run(make_request(start_date=old, end_date=old + timedelta(days=2)))
    assert result.status == "error"
    assert result.attempts == 0
    assert provider.requests == []


def test_request_rejects_invalid_date_range():
    with pytest.raises(ValueError, match="end_date"):
        make_request(start_date=date.today() + timedelta(days=5), end_date=date.today() + timedelta(days=4))


def test_request_rejects_invalid_traveler_count_and_currency():
    with pytest.raises(ValueError):
        make_request(travelers=0)
    with pytest.raises(ValueError):
        make_request(currency="rupees")
