"""Bound external research payloads before sending them to the LLM."""

from __future__ import annotations

import json
from typing import Any


def _shrink(value: Any, *, max_string: int, max_items: int, depth: int = 0) -> Any:
    if isinstance(value, dict):
        if depth >= 5:
            return {key: str(item)[:max_string] for key, item in list(value.items())[:12]}
        return {
            str(key): _shrink(item, max_string=max_string, max_items=max_items, depth=depth + 1)
            for key, item in list(value.items())[:30]
        }
    if isinstance(value, (list, tuple)):
        return [
            _shrink(item, max_string=max_string, max_items=max_items, depth=depth + 1)
            for item in value[:max_items]
        ]
    if isinstance(value, str):
        return value if len(value) <= max_string else value[:max_string] + "…[truncated]"
    if value is None or isinstance(value, (bool, int, float)):
        return value
    return str(value)[:max_string]


def compact_prompt_context(value: Any, max_chars: int = 24000) -> str:
    """Serialize provider evidence with bounded strings, arrays and nesting.

    Keeps provider keys (including status, fares, dates and URLs) while limiting
    large raw responses so one provider cannot create a huge model prompt.
    """
    for max_items, max_string in ((5, 700), (3, 400), (2, 240), (1, 120)):
        compacted = _shrink(value, max_string=max_string, max_items=max_items)
        rendered = json.dumps(compacted, ensure_ascii=False, separators=(",", ":"), default=str)
        if len(rendered) <= max_chars:
            return rendered
    return json.dumps(
        {"truncated": True, "preview": rendered[: max_chars // 2]},
        ensure_ascii=False,
        separators=(",", ":"),
    )
