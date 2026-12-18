"""Lightweight usage metrics for provider and model transparency."""
from __future__ import annotations

from typing import Any


def summarize_provider_usage(context: dict[str, Any] | None) -> dict[str, Any]:
    """Summarize direct provider results without inventing missing credit values."""
    results: list[dict[str, Any]] = []
    credits_total = 0.0
    credits_known = False
    api_calls_total = 0

    for key, value in (context or {}).items():
        if not isinstance(value, dict):
            continue
        provider = value.get("provider")
        status = value.get("status")
        credits = value.get("credits_used")
        calls = value.get("api_calls")
        if isinstance(credits, (int, float)) and credits >= 0:
            credits_total += credits
            credits_known = True
        if isinstance(calls, int) and calls >= 0:
            api_calls_total += calls
        elif isinstance(provider, str) and provider.startswith("API.SH") and isinstance(credits, (int, float)):
            api_calls_total += 1

        if provider or status:
            results.append({
                "name": key,
                "provider": provider or "unknown",
                "status": status or "unknown",
                "credits_used": credits if isinstance(credits, (int, float)) else None,
                "cached": value.get("cached"),
                "source_fetched_at": value.get("source_fetched_at"),
            })

    return {
        "provider_api_calls": api_calls_total,
        "provider_credits_used": credits_total if credits_known else None,
        "provider_results": results,
    }


def normalize_llm_usage(usage: Any) -> dict[str, int] | None:
    """Normalize token counters when the model/provider exposes them."""
    if not isinstance(usage, dict):
        return None
    aliases = {
        "input_tokens": ("input_tokens", "prompt_tokens"),
        "output_tokens": ("output_tokens", "completion_tokens"),
        "total_tokens": ("total_tokens",),
    }
    normalized: dict[str, int] = {}
    for target, keys in aliases.items():
        for key in keys:
            value = usage.get(key)
            if isinstance(value, (int, float)) and value >= 0:
                normalized[target] = int(value)
                break
    return normalized or None
