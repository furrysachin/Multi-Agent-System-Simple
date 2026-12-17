import pytest

from evals.metrics import (
    context_term_coverage,
    f1_score,
    precision_at_k,
    recall_at_k,
    reciprocal_rank,
    validate_golden_dataset,
)


def test_precision_recall_and_f1():
    retrieved = ["a", "b", "c"]
    relevant = {"a", "c"}
    precision = precision_at_k(retrieved, relevant, 2)
    recall = recall_at_k(retrieved, relevant, 2)
    assert precision == 0.5
    assert recall == 0.5
    assert f1_score(precision, recall) == 0.5


def test_reciprocal_rank():
    assert reciprocal_rank(["x", "b", "a"], {"a", "b"}) == 0.5


def test_context_term_coverage_normalizes_whitespace_and_case():
    assert context_term_coverage("DELHI   to Goa", ["delhi", "GOA", "mumbai"]) == pytest.approx(2 / 3)


def test_metric_inputs_are_validated():
    with pytest.raises(ValueError):
        precision_at_k(["a"], {"a"}, 0)
    with pytest.raises(ValueError):
        f1_score(1.2, 0.5)


def test_golden_dataset_validation_rejects_duplicate_ids():
    row = {
        "id": "TRV-1",
        "query": "Plan a trip",
        "intent": "travel_plan",
        "must_ask": [],
        "expected_facts": [],
        "forbidden_claims": [],
    }
    assert "duplicate id TRV-1" in validate_golden_dataset([row, row])[0]


def test_golden_dataset_validation_rejects_missing_fields():
    errors = validate_golden_dataset([{"id": "TRV-2"}])
    assert any("missing fields" in error for error in errors)
