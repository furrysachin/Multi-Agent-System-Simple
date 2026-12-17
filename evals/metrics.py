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


def validate_golden_dataset(rows: Sequence[dict]) -> list[str]:
    """Return schema/consistency errors for the offline travel golden set."""
    errors: list[str] = []
    if not rows:
        return ["dataset is empty"]
    seen: set[str] = set()
    required = {"id", "query", "intent", "must_ask", "expected_facts", "forbidden_claims"}
    for index, row in enumerate(rows):
        missing = sorted(required - set(row))
        if missing:
            errors.append(f"row {index + 1}: missing fields {', '.join(missing)}")
            continue
        case_id = str(row["id"]).strip()
        if not case_id:
            errors.append(f"row {index + 1}: id is empty")
        elif case_id in seen:
            errors.append(f"row {index + 1}: duplicate id {case_id}")
        seen.add(case_id)
        if not str(row["query"]).strip():
            errors.append(f"{case_id}: query is empty")
        for field in ("must_ask", "expected_facts", "forbidden_claims"):
            if not isinstance(row[field], list):
                errors.append(f"{case_id}: {field} must be a list")
    return errors
