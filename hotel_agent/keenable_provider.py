from __future__ import annotations

import json
import os
import re
import time
from typing import Any


class KeenableError(RuntimeError):
    def __init__(self, message: str, *, status_code: int | None = None,
                 code: str | None = None, retry_after: float | None = None):
        super().__init__(message)
        self.status_code = status_code
        self.code = code
        self.retry_after = retry_after


def _error_from_value(value: Any) -> KeenableError | None:
    if isinstance(value, dict):
        nested = value.get("results")
        if isinstance(nested, list):
            for row in nested:
                if isinstance(row, dict) and row.get("error"):
                    return _error_from_value({"error": row["error"]})
        error = value.get("error")
        if isinstance(error, dict):
            status = error.get("status") or value.get("status_code")
            code = error.get("code")
            message = error.get("message") or error.get("error") or str(value)
            retry_after = error.get("retry_after_seconds") or value.get("retry_after")
            try:
                status = int(status) if status is not None else None
            except (TypeError, ValueError):
                status = None
            try:
                retry_after = float(retry_after) if retry_after is not None else None
            except (TypeError, ValueError):
                retry_after = None
            return KeenableError(str(message), status_code=status, code=str(code) if code else None, retry_after=retry_after)
        return None
    if not isinstance(value, str):
        return None
    text = value.strip()
    if not text or not re.search(r"^\s*(?:error|http|status)|\b(?:unauthorized|payment required|too many requests|insufficient[_ ]credits|rate[_ ]limit|invalid[_ ]api[_ ]key|timeout|timed[_ ]out|deadline exceeded)\b", text, re.I):
        return None
    try:
        parsed = json.loads(text)
    except (TypeError, ValueError):
        parsed = None
    if isinstance(parsed, dict):
        return _error_from_value(parsed)
    match = re.search(r"\b(401|402|403|429|500|502|503|504)\b", text)
    if not match:
        if re.search(r"\b(?:timeout|timed\s+out|deadline exceeded)\b", text, re.I):
            return KeenableError(text[:500], code="timeout")
        return None
    status = int(match.group(1))
    retry_match = re.search(r"retry[-_ ]after(?:\s*[:=]\s*|\s+)(\d+(?:\.\d+)?)", text, re.I)
    retry_after = float(retry_match.group(1)) if retry_match else None
    code_match = re.search(r"public_domain_requires_api_key", text, re.I)
    code = code_match.group(0) if code_match else None
    return KeenableError(text[:500], status_code=status, code=code, retry_after=retry_after)


class KeenableHotelProvider:
    """Keenable Search + Fetch adapter with explicit error propagation."""

    def __init__(self, search_tool: Any | None = None, fetch_tool: Any | None = None,
                 max_pages: int = 6) -> None:
        if not 1 <= max_pages <= 6:
            raise ValueError("max_pages must be between 1 and 6")
        if search_tool is None or fetch_tool is None:
            try:
                from langchain_keenable import KeenableFetch, KeenableSearch
            except ImportError as exc:
                raise RuntimeError("Keenable support is not installed; install langchain-keenable") from exc
            api_key = os.getenv("KEENABLE_API_KEY") or None
            search_tool = search_tool or KeenableSearch(api_key=api_key)
            fetch_tool = fetch_tool or KeenableFetch(api_key=api_key)
        self.search_tool = search_tool
        self.fetch_tool = fetch_tool
        self.max_pages = max_pages

    @staticmethod
    def _invoke(tool: Any, args: dict[str, Any]) -> Any:
        for attempt in range(2):
            try:
                result = tool.invoke(args)
                error = _error_from_value(result)
                if error:
                    raise error
                return result
            except Exception as exc:
                status = getattr(exc, "status_code", None)
                response = getattr(exc, "response", None)
                headers = getattr(response, "headers", {}) if response is not None else {}
                retry_header = headers.get("Retry-After") if hasattr(headers, "get") else None
                if status is None:
                    status = getattr(response, "status_code", None)
                error = _error_from_value(str(exc))
                if isinstance(exc, KeenableError):
                    error = exc
                if error is not None:
                    status = error.status_code or status
                    retry_after = error.retry_after if error.retry_after is not None else retry_header
                    message = str(error)
                else:
                    retry_after = retry_header
                    message = str(exc) or type(exc).__name__
                try:
                    status = int(status) if status is not None else None
                except (TypeError, ValueError):
                    status = None
                # A single 429 retry is explicitly permitted; 402 is never retried.
                no_retry_code = error is not None and error.code == "public_domain_requires_api_key"
                if status == 429 and attempt == 0 and not no_retry_code:
                    try:
                        delay = max(0.0, min(float(retry_after), 30.0)) if retry_after is not None else 1.0
                    except (TypeError, ValueError):
                        delay = 1.0
                    time.sleep(delay)
                    continue
                code = error.code if error is not None else None
                detail = f"{code}: {message}" if code else message
                raise KeenableError(
                    f"Keenable HTTP {status or 'error'}: {detail}",
                    status_code=status, code=code,
                    retry_after=float(retry_after) if retry_after is not None else None,
                ) from exc
        raise KeenableError("Keenable request failed after one rate-limit retry")

    def search(self, query: str, request: dict | None = None) -> list[dict[str, Any]]:
        result = self._invoke(self.search_tool, {"query": query})
        if isinstance(result, dict):
            if isinstance(result.get("results"), list):
                result = result["results"]
            elif isinstance(result.get("organic_results"), list):
                result = result["organic_results"]
        if not isinstance(result, list):
            raise TypeError(f"KeenableSearch returned {type(result).__name__}, expected list")
        return [row for row in result if isinstance(row, dict)][: self.max_pages]

    def fetch_page(self, url: str) -> dict[str, Any]:
        result = self._invoke(self.fetch_tool, {"url": url})
        if not isinstance(result, dict):
            raise TypeError(f"KeenableFetch returned {type(result).__name__}, expected object")
        rows = result.get("results")
        if isinstance(rows, list):
            if not rows:
                raise KeenableError("KeenableFetch returned an empty results list")
            result = rows[0]
        if not isinstance(result, dict):
            raise TypeError("KeenableFetch page result must be an object")
        if result.get("error"):
            error = _error_from_value({"error": result["error"]})
            if error:
                raise error
            raise KeenableError(str(result["error"]))
        return result
