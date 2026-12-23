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


def evaluate_report_metrics(reports: Sequence[dict]) -> dict:
    """Compute quality metrics from recorded report JSONL; missing records stay null."""
    import statistics
    price_re = re.compile(r"(?:₹|INR\\s?|Rs\\.?\\s?)([\\d,]+(?:\\.\\d{1,2})?)", re.I)
    price_total = price_grounded = entity_total = entity_grounded = 0
    image_total = image_valid = 0
    complete = budget_ok = 0
    latencies, searches, tokens = [], [], []
    tool_calls = tool_success = 0
    required = ("Transport", "Where to stay", "Day-wise itinerary", "Restaurant recommendations", "Complete budget")
    for report in reports:
        answer = str(report.get("answer") or "")
        sources = report.get("sources") or []
        evidence = " ".join(str(x.get("evidence_snippet") or "") for x in sources if isinstance(x, dict))
        source_urls = [str(x.get("source_url") or "") for x in sources if isinstance(x, dict)]
        mentions = price_re.findall(answer)
        price_total += len(mentions)
        price_grounded += sum(1 for amount in mentions if amount.replace(",", "") in re.sub(r"[, ]", "", evidence) and source_urls)
        entities = report.get("entities") or []
        entity_total += len(entities)
        entity_grounded += sum(1 for item in entities if str(item.get("name") or "").casefold() in evidence.casefold() and item.get("source_url") in source_urls)
        images = report.get("images") or []
        image_total += len(images)
        image_valid += sum(1 for item in images if item.get("http_status") == 200 and str(item.get("content_type") or "").startswith("image/"))
        complete += int(all(section.casefold() in answer.casefold() for section in required))
        budget = report.get("budget") or {}
        items = budget.get("items") or []
        if items:
            expected = sum(float(item.get("amount", 0)) * (int(budget.get("travelers", 1)) if item.get("scope") == "per_person" else 1) for item in items)
            budget_ok += int(round(expected, 2) == round(float(budget.get("estimated_total") or 0), 2))
        metrics = report.get("metrics") or {}
        if isinstance(metrics.get("latency_ms"), (int, float)): latencies.append(float(metrics["latency_ms"]))
        if isinstance(metrics.get("searches_used"), (int, float)): searches.append(float(metrics["searches_used"]))
        if isinstance(metrics.get("tokens"), (int, float)): tokens.append(float(metrics["tokens"]))
        tool_calls += int(metrics.get("tool_calls", 0) or 0)
        tool_success += int(metrics.get("tool_successes", 0) or 0)
    def pct(part, total):
        return round(part / total, 4) if total else None
    def percentile(values, p):
        if not values: return None
        ordered = sorted(values)
        return round(ordered[min(len(ordered)-1, max(0, int((len(ordered)-1)*p)))], 1)
    return {
        "reports_evaluated": len(reports),
        "grounded_price_rate": pct(price_grounded, price_total),
        "hallucinated_entity_rate": round(1 - pct(entity_grounded, entity_total), 4) if entity_total else None,
        "image_validity_rate": pct(image_valid, image_total),
        "section_completeness_rate": pct(complete, len(reports)),
        "budget_correctness_rate": pct(budget_ok, sum(1 for r in reports if (r.get("budget") or {}).get("items"))),
        "tool_success_rate": pct(tool_success, tool_calls),
        "latency_p50_ms": percentile(latencies, 0.50),
        "latency_p95_ms": percentile(latencies, 0.95),
        "searches_per_trip": round(statistics.mean(searches), 2) if searches else None,
        "tokens_per_trip": round(statistics.mean(tokens), 2) if tokens else None,
    }
