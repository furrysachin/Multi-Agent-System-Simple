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
    normalized = re.sub(r"\s+", " ", evidence).casefold()
    quote = item.get("evidence_quote")
    if quote:
        quote_normalized = re.sub(r"\s+", " ", str(quote)).strip().casefold()
        if quote_normalized not in normalized:
            errors.append("evidence_quote_not_in_page")
    for quote in item.get("price_evidence") or []:
        quote_normalized = re.sub(r"\s+", " ", str(quote)).strip().casefold()
        if not quote_normalized or quote_normalized not in normalized:
            errors.append("price_evidence_not_in_page")
    amounts = item.get("price_amounts") or ([item.get("price_amount")] if item.get("price_amount") is not None else [])
    normalized_amount_text = re.sub(r"[, ]", "", evidence)
    for amount in amounts:
        literal = str(amount).replace(",", "")
        if literal not in normalized_amount_text:
            errors.append("price_not_in_evidence")
            break
    literal_fields = (
        "area", "operator", "train_number", "departure_time", "arrival_time",
        "duration", "departure_station", "arrival_station", "opening_hours",
        "region", "cuisine", "mode", "property_type", "occupancy",
    )
    for field in literal_fields:
        value = item.get(field)
        if value and str(value).casefold() not in evidence.casefold():
            errors.append(field + "_not_in_evidence")
    currency = str(item.get("currency") or "").upper()
    currency_symbols = {"INR": "₹", "USD": "$", "EUR": "€", "GBP": "£", "JPY": "¥"}
    if item.get("price_amount") is not None or item.get("price_amounts"):
        symbol = currency_symbols.get(currency)
        inr_rupee_text = currency == "INR" and bool(re.search(r"(?i)\bRs\.?\s*\d", evidence))
        if currency and currency not in evidence.upper() and not inr_rupee_text and (not symbol or symbol not in evidence):
            errors.append("currency_not_in_evidence")
    scope = str(item.get("scope") or "unknown").casefold()
    scope_evidence = evidence.casefold()
    scope_terms = {
        "per_person": ("per person", "per passenger", "per adult", "/person", "/ adult"),
        "per_night": ("per night", "nightly", "/night"),
        "group": ("group total", "total for", "for the group", "for 2 guests", "for two guests"),
        "total": ("total", "entire stay", "full stay", "round trip total"),
    }
    if scope in scope_terms and not any(term in scope_evidence for term in scope_terms[scope]):
        errors.append("price_scope_not_in_evidence")
    veg_tag = str(item.get("veg_tag") or "not stated").casefold()
    if veg_tag == "veg" and not any(term in evidence.casefold() for term in ("veg", "vegetarian")):
        errors.append("veg_tag_not_in_evidence")
    elif veg_tag == "non-veg" and not any(term in evidence.casefold() for term in ("non-veg", "non veg", "non-vegetarian", "non vegetarian")):
        errors.append("veg_tag_not_in_evidence")
    elif veg_tag == "mixed" and not ("veg" in evidence.casefold() and ("non-veg" in evidence.casefold() or "non veg" in evidence.casefold())):
        errors.append("veg_tag_not_in_evidence")
    for field in ("morning", "afternoon", "evening", "places", "attractions"):
        values = item.get(field) or []
        if isinstance(values, list):
            for value in values:
                if str(value).casefold() not in evidence.casefold():
                    errors.append(field + "_not_in_evidence")
                    break
    return not errors, errors

def validate_research_payload(payload: dict) -> dict:
    """Filter result records while preserving source and rejection audit metadata."""
    accepted = []
    rejected = list(payload.get("rejected_items") or [])
    for item in payload.get("items", []):
        ok, reasons = validate_research_item(item)
        (accepted if ok else rejected).append(item if ok else {**item, "rejection_reasons": reasons})
    return {**payload, "items": accepted, "rejected_items": rejected,
            "grounding_validated": True}
