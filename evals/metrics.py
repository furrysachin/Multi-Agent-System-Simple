from collections.abc import Iterable, Sequence
import re

def precision_at_k(retrieved: Sequence[str], relevant: Iterable[str], k: int) -> float:
    if k <= 0: raise ValueError("k must be positive")
    rel=set(relevant); top=list(retrieved[:k])
    return 0.0 if not top else sum(x in rel for x in top)/len(top)

def recall_at_k(retrieved: Sequence[str], relevant: Iterable[str], k: int) -> float:
    if k <= 0: raise ValueError("k must be positive")
    rel=set(relevant)
    return 1.0 if not rel else sum(x in rel for x in retrieved[:k])/len(rel)

def f1_score(precision: float, recall: float) -> float:
    if not 0 <= precision <= 1 or not 0 <= recall <= 1: raise ValueError("scores must be in [0, 1]")
    return 0.0 if precision+recall == 0 else 2*precision*recall/(precision+recall)

def reciprocal_rank(retrieved: Sequence[str], relevant: Iterable[str]) -> float:
    rel=set(relevant)
    for rank,item in enumerate(retrieved,1):
        if item in rel: return 1.0/rank
    return 0.0

def context_term_coverage(answer: str, required_terms: Iterable[str]) -> float:
    terms=[t.strip().casefold() for t in required_terms if t.strip()]
    if not terms: return 1.0
    answer=re.sub(r"\\s+"," ",answer.casefold())
    return sum(t in answer for t in terms)/len(terms)
