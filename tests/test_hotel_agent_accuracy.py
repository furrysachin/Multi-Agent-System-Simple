from __future__ import annotations

import json
from pathlib import Path

import pytest

from hotel_agent.agent import HotelAgent
from hotel_agent.keenable_provider import KeenableHotelProvider

GOLDENS = Path("evals/hotel_golden.jsonl")


def test_golden_file_executes_real_verifier_for_every_case():
    rows = [json.loads(line) for line in GOLDENS.read_text(encoding="utf-8").splitlines() if line.strip()]
    assert len(rows) >= 25
    agent = HotelAgent(search_client=object(), llm_client=object())
    for case in rows:
        state = {
            "request": case["request"],
            "pages": case["pages"],
            "candidates": case["model_output"]["hotels"],
            "attempts": 1,
            "warnings": [],
        }
        result = agent._verify(state)["response"]
        actual = {
            "status": result["status"],
            "hotels": [
                {
                    "name": h["name"],
                    "nightly_price": h["nightly_price"],
                    "currency": h["currency"],
                    "starting_price": h["starting_price"],
                    "starting_price_currency": h["starting_price_currency"],
                    "rating": h["rating"],
                    "image_url": h["image_url"],
                    "estimated_stay_total": h["estimated_stay_total"],
                    "verification": h["verification"],
                }
                for h in result["hotels"]
            ],
        }
        assert actual == case["expected"], case["id"]


@pytest.mark.parametrize(
    ("quote", "price", "expected"),
    [
        ("Palm Bay Hotel costs INR 4200 per night.", 200, False),
        ("Palm Bay Hotel costs INR 4200 per night.", 4200, True),
        ("Palm Bay Hotel costs INR 3000 to INR 5000 per night.", 3000, False),
        ("Palm Bay Hotel starts from INR 3000 per night.", 3000, False),
        ("Palm Bay Hotel is near Ocean Stay which costs INR 4200 per night.", 4200, False),
    ],
)
def test_price_parser_uses_exact_property_amount_and_rejects_ranges(quote, price, expected):
    assert HotelAgent._price_supported([quote], price, "Palm Bay Hotel") is expected


@pytest.mark.parametrize(
    ("quote", "rating", "expected"),
    [
        ("Palm Bay Hotel rating is 4.2 out of 5.", 2, False),
        ("Palm Bay Hotel rating is 4.2 out of 5.", 4.2, True),
    ],
)
def test_rating_parser_binds_numeric_value_to_scale(quote, rating, expected):
    assert HotelAgent._rating_supported([quote], rating, "out of 5", "Palm Bay Hotel") is expected


def test_known_goa_locality_does_not_require_literal_country_word():
    assert HotelAgent._destination_supported(
        "Palm Bay Hotel, Candolim, Goa", "Goa", "India"
    )


def test_genoa_and_wrong_country_are_rejected():
    assert not HotelAgent._destination_supported("Hotel in Genoa, Italy", "Goa", "India")
    assert not HotelAgent._destination_supported("Hotel in Goa, Portugal", "Goa", "India")


@pytest.mark.parametrize(("text", "expected"), [("₹4,200", "INR"), ("Rs. 4200", "INR"), ("INR 4200", "INR")])
def test_rupee_currency_symbols_are_normalized(text, expected):
    assert HotelAgent._currency_from_text(text) == expected


def test_stay_total_accounts_for_rooms_assumption():
    assert HotelAgent._stay_total(4200, nights=5, travelers=3) == 42000


def test_page_heading_can_supply_name_only_for_single_property_page():
    page = {"title": "Palm Bay Hotel", "content": "Rooms from INR 3000 per night."}
    candidate = {"name": "Palm Bay Hotel", "nightly_price": 3000, "currency": "INR"}
    assert HotelAgent._page_scoped_evidence(page, candidate)["price_type"] == "starting"


def test_page_image_is_passed_through_only_for_single_property_page():
    image = "https://hotel.example/palm.jpg"
    single = {"title": "Palm Bay Hotel", "content": "Palm Bay Hotel, Goa", "image": image}
    multiple = {"title": "Hotels in Goa", "content": "Palm Bay Hotel and Ocean Stay", "image": image}
    assert HotelAgent._page_image(single, "Palm Bay Hotel") == image
    assert HotelAgent._page_image(multiple, "Palm Bay Hotel") is None


def test_provider_does_not_swallow_auth_or_credit_errors():
    class Tool:
        def invoke(self, args):
            return "ERROR 402 insufficient_credits"

    provider = KeenableHotelProvider(search_tool=Tool(), fetch_tool=Tool())
    with pytest.raises(Exception, match="402|insufficient_credits"):
        provider.search("hotels in Candolim Goa")


def test_provider_retries_429_once_using_retry_after(monkeypatch):
    calls = {"count": 0, "sleep": []}

    class Tool:
        def invoke(self, args):
            calls["count"] += 1
            if calls["count"] == 1:
                return "ERROR 429 rate_limit_per_second Retry-After: 0"
            return []

    monkeypatch.setattr("hotel_agent.keenable_provider.time.sleep", lambda n: calls["sleep"].append(n))
    provider = KeenableHotelProvider(search_tool=Tool(), fetch_tool=Tool())
    assert provider.search("hotels in Candolim Goa") == []
    assert calls["count"] == 2
    assert calls["sleep"] == [0]


def test_query_planner_uses_short_destination_queries_without_origin_dates_or_party_size():
    agent = HotelAgent(search_client=object(), llm_client=object())
    state = agent._plan_queries({"request": {
        "origin": "Pune", "destination": "Goa", "country": "India",
        "start_date": "2027-01-05", "end_date": "2027-01-10", "travelers": 2,
    }})
    queries = state["queries"]
    assert 2 <= len(queries) <= 3
    joined = " ".join(queries).casefold()
    assert "candolim" in joined or "goa" in joined
    assert all(term not in joined for term in ["pune", "2027-01", "travelers", "2 people"])


def test_retry_is_suppressed_for_rate_limit_and_missing_credits():
    agent = HotelAgent(search_client=object(), llm_client=object())
    assert agent._after_verify({"warnings": ["Search provider error: HTTP 429 rate limit"], "attempts": 1, "response": {"status": "error"}}) == "finish"
    assert agent._after_verify({"warnings": ["Search provider error: HTTP 402 insufficient_credits"], "attempts": 1, "response": {"status": "error"}}) == "finish"

def test_provider_does_not_retry_401_or_402():
    for status in (401, 402):
        calls = {"count": 0}

        class Tool:
            def invoke(self, args):
                calls["count"] += 1
                return f"ERROR {status} {'unauthorized' if status == 401 else 'insufficient_credits'}"

        provider = KeenableHotelProvider(search_tool=Tool(), fetch_tool=Tool())
        with pytest.raises(Exception, match=str(status)):
            provider.search("hotels in Goa")
        assert calls["count"] == 1


def test_second_attempt_merges_without_replacing_better_first_result():
    agent = HotelAgent(search_client=object(), llm_client=object())
    first = {
        "name": "Palm Bay Hotel", "nightly_price": 4200, "currency": "INR",
        "rating": 4.2, "image_url": "https://hotel.example/palm.jpg",
        "area": "Candolim", "estimated_stay_total": 21000,
        "verification": "verified", "missing_fields": [], "evidence_quotes": [],
    }
    weaker = {
        "name": "Palm Bay Hotel", "nightly_price": None, "currency": None,
        "rating": None, "image_url": None, "area": None,
        "estimated_stay_total": None, "verification": "partial",
        "missing_fields": ["area", "nightly_price", "currency", "rating", "image_url"],
        "evidence_quotes": [],
    }
    state = {
        "response": {"status": "partial", "hotels": [weaker], "warnings": [], "attempts": 2},
        "fallback_response": {"status": "success", "hotels": [first], "warnings": [], "attempts": 1},
        "attempts": 2,
    }
    merged = agent._merge_rank(state)["response"]["hotels"][0]
    assert merged["nightly_price"] == 4200
    assert merged["rating"] == 4.2
    assert merged["verification"] == "verified"


def test_retry_only_when_no_hotels_or_no_prices():
    agent = HotelAgent(search_client=object(), llm_client=object())
    priced = {"attempts": 1, "warnings": [], "response": {"hotels": [{"nightly_price": 4200}]}}
    unpriced = {"attempts": 1, "warnings": [], "response": {"hotels": [{"nightly_price": None}]}}
    empty = {"attempts": 1, "warnings": [], "response": {"hotels": []}}
    assert agent._after_verify(priced) == "finish"
    assert agent._after_verify(unpriced) == "retry"
    assert agent._after_verify(empty) == "retry"

def test_property_counter_does_not_count_name_suffixes_as_other_hotels():
    assert HotelAgent._property_mentions("Palm Bay Hotel in Candolim") == {"palm bay hotel"}
    assert HotelAgent._property_mentions("Palm Bay Hotel and Ocean Stay") == {"palm bay hotel", "ocean stay"}

def test_from_price_is_labelled_starting_not_nightly():
    quote = "Palm Bay Hotel starts from INR 3000 per night."
    assert HotelAgent._starting_price_supported([quote], 3000, "Palm Bay Hotel")
    assert not HotelAgent._price_supported([quote], 3000, "Palm Bay Hotel")

def test_destination_state_aliases_are_accepted():
    assert HotelAgent._destination_supported("Palm Bay Hotel, Rajasthan", "Jaipur", "India")
    assert HotelAgent._destination_supported("Mountain Inn, Himachal Pradesh", "Manali", "India")

def test_provider_does_not_retry_public_domain_requires_api_key():
    calls = {"count": 0}

    class Tool:
        def invoke(self, args):
            calls["count"] += 1
            return "ERROR 429 public_domain_requires_api_key Retry-After: 0"

    provider = KeenableHotelProvider(search_tool=Tool(), fetch_tool=Tool())
    with pytest.raises(Exception, match="public_domain_requires_api_key"):
        provider.search("hotels in Goa")
    assert calls["count"] == 1


def test_fetch_page_surfaces_embedded_page_error():
    class Tool:
        def invoke(self, args):
            return {"results": [{"url": args["url"], "error": {
                "status": 422, "code": "target_paywalled", "message": "page is paywalled"
            }}]}

    provider = KeenableHotelProvider(search_tool=Tool(), fetch_tool=Tool())
    with pytest.raises(Exception, match="target_paywalled"):
        provider.fetch_page("https://hotel.example/page")

def test_provider_preserves_timeout_error_string():
    class Tool:
        def invoke(self, args):
            return "ERROR timeout: upstream request timed out"

    provider = KeenableHotelProvider(search_tool=Tool(), fetch_tool=Tool())
    with pytest.raises(Exception, match="timeout"):
        provider.search("hotels in Goa")
