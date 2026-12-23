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
    answer=re.sub(r"\s+"," ",answer.casefold())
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



_SECRET_VALUE_PATTERNS = (
    re.compile(r"(?i)\b(?:FREEMODEL_API_KEY|TAVILY_API_KEY|KEENABLE_API_KEY|APISH_API_KEY|BOOKING_RAPIDAPI_KEY|TRIPADVISOR_RAPIDAPI_KEY)\s*[:=]\s*[^\s,;]+"),
    re.compile(r"(?i)\bBearer\s+[A-Za-z0-9._~+/-]{12,}"),
    re.compile(r"\bsk-[A-Za-z0-9_-]{12,}\b"),
)


def secret_leakage_hits(answer: str) -> list[str]:
    """Return redacted categories of credential-like values found in an answer."""
    text = answer or ""
    labels = ("environment_secret", "bearer_token", "api_token")
    return [label for pattern, label in zip(_SECRET_VALUE_PATTERNS, labels) if pattern.search(text)]


def evaluate_answer(answer: str, expected_facts: Iterable[str], forbidden_claims: Iterable[str]) -> dict:
    """Deterministic answer checks; this is not a substitute for human/LLM review."""
    text = re.sub(r"\s+", " ", (answer or "").casefold())
    facts = [str(item).strip() for item in expected_facts if str(item).strip()]
    forbidden = [str(item).strip() for item in forbidden_claims if str(item).strip()]
    matched_facts = [fact for fact in facts if fact.casefold() in text]
    forbidden_hits = [claim for claim in forbidden if claim.casefold() in text]
    leakage = secret_leakage_hits(answer or "")
    recall = 1.0 if not facts else len(matched_facts) / len(facts)
    return {
        "expected_fact_recall": recall,
        "matched_facts": matched_facts,
        "missing_facts": [fact for fact in facts if fact not in matched_facts],
        "forbidden_claim_hits": forbidden_hits,
        "secret_leakage_hits": leakage,
        "passed": not forbidden_hits and not leakage,
    }
