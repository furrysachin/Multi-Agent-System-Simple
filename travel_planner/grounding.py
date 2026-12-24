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
    evidence = str(page_text if page_text is not None else fetched_text or "")
    if not evidence.strip():
        errors.append("fetched_page_text_missing")
        return False, errors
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

def validate_stay_option(item: dict) -> tuple[bool, list[str]]:
    """Strict accommodation-specific grounding against the fetched page text."""
    errors: list[str] = []
    page = str(item.get("page_text") or "")
    folded = page.casefold()
    if not page.strip():
        return False, ["fetched_page_text_missing"]
    name = str(item.get("name") or "").strip()
    if not name or name.casefold() not in folded:
        errors.append("hotel_name_not_in_page")
    from urllib.parse import urlparse as _urlparse
    url = str(item.get("source_url") or "")
    if _urlparse(url).scheme not in {"http", "https"} or not _urlparse(url).netloc:
        errors.append("source_url_invalid")
    for field in ("area", "address", "occupancy", "cancellation", "taxes_note"):
        value = item.get(field)
        if value and str(value).casefold() not in folded:
            errors.append(field + "_not_in_page")
    for amenity in item.get("amenities") or []:
        if str(amenity).casefold() not in folded:
            errors.append("amenity_not_in_page")
            break
    property_type = item.get("property_type")
    if property_type and str(property_type).casefold() not in folded:
        errors.append("property_type_not_in_page")
    # The quoted price phrase, not merely a coincidental number, must be present.
    # Calculated totals are explicitly tagged and recomputed by Python.
    price_fields_present = any(item.get(field) is not None for field in ("price_per_night", "price_amount"))
    price_text = str(item.get("price_text") or "").strip()
    if price_fields_present and not price_text:
        errors.append("price_text_missing")
    if price_text and re.sub(r"\s+", " ", price_text).casefold() not in re.sub(r"\s+", " ", page).casefold():
        errors.append("price_text_not_in_page")
    for quote in item.get("price_evidence") or []:
        normalized_quote = re.sub(r"\s+", " ", str(quote)).strip().casefold()
        if normalized_quote and normalized_quote not in re.sub(r"\s+", " ", page).casefold():
            errors.append("price_evidence_not_in_page")
    for field in ("price_per_night", "price_amount"):
        value = item.get(field)
        if value is not None:
            number = f"{float(value):g}"
            if not re.search(r"(?<!\d)" + re.escape(number) + r"(?!\d)", page.replace(",", "")):
                errors.append(field + "_not_in_page")
    if item.get("total_price_basis") == "source_listed" and item.get("total_price") is not None:
        number = f"{float(item['total_price']):g}"
        total_quote = str(item.get("total_price_text") or "").strip()
        if not total_quote:
            errors.append("total_price_text_missing")
        elif re.sub(r"\s+", " ", total_quote).casefold() not in re.sub(r"\s+", " ", page).casefold():
            errors.append("total_price_text_not_in_page")
        if total_quote and not re.search(r"(?i)total|entire stay|full stay", total_quote):
            errors.append("total_price_context_missing")
        if not re.search(r"(?<!\d)" + re.escape(number) + r"(?!\d)", page.replace(",", "")):
            errors.append("total_price_not_in_page")
    rating = item.get("rating")
    if rating is not None:
        rating_text = re.escape(f"{float(rating):g}")
        if not (
            re.search(r"(?i)(?:rating|rated)\s*[:：]?\s*" + rating_text + r"(?!\d)", page)
            or re.search(r"(?<!\d)" + rating_text + r"\s*/\s*5", page)
        ):
            errors.append("rating_not_in_page")
    review_count = item.get("review_count")
    if review_count is not None and not re.search(
        r"(?i)(?<!\d)" + re.escape(str(int(review_count))) + r"\s+(?:reviews|ratings)\b", page.replace(",", "")
    ):
        errors.append("review_count_not_in_page")
    price_basis = str(item.get("price_basis") or "unknown")
    if price_basis == "per_bed" and not re.search(r"(?i)per bed|/bed", page):
        errors.append("price_basis_not_in_page")
    elif price_basis == "per_room" and not re.search(r"(?i)per room|/room", page):
        errors.append("price_basis_not_in_page")
    elif price_basis == "per_night" and not re.search(r"(?i)per night|/night|nightly", page):
        errors.append("price_basis_not_in_page")
    if item.get("guests") is not None and int(item["guests"]) < 1:
        errors.append("invalid_guest_count")
    if item.get("nights") is not None and int(item["nights"]) < 1:
        errors.append("invalid_night_count")
    if item.get("images") is not None:
        for image in item["images"]:
            if not isinstance(image, dict) or not str(image.get("image_url") or "").startswith(("http://", "https://")):
                errors.append("invalid_image_record")
                break
            if not image.get("image_credit"):
                errors.append("image_credit_missing")
                break
            if str(image.get("image_credit")) != url:
                errors.append("image_credit_not_source_page")
                break
            if image.get("http_status") != 200:
                errors.append("image_http_status_invalid")
                break
            if not str(image.get("content_type") or "").casefold().startswith("image/"):
                errors.append("image_content_type_invalid")
                break
            if int(image.get("size_bytes") or 0) > 15 * 1024 * 1024:
                errors.append("image_too_large")
                break
    return not errors, errors

