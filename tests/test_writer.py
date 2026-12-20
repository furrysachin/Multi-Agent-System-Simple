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
