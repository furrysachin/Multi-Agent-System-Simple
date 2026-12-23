"""Unit tests for the FreeModel writer HTTP adapter."""
from langchain_core.messages import HumanMessage, SystemMessage
from travel_planner.writer import invoke_freemodel_writer


class FakeResponse:
    def __init__(self, payload, status_code=200, headers=None):
        self._payload, self.status_code, self.headers = payload, status_code, headers or {}

    def json(self):
        return self._payload


def test_writer_uses_openai_compatible_endpoint_and_normalizes_chat_response():
    calls = []

    def fake_post(url, **kwargs):
        calls.append((url, kwargs))
        return FakeResponse({
            "choices": [{"message": {"role": "assistant", "content": "Day 1: Red Fort"}}],
            "usage": {"prompt_tokens": 10, "completion_tokens": 8, "total_tokens": 18},
        })

    response, fallback, attempts = invoke_freemodel_writer(
        [SystemMessage(content="Plan carefully"), HumanMessage(content="Plan two days")],
        api_key="fm-test-key", base_url="https://freemodel.in/v1/",
        models=["deepseek-v4.1-flash-1017", "claude-haiku-5.5"],
        http_post=fake_post, sleep=lambda _: None,
    )
    assert response.content == "Day 1: Red Fort"
    assert response.response_metadata["token_usage"]["total_tokens"] == 18
    assert fallback is False and attempts == 1
    assert calls[0][0] == "https://freemodel.in/v1/chat/completions"
    assert calls[0][1]["json"]["stream"] is False
    assert calls[0][1]["json"]["messages"][0]["role"] == "system"
    assert calls[0][1]["json"]["messages"][1]["role"] == "user"
    assert calls[0][1]["headers"]["Authorization"] == "Bearer fm-test-key"


def test_writer_retries_rate_limit_once_using_retry_after():
    pauses = []
    responses = iter([
        FakeResponse({"error": {"code": "rate_limit_exceeded"}}, 429, {"Retry-After": "2"}),
        FakeResponse({"choices": [{"message": {"content": "Itinerary ready"}}]}),
    ])
    response, fallback, attempts = invoke_freemodel_writer(
        [HumanMessage(content="Plan two days")], api_key="fm-test-key",
        base_url="https://freemodel.in/v1", models=["deepseek-v4.1-flash-1017"],
        http_post=lambda *args, **kwargs: next(responses), sleep=pauses.append,
    )
    assert response.content == "Itinerary ready"
    assert fallback is False and attempts == 2
    assert pauses == [2.0]


def test_writer_fails_over_after_malformed_response_without_leaking_body():
    responses = iter([
        FakeResponse(": upstream error {private-body}", 200),
        FakeResponse({"choices": [{"message": {"content": "Fallback itinerary"}}]}),
    ])
    response, fallback, attempts = invoke_freemodel_writer(
        [HumanMessage(content="Plan two days")], api_key="fm-test-key",
        base_url="https://freemodel.in/v1",
        models=["deepseek-v4.1-flash-1017", "claude-haiku-5.5"],
        http_post=lambda *args, **kwargs: next(responses), sleep=lambda _: None,
    )
    assert response.content == "Fallback itinerary"
    assert fallback is True and attempts == 2


def test_writer_never_echoes_provider_error_body():
    responses = iter([FakeResponse({"error": {"code": "invalid_api_key", "message": "secret body"}}, 401)])
    try:
        invoke_freemodel_writer(
            [HumanMessage(content="Plan two days")], api_key="fm-test-key",
            base_url="https://freemodel.in/v1", models=["deepseek-v4.1-flash-1017"],
            http_post=lambda *args, **kwargs: next(responses), sleep=lambda _: None,
        )
    except RuntimeError as exc:
        assert "invalid_api_key" in str(exc)
        assert "secret body" not in str(exc)
    else:
        raise AssertionError("Expected writer failure")



def test_writer_retries_string_wrapped_gateway_error_object():
    pauses = []
    responses = iter([
        FakeResponse(': upstream failure {"error":{"message":"The model returned no answer this time."}}', 200),
        FakeResponse({"choices": [{"message": {"content": "Recovered itinerary"}}]}),
    ])
    response, fallback, attempts = invoke_freemodel_writer(
        [HumanMessage(content="Plan two days")], api_key="fm-test-key",
        base_url="https://freemodel.in/v1", models=["deepseek-v4.1-flash-1017"],
        http_post=lambda *args, **kwargs: next(responses), sleep=pauses.append,
    )
    assert response.content == "Recovered itinerary"
    assert fallback is False and attempts == 2
    assert pauses == [1.0]



def test_writer_retries_read_timeout_then_recovers_same_model():
    import requests

    pauses = []
    responses = iter([
        requests.ReadTimeout("upstream stalled"),
        FakeResponse({"choices": [{"message": {"content": "Recovered after timeout"}}]}),
    ])

    def fake_post(*args, **kwargs):
        item = next(responses)
        if isinstance(item, Exception):
            raise item
        return item

    response, fallback, attempts = invoke_freemodel_writer(
        [HumanMessage(content="Plan two days")], api_key="fm-test-key",
        base_url="https://freemodel.in/v1", models=["deepseek-v4.1-flash-1017"],
        http_post=fake_post, sleep=pauses.append,
    )
    assert response.content == "Recovered after timeout"
    assert fallback is False and attempts == 2
    assert pauses == [1.0]


def test_writer_fails_over_to_next_model_after_repeated_read_timeout():
    import requests

    pauses = []
    responses = iter([
        requests.ReadTimeout("primary stalled"),
        requests.ReadTimeout("primary stalled again"),
        FakeResponse({"choices": [{"message": {"content": "Fallback model response"}}]}),
    ])

    def fake_post(*args, **kwargs):
        item = next(responses)
        if isinstance(item, Exception):
            raise item
        return item

    response, fallback, attempts = invoke_freemodel_writer(
        [HumanMessage(content="Plan two days")], api_key="fm-test-key",
        base_url="https://freemodel.in/v1",
        models=["deepseek-v4.1-flash-1017", "claude-haiku-5.5"],
        http_post=fake_post, sleep=pauses.append,
    )
    assert response.content == "Fallback model response"
    assert fallback is True and attempts == 3
    assert pauses == [1.0]


def test_writer_streams_sse_deltas_incrementally():
    class StreamingResponse:
        status_code = 200
        headers = {}

        def iter_lines(self, decode_unicode=True):
            yield 'data: {"choices":[{"delta":{"content":"Day 1 "}}]}'
            yield 'data: {"choices":[{"delta":{"content":"Delhi"}}]}'
            yield 'data: [DONE]'

    emitted = []
    calls = []

    def fake_post(url, **kwargs):
        calls.append(kwargs)
        return StreamingResponse()

    response, fallback, attempts = invoke_freemodel_writer(
        [HumanMessage(content="Plan two days")],
        api_key="fm-test-key",
        base_url="https://freemodel.in/v1",
        models=["deepseek-v4.1-flash-1017"],
        http_post=fake_post,
        sleep=lambda _: None,
        on_token=emitted.append,
    )

    assert emitted == ["Day 1 ", "Delhi"]
    assert response.content == "Day 1 Delhi"
    assert fallback is False and attempts == 1
    assert calls[0]["json"]["stream"] is True
    assert calls[0]["stream"] is True


def test_writer_passes_json_mode_response_format_to_freemodel():
    calls = []
    def fake_post(url, **kwargs):
        calls.append(kwargs["json"])
        return FakeResponse({"choices": [{"message": {"content": '{"items":[]}'}}]})
    response, fallback, attempts = invoke_freemodel_writer(
        [HumanMessage(content="Extract JSON")],
        api_key="fm-test-key", base_url="https://freemodel.in/v1",
        models=["deepseek-v4.1-flash-1017"], http_post=fake_post,
        sleep=lambda _: None, response_format={"type": "json_object"},
    )
    assert response.content == '{"items":[]}'
    assert calls[0]["response_format"] == {"type": "json_object"}
    assert fallback is False and attempts == 1


def test_validated_fallback_has_five_sections_and_ignores_unvalidated_provider_data():
    from travel_planner.quality import build_validated_report_fallback
    report = build_validated_report_fallback({
        "request_context": {
            "origin_city": "Pune", "destination_city": "Goa", "days": 5,
            "travelers": 2, "budget_amount": 25000, "budget_currency": "INR",
            "dates": "not supplied",
        },
        "validated_research": {
            "transport_results": {"items": [{
                "name": "Express Bus", "mode": "bus", "price_amount": 899,
                "price_text": "INR 899", "price_evidence": ["INR 899"],
                "scope": "per_person", "currency": "INR",
                "source_url": "https://source.example/bus",
                "source_domain": "source.example", "retrieved_at": "2026-12-24T00:00:00Z",
                "page_text": "Express Bus fare INR 899", "images": [],
            }]},
            "accommodation_results": {"items": []},
            "sightseeing_results": {"items": []},
            "food_results": {"items": []},
        },
        "live_provider_context": {"fake_hotel": "Fake Resort INR 1"},
        "budget_summary": {"complete": False, "missing_categories": ["stay", "food"]},
    })
    headings = [
        "## 1. Transport", "## 2. Where to stay", "## 3. Day-wise itinerary",
        "## 4. Restaurant recommendations", "## 5. Complete budget",
    ]
    positions = [report.index(heading) for heading in headings]
    assert positions == sorted(positions)
    assert "Express Bus" in report
    assert "INR 899" in report
    assert "Stated budget: INR 25,000" in report
    assert "Fake Resort" not in report
    assert "not found - check" in report
    assert "What dates are you planning to travel?" in report


def test_price_verifier_normalizes_currency_symbols_and_thousands_separators():
    from travel_planner.quality import find_unsupported_prices
    assert find_unsupported_prices(
        "Budget ₹25,000; bus fare ₹899.",
        "User budget INR 25000; fetched page fare INR 899.",
    ) == []
    assert find_unsupported_prices(
        "Bus fare ₹1,299.",
        "Fetched page fare INR 899.",
    ) == ["₹1,299"]
