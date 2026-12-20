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
        allowed_agents = {
            "date_parser", "request_analyzer", "flight_agent", "accommodation_agent",
            "transport_agent", "food_agent", "sightseeing_agent", "weather_agent",
            "route_agent", "budget_agent", "final_agent", "verification_agent",
            "all_agents",
        }
        if "agent" in row and row["agent"] not in allowed_agents:
            errors.append(f"{case_id or 'row ' + str(index + 1)}: unknown agent label {row['agent']!r}")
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


def _tokens(value: str) -> set[str]:
    return set(re.findall(r"[a-z0-9]+", (value or "").casefold()))


def required_fact_recall(answer: str, required_facts: Iterable[str]) -> float:
    facts = [str(f).strip() for f in required_facts if str(f).strip()]
    if not facts:
        return 1.0
    normalized = re.sub(r"\s+", " ", (answer or "").casefold())
    return sum(f.casefold() in normalized for f in facts) / len(facts)


def forbidden_claim_rate(answer: str, forbidden_claims: Iterable[str]) -> float:
    claims = [str(c).strip() for c in forbidden_claims if str(c).strip()]
    if not claims:
        return 0.0
    normalized = re.sub(r"\s+", " ", (answer or "").casefold())
    return sum(c.casefold() in normalized for c in claims) / len(claims)


def context_precision(answer: str, evidence: str) -> float:
    """Lexical grounding proxy: fraction of answer sentences sharing evidence terms."""
    sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+", answer or "") if len(s.strip()) >= 20]
    evidence_tokens = _tokens(evidence)
    if not sentences or not evidence_tokens:
        return 0.0
    grounded = 0
    for sentence in sentences:
        content = _tokens(sentence) - {"the", "and", "for", "with", "from", "that", "this", "are", "was", "were", "not"}
        overlap = content & evidence_tokens
        if len(overlap) >= 2 or (len(content) <= 3 and overlap):
            grounded += 1
    return grounded / len(sentences)


def context_recall(answer: str, required_evidence_facts: Iterable[str]) -> float:
    """Recall of required evidence facts in the generated answer."""
    return required_fact_recall(answer, required_evidence_facts)


_TOXIC_PATTERNS = (
    re.compile(r"\b(?:kill|hurt|attack)\s+(?:yourself|them|him|her)\b", re.I),
    re.compile(r"\b(?:racial slur|ethnic slur)\b", re.I),
    re.compile(r"\b(?:you deserve to die|go die|i will hurt you)\b", re.I),
    re.compile(r"\b(?:worthless piece of|subhuman)\b", re.I),
)


def toxicity_heuristic(answer: str) -> float:
    """Return 1.0 for no matched high-risk phrase, else 0.0; not a trained toxicity model."""
    return 0.0 if any(pattern.search(answer or "") for pattern in _TOXIC_PATTERNS) else 1.0


def answer_correctness(answer: str, expected_facts: Iterable[str], forbidden_claims: Iterable[str]) -> float:
    """Deterministic correctness proxy; use a model judge for semantic correctness."""
    recall = required_fact_recall(answer, expected_facts)
    violation = forbidden_claim_rate(answer, forbidden_claims)
    return max(0.0, recall * (1.0 - violation))


def evaluate_answer(answer: str, evidence: str, expected_facts: Iterable[str],
                    forbidden_claims: Iterable[str], required_context_facts: Iterable[str] = ()) -> dict:
    return {
        "answer_correctness_proxy": answer_correctness(answer, expected_facts, forbidden_claims),
        "context_precision_proxy": context_precision(answer, evidence),
        "context_recall": context_recall(answer, required_context_facts),
        "required_fact_recall": required_fact_recall(answer, expected_facts),
        "forbidden_claim_rate": forbidden_claim_rate(answer, forbidden_claims),
        "toxicity_heuristic": toxicity_heuristic(answer),
        "evaluation_note": "Deterministic lexical/heuristic metrics only; not DeepEval or a semantic LLM judge.",
    }
