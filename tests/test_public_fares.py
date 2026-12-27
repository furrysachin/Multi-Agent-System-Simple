from __future__ import annotations

import httpx

from train_agent.public_fares import YaanmitraFareProvider


def test_yaanmitra_extracts_class_fare_and_source_metadata():
    payload = {
        "date": "2027-01-03",
        "passengers": 1,
        "data": "live",
        "readAt": "2026-12-27T10:00:00+05:30",
        "attribution": "Data via Yaanmitra",
        "modes": [{
            "mode": "train",
            "options": [{
                "title": "Goa Express (12780)",
                "fare": "listed",
                "priceNote": "3A WL 12",
                "source": {
                    "name": "ConfirmTkt",
                    "url": "https://www.confirmtkt.com/trains/pune-to-goa-train-tickets",
                },
                "readAt": "2026-12-27T09:59:00+05:30",
                "classes": [
                    {"name": "3A", "price": 990},
                    {"name": "SL", "price": 385},
                ],
                "bookingLinks": [{"label": "ConfirmTkt", "url": "https://www.confirmtkt.com/"}],
            }],
        }],
    }

    def handler(request):
        assert request.url.path.endswith("/routes/Pune/Goa")
        assert request.url.params["date"] == "2027-01-03"
        assert request.url.params["passengers"] == "1"
        return httpx.Response(200, json=payload)

    client = httpx.Client(transport=httpx.MockTransport(handler))
    provider = YaanmitraFareProvider(client)
    fares = provider.fares_for_route("Pune", "Goa", "2027-01-03")

    fare = fares["name:goaexpress:3A"]
    assert fare["amount"] == 990
    assert fare["fare_type"] == "listed"
    assert fare["source"] == "ConfirmTkt"
    assert fare["data_status"] == "live"
    assert fare["journey_date"] == "2027-01-03"
    assert "12780:SL" in fares
    assert fare["attribution"] == "Data via Yaanmitra"
    assert fare["price_note"] == "3A WL 12"
    assert fares["12780:SL"]["price_note"] is None


def test_yaanmitra_rejects_wrong_date():
    client = httpx.Client(
        transport=httpx.MockTransport(
            lambda request: httpx.Response(200, json={
                "date": "2027-01-02",
                "modes": [],
            })
        )
    )
    provider = YaanmitraFareProvider(client)
    try:
        provider.fares_for_route("Pune", "Goa", "2027-01-03")
    except ValueError as exc:
        assert "does not match" in str(exc)
    else:
        raise AssertionError("date mismatch must not be accepted")
