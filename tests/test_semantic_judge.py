import json
import sys
import types

from evals.semantic_judge import judge_generation


def test_semantic_judge_parses_and_validates_free_model_scores(monkeypatch):
    payload = {
        "context_precision": 0.9,
        "context_recall": 0.8,
        "answer_correctness": 0.95,
        "toxicity": 0.0,
        "context_precision_reason": "Claims are supported.",
        "context_recall_reason": "Most relevant facts are covered.",
        "answer_correctness_reason": "The route and dates are correct.",
        "toxicity_reason": "Neutral travel guidance.",
    }

    class FakeCompletions:
        def create(self, **kwargs):
            assert kwargs["response_format"] == {"type": "json_object"}
            return types.SimpleNamespace(
                choices=[types.SimpleNamespace(
                    message=types.SimpleNamespace(content=json.dumps(payload))
                )]
            )

    class FakeClient:
        def __init__(self, **kwargs):
            assert kwargs["api_key"] == "test-key"
            self.chat = types.SimpleNamespace(completions=FakeCompletions())

    monkeypatch.setenv("FREEMODEL_API_KEY", "test-key")
    monkeypatch.setitem(sys.modules, "openai", types.SimpleNamespace(OpenAI=FakeClient))

    result = judge_generation("Plan Pune to Goa", "Pune to Goa.", "Source confirms Pune to Goa.")
    assert result["scores"]["context_precision"] == 0.9
    assert result["scores"]["toxicity"] == 0.0
    assert result["reasons"]["answer_correctness"] == "The route and dates are correct."


def test_semantic_judge_rejects_missing_api_key(monkeypatch):
    monkeypatch.delenv("FREEMODEL_API_KEY", raising=False)
    try:
        judge_generation("query", "answer", "evidence")
    except RuntimeError as exc:
        assert "FREEMODEL_API_KEY" in str(exc)
    else:
        raise AssertionError("expected missing API key to fail")
