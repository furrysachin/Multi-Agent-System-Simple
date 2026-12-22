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


def find_unsupported_prices(answer: str, source_text: str) -> list[str]:
    """Return displayed price strings absent from the collected evidence."""
    evidence = source_text.casefold()
    return [match.group(0) for match in PRICE_PATTERN.finditer(answer) if match.group(0).casefold() not in evidence]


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
