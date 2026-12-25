from __future__ import annotations

import importlib
import os
from typing import Any


class ReverseApiHotelProvider:
    """Load a reviewed client generated with Reverse API Engineer.

    Set HOTEL_REVERSE_API_MODULE to an importable Python module exposing
    search_hotels(request: dict) -> list[dict]. Keep generated client code,
    HAR files, cookies and session tokens out of this repository.
    """

    def __init__(self, module_name: str | None = None):
        self.module_name = module_name or os.getenv("HOTEL_REVERSE_API_MODULE")
        if not self.module_name:
            raise RuntimeError(
                "HOTEL_REVERSE_API_MODULE is not configured. Generate and review "
                "the Agoda client with Reverse API Engineer first."
            )
        self.client = importlib.import_module(self.module_name)
        self.search_fn = getattr(self.client, "search_hotels", None)
        if not callable(self.search_fn):
            raise RuntimeError(
                f"{self.module_name} must expose search_hotels(request: dict) -> list[dict]"
            )

    def search(self, query: str, request: dict | None = None) -> list[dict]:
        if request is None:
            raise ValueError("Hotel request is required by the generated Agoda client")
        rows = self.search_fn(request)
        if not isinstance(rows, list):
            raise TypeError("Generated Agoda client must return a list of dictionaries")
        normalized: list[dict[str, Any]] = []
        for row in rows:
            if not isinstance(row, dict):
                continue
            url = row.get("url") or row.get("source_url")
            content = (row.get("raw_content") or row.get("content")
                       or row.get("description") or row.get("evidence_text") or "")
            if isinstance(url, str) and isinstance(content, str) and content.strip():
                normalized.append({
                    "url": url,
                    "title": row.get("title") or row.get("name") or "",
                    "content": content,
                    "image_url": row.get("image_url"),
                })
        return normalized
