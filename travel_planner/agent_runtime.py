"""Bounded, retryable execution for independent travel research agents.

Timed-out worker threads may finish in the background, but the graph node returns
within its deadline so unrelated agents and final synthesis can continue.
"""
from __future__ import annotations

import time
from concurrent.futures import ThreadPoolExecutor, TimeoutError as FutureTimeout
from typing import Any, Callable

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
            return None, {
                "status": "timeout",
                "attempts": attempt,
                "duration_ms": round((time.perf_counter() - started) * 1000, 1),
                "timeout_seconds": timeout_seconds,
                "error": f"{agent_name} exceeded its {timeout_seconds}s deadline",
            }
        except Exception as exc:  # provider failures must not cancel sibling agents
            last_error = type(exc).__name__
            if attempt < attempts:
                continue
            return None, {
                "status": "error",
                "attempts": attempt,
                "duration_ms": round((time.perf_counter() - started) * 1000, 1),
                "error": last_error,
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
        result, status = run_agent_safely(
            agent_name, worker, state,
            timeout_seconds=timeout_seconds,
            max_attempts=max_attempts,
        )
        if result is None:
            updates = {result_key: fallback}
        elif isinstance(result, dict) and result_key in result:
            # Workers already return LangGraph state updates. Merge them instead
            # of nesting the complete update under result_key.
            updates = dict(result)
        else:
            updates = {result_key: result}

        nested_statuses = updates.pop("agent_statuses", {}) or {}
        return {
            **updates,
            "agent_statuses": {**nested_statuses, agent_name: status},
        }
    return node
