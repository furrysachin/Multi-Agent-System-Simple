from travel_planner.observability import normalize_llm_usage, summarize_provider_usage


def test_provider_usage_sums_reported_credits_and_calls():
    result = summarize_provider_usage({
        "flights": {"provider": "API.SH Skyscanner", "status": "public_fare_results", "credits_used": 1, "cached": False},
        "trains": {"provider": "API.SH Indian Railways", "status": "schedule_results", "credits_used": 5, "api_calls": 5},
        "weather": {"provider": "Open-Meteo", "status": "forecast"},
        "optional": {"provider": "Amadeus TEST", "status": "not_configured"},
    })
    assert result["provider_credits_used"] == 6
    assert result["provider_api_calls"] == 6
    assert len(result["provider_results"]) == 4


def test_provider_usage_does_not_invent_missing_credit_totals():
    result = summarize_provider_usage({"weather": {"provider": "Open-Meteo", "status": "forecast"}})
    assert result["provider_credits_used"] is None
    assert result["provider_api_calls"] == 0


def test_llm_usage_normalizes_openai_and_langchain_token_fields():
    assert normalize_llm_usage({
        "prompt_tokens": 120,
        "completion_tokens": 45,
        "total_tokens": 165,
    }) == {"input_tokens": 120, "output_tokens": 45, "total_tokens": 165}


def test_llm_usage_returns_none_when_provider_does_not_report_tokens():
    assert normalize_llm_usage(None) is None
