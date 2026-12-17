"""Tests for prompt evidence size and preservation."""

import json

from travel_planner.prompt_context import compact_prompt_context


def test_compact_context_preserves_provider_status_and_offer_fields():
    payload = {
        "public_hotel_offers": {
            "status": "public_hotel_results",
            "currency": "INR",
            "hotels": [
                {
                    "name": "Example Hotel",
                    "price": 4200,
                    "check_in": "2027-01-10",
                    "booking_url": "https://example.com/book",
                    "description": "x" * 5000,
                }
            ],
        }
    }

    compacted = compact_prompt_context(payload)
    decoded = json.loads(compacted)

    hotel = decoded["public_hotel_offers"]["hotels"][0]
    assert decoded["public_hotel_offers"]["status"] == "public_hotel_results"
    assert hotel["name"] == "Example Hotel"
    assert hotel["price"] == 4200
    assert hotel["check_in"] == "2027-01-10"
    assert hotel["booking_url"] == "https://example.com/book"
    assert len(hotel["description"]) < 800


def test_compact_context_has_a_hard_size_limit():
    payload = {f"provider_{i}": {"results": [{"text": "evidence " * 2000} for _ in range(20)]} for i in range(30)}
    compacted = compact_prompt_context(payload, max_chars=24000)

    assert len(compacted) <= 24000
    assert "evidence" in compacted


def test_compact_context_handles_none_and_plain_text():
    assert compact_prompt_context(None) == "null"
    assert compact_prompt_context("simple evidence") == '"simple evidence"'
