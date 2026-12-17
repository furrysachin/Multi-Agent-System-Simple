import pytest
from evals.metrics import precision_at_k, recall_at_k, f1_score, reciprocal_rank, context_term_coverage

def test_precision_recall_f1():
    p=precision_at_k(["a","b","c"],{"a","c","d"},2); r=recall_at_k(["a","b","c"],{"a","c","d"},2)
    assert p == pytest.approx(.5); assert r == pytest.approx(1/3); assert f1_score(p,r) == pytest.approx(.4)

def test_empty_and_rank():
    assert precision_at_k([],{"a"},3)==0; assert recall_at_k(["a"],set(),3)==1
    assert reciprocal_rank(["x","a"],{"a"})==.5

def test_validation():
    with pytest.raises(ValueError): precision_at_k(["a"],{"a"},0)
    with pytest.raises(ValueError): f1_score(1.1,.2)

def test_coverage():
    assert context_term_coverage("Hotel in Pune near airport",["Pune","airport"])==1
    assert context_term_coverage("Hotel in Pune",["Pune","airport"])==.5
