"""Deterministic final-answer guardrails and evidence normalization."""
import json
import re
from typing import Any

PRICE_PATTERN = re.compile(r"(?:₹|INR|USD|EUR|¥|£)\s?\d[\d,]*(?:\.\d{1,2})?", re.I)


def evidence_to_text(value: Any) -> str:
    """Convert provider evidence of any shape into stable, searchable text."""
    if value is None:
        return ""
    if isinstance(value, str):
        return value
    try:
        return json.dumps(value, ensure_ascii=False, sort_keys=True, default=str)
    except (TypeError, ValueError):
        return str(value)


def compact_evidence(value: Any, max_chars: int = 3000) -> str:
    """Bound prompt size without mutating the full evidence retained for checks."""
    text = evidence_to_text(value)
    if len(text) <= max_chars:
        return text
    omitted = len(text) - max_chars
    return text[:max_chars] + f" … [truncated {omitted} chars; full evidence retained for verification]"


def build_evidence_text(*values: Any) -> str:
    """Normalize mixed evidence values before joining them for verification."""
    return "\n".join(text for value in values if (text := evidence_to_text(value)))


_NON_QUOTE_CONTEXT = re.compile(
    r"\b(?:user[- ]stated budget|group budget|budget cap|proposed|spending cap|"
    r"per[- ]person budget|remaining budget|excluded|assumption|budget target)\b",
    re.I,
)


def find_unsupported_prices(answer: str, source_text: str) -> list[str]:
    """Check actual fare/rate claims, not user budgets, assumptions or proposed caps."""
    evidence = source_text.casefold()
    warnings: list[str] = []
    for line in (answer or "").splitlines():
        if _NON_QUOTE_CONTEXT.search(line):
            continue
        lowered = line.casefold()
        if "budget" in lowered and not re.search(r"\\b(?:fare|price|cost|rate|hotel|flight|bus|train|ticket)\\b", lowered):
            continue
        for match in PRICE_PATTERN.finditer(line):
            value = match.group(0)
            if value.casefold() not in evidence and value not in warnings:
                warnings.append(value)
    return warnings


def missing_itinerary_days(answer: str, expected_days: int | None) -> list[int]:
    """Return missing numbered day sections; never infer completion from a partial answer."""
    if not expected_days or expected_days < 1:
        return []
    present = {
        int(match.group(1))
        for match in re.finditer(r"(?im)^\s*#{2,4}\s*Day\s+(\d{1,2})\b", answer or "")
    }
    return [day for day in range(1, expected_days + 1) if day not in present]


def validate_sources(sources: list[dict]) -> list[dict]:
    """Keep only URLs with HTTP(S); label all search snippets as research, not inventory."""
    clean = []
    seen = set()
    for source in sources:
        url = str(source.get("url") or "").strip()
        if not url.startswith(("https://", "http://")) or url in seen:
            continue
        seen.add(url)
        item = dict(source)
        item.setdefault("evidence_type", "web_research")
        clean.append(item)
    return clean
