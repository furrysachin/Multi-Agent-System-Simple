"""Bounded, retryable execution for independent travel research agents.

Timed-out worker threads may finish in the background, but the graph node returns
within its deadline so unrelated agents and final synthesis can continue.
"""
from __future__ import annotations

import time
import logging
import re
import traceback
import uuid
from langgraph.config import get_stream_writer
from concurrent.futures import ThreadPoolExecutor, TimeoutError as FutureTimeout
from typing import Any, Callable

def _redact_diagnostic(value: str, limit: int = 1200) -> str:
    value = re.sub(r"[\t]+", " ", value).strip()
    value = re.sub(
        r"(?i)(api[_ -]?key|authorization|access[_ -]?token|password)(\s*[:=]\s*)[^\s,;]+",
        r"\1\2[REDACTED]", value,
    )
    value = re.sub(r"(?i)\bBearer\s+[^\s,;]+", "Bearer [REDACTED]", value)
    value = re.sub(r"(?i)\b(sk-[A-Za-z0-9_-]{8,})\b", "[REDACTED_TOKEN]", value)
    return value[:limit]


# A bounded pool prevents repeated timeouts from creating unlimited threads.
_AGENT_POOL = ThreadPoolExecutor(max_workers=12, thread_name_prefix="travel-agent")


def run_agent_safely(
    agent_name: str,
    worker: Callable[[dict], Any],
    state: dict,
    *,
    timeout_seconds: float = 35,
    max_attempts: int = 2,
) -> tuple[Any, dict]:
    """Run one specialist with a bounded wait and retry on ordinary exceptions."""
    started = time.perf_counter()
    attempts = max(1, int(max_attempts))
    last_error = "unknown"
    for attempt in range(1, attempts + 1):
        future = _AGENT_POOL.submit(worker, state)
        try:
            result = future.result(timeout=max(0.1, float(timeout_seconds)))
            return result, {
                "status": "success",
                "attempts": attempt,
                "duration_ms": round((time.perf_counter() - started) * 1000, 1),
            }
        except FutureTimeout:
            future.cancel()
            traceback_id = uuid.uuid4().hex[:12]
            message = f"{agent_name} exceeded its {timeout_seconds}s deadline"
            return None, {
                "status": "timeout", "attempts": attempt,
                "duration_ms": round((time.perf_counter() - started) * 1000, 1),
                "timeout_seconds": timeout_seconds, "error": "TimeoutError",
                "error_type": "TimeoutError", "message": message,
                "traceback_id": traceback_id,
            }
        except Exception as exc:  # provider failures must not cancel sibling agents
            last_error = type(exc).__name__
            traceback_id = uuid.uuid4().hex[:12]
            safe_message = _redact_diagnostic(str(exc), 300) or last_error
            safe_traceback = _redact_diagnostic(traceback.format_exc(), 5000)
            logging.error(
                "Research agent %s failed (attempt %s, traceback_id=%s): %s",
                agent_name, attempt, traceback_id, safe_traceback,
            )
            if attempt < attempts:
                continue
            return None, {
                "status": "error", "attempts": attempt,
                "duration_ms": round((time.perf_counter() - started) * 1000, 1),
                "error": last_error, "error_type": last_error,
                "message": safe_message, "traceback_id": traceback_id,
            }
    return None, {
        "status": "error",
        "attempts": attempts,
        "duration_ms": round((time.perf_counter() - started) * 1000, 1),
        "error": last_error,
    }


def safe_agent_node(
    agent_name: str,
    worker: Callable[[dict], Any],
    result_key: str,
    *,
    timeout_seconds: float = 35,
    max_attempts: int = 2,
    fallback: Any = "",
):
    """Build a LangGraph node that always returns a result and agent status."""
    def node(state: dict) -> dict:
        try:
            get_stream_writer()({"type": "agent_status", "agent": agent_name, "status": "running"})
        except RuntimeError:
            pass
        result, status = run_agent_safely(
            agent_name, worker, state,
            timeout_seconds=timeout_seconds,
            max_attempts=max_attempts,
        )
        if result is None:
            update = {result_key: fallback}
            if status.get("status") == "success":
                status = {**status, "status": "degraded/no_evidence",
                          "message": "Worker returned no result."}
        elif isinstance(result, dict) and result_key in result:
            update = dict(result)
        else:
            update = {result_key: result}
        payload = update.get(result_key)
        if isinstance(payload, dict) and isinstance(payload.get("extraction_llm_calls"), int):
            update["research_llm_calls"] = payload["extraction_llm_calls"]
        status = {
            **status,
            "execution_status": "failed" if status.get("status") in {"error", "timeout"} else "success",
        }
        if status.get("status") == "success" and isinstance(payload, dict) and isinstance(payload.get("items"), list):
            if not payload["items"]:
                status = {**status, "status": "degraded/no_evidence",
                          "research_status": "degraded/no_evidence",
                          "message": "Worker executed but returned no grounded research items."}
            else:
                status = {**status, "research_status": "success"}
        elif status.get("status") == "success" and agent_name == "budget_agent":
            summary = update.get("budget_summary") or {}
            if not summary.get("complete"):
                status = {**status, "status": "degraded/no_evidence",
                          "research_status": "degraded/no_evidence",
                          "message": "Budget calculation ran, but required sourced cost categories are missing."}
            else:
                status = {**status, "research_status": "success"}
        elif status.get("status") == "success" and agent_name == "flight_agent":
            value = str(update.get(result_key, "")).casefold()
            if any(word in value for word in ("disabled", "skipped", "unavailable", "not configured")):
                status = {**status, "status": "degraded/no_evidence",
                          "research_status": "degraded/no_evidence",
                          "message": "Flight provider did not return ticket fare evidence."}
            else:
                status = {**status, "research_status": "success"}
        elif status.get("status") == "success" and agent_name == "free_provider_agent":
            context = update.get(result_key) or {}
            useful_keys = {
                "public_fare_results", "public_hotel_results", "schedule_results",
                "bus_results", "place_results", "weather", "route_estimate",
            }
            has_results = isinstance(context, dict) and any(
                key in useful_keys and isinstance(value, dict)
                and str(value.get("status", "ok")).casefold() not in {"error", "unavailable", "disabled", "skipped"}
                and any(value.get(field) for field in (
                    "flights", "fares", "offers", "hotels", "trains", "schedules",
                    "buses", "places", "daily", "geometry", "route", "results",
                ))
                for key, value in context.items()
            )
            if not has_results:
                status = {**status, "status": "degraded/no_evidence",
                          "research_status": "degraded/no_evidence",
                          "message": "Optional providers returned no usable travel data."}
            else:
                status = {**status, "research_status": "success"}
        else:
            status = {**status, "research_status": "not_applicable"}
        try:
            get_stream_writer()({"type": "agent_status", "agent": agent_name,
                                 "status": status.get("status", "error"),
                                 "duration_ms": status.get("duration_ms")})
        except RuntimeError:
            pass
        update["agent_statuses"] = {agent_name: status}
        return update
    return node


def safe_mapping_agent_node(
    agent_name: str,
    worker: Callable[[dict], Any],
    *,
    fallback: dict | None = None,
    timeout_seconds: float = 35,
    max_attempts: int = 1,
):
    """Execute a state-mapping node safely and always return a valid partial mapping."""
    def node(state: dict) -> dict:
        try:
            get_stream_writer()({"type": "agent_status", "agent": agent_name, "status": "running"})
        except RuntimeError:
            pass
        result, status = run_agent_safely(
            agent_name, worker, state,
            timeout_seconds=timeout_seconds,
            max_attempts=max_attempts,
        )
        update = dict(result) if isinstance(result, dict) else dict(fallback or {})
        status = {**status,
                  "execution_status": "success" if status.get("status") == "success" else "failed",
                  "research_status": "not_applicable"}
        if agent_name == "grounding_validator":
            payloads = update.get("validated_research") or {}
            grounded = sum(
                len(payload.get("items", []))
                for payload in payloads.values() if isinstance(payload, dict)
            )
            status["grounded_items"] = grounded
            if grounded == 0:
                status["status"] = "degraded/no_evidence"
                status["research_status"] = "degraded/no_evidence"
                status["message"] = "Grounding validator accepted zero source-backed items."
        update["agent_statuses"] = {agent_name: status}
        try:
            get_stream_writer()({"type": "agent_status", "agent": agent_name,
                                 "status": status.get("status", "error"),
                                 "duration_ms": status.get("duration_ms")})
        except RuntimeError:
            pass
        return update
    return node
