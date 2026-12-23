"""Deterministic evidence gate for web-derived travel entities and prices."""
from __future__ import annotations
import re
from urllib.parse import urlparse

CURRENCY_AMOUNT = re.compile(r"(?:₹|INR\s?|Rs\.?\s?)([\d,]+(?:\.\d{1,2})?)", re.I)

def validate_research_item(item: dict, fetched_text: str = "") -> tuple[bool, list[str]]:
    """Reject items unless the entity and every displayed price are literal in evidence."""
    errors: list[str] = []
    name = str(item.get("name") or item.get("title") or "").strip()
    page_text = item.get("page_text")
    if page_text is not None:
        evidence = str(page_text or "")
        if not evidence.strip():
            errors.append("fetched_page_text_missing")
    else:
        evidence = str(fetched_text or item.get("evidence_snippet") or item.get("snippet") or "")
    url = str(item.get("source_url") or item.get("url") or "")
    if not name or name.casefold() not in evidence.casefold():
        errors.append("name_not_in_evidence")
    if not url or urlparse(url).scheme not in {"http", "https"}:
        errors.append("source_url_missing")
    amounts = item.get("price_amounts") or ([item.get("price_amount")] if item.get("price_amount") is not None else [])
    normalized = re.sub(r"[, ]", "", evidence)
    for amount in amounts:
        literal = str(amount).replace(",", "")
        if literal not in normalized:
            errors.append("price_not_in_evidence")
            break
    return not errors, errors

def validate_research_payload(payload: dict) -> dict:
    """Filter result records while preserving source and rejection audit metadata."""
    accepted, rejected = [], []
    for item in payload.get("items", []):
        ok, reasons = validate_research_item(item)
        (accepted if ok else rejected).append(item if ok else {**item, "rejection_reasons": reasons})
    return {**payload, "items": accepted, "rejected_items": rejected,
            "grounding_validated": True}
