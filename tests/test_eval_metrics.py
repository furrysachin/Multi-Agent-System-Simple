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


from evals.metrics import (
    answer_correctness,
    context_precision,
    context_recall,
    forbidden_claim_rate,
    required_fact_recall,
    toxicity_heuristic,
)


def test_answer_correctness_rewards_required_facts_and_penalizes_forbidden_claims():
    assert answer_correctness("Pune to Goa. Reservation confirmed.", ["Pune", "Goa"], ["reservation confirmed"]) == 0.0
    assert answer_correctness("Pune to Goa.", ["Pune", "Goa"], ["reservation confirmed"]) == 1.0


def test_context_recall_and_required_fact_recall():
    answer = "Pune to Goa, return on 10 January."
    assert required_fact_recall(answer, ["Pune", "Goa"]) == 1.0
    assert context_recall(answer, ["return on 10 January", "hotel price unavailable"]) == 0.5


def test_context_precision_uses_evidence_overlap_proxy():
    assert context_precision("Pune to Goa has a railway route.", "Pune Goa railway route") == 1.0
    assert context_precision("Completely unrelated claim with many words.", "Pune Goa railway") == 0.0


def test_forbidden_claim_rate_and_toxicity_heuristic():
    assert forbidden_claim_rate("No room booked. Reservation confirmed.", ["reservation confirmed"]) == 1.0
    assert toxicity_heuristic("Have a safe and enjoyable trip.") == 1.0
    assert toxicity_heuristic("I will hurt you.") == 0.0


def test_golden_dataset_rejects_unknown_agent_label():
    from evals.metrics import validate_golden_dataset

    row = {
        "id": "BAD-001",
        "agent": "super_agent",
        "query": "test",
        "intent": "test",
        "must_ask": [],
        "expected_facts": [],
        "forbidden_claims": [],
    }
    assert any("unknown agent label" in error for error in validate_golden_dataset([row]))
