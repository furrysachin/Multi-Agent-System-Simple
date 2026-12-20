"""Reliable, bounded chat-completion adapter for the FreeModel OpenAI-compatible API."""
from __future__ import annotations
import time
from typing import Callable
import requests
from langchain_core.messages import AIMessage
from travel_planner.quality import describe_writer_error, extract_writer_text

class WriterAPIError(RuntimeError):
    """Provider error carrying only safe status/code metadata."""
    def __init__(self, status_code: int, code: str | None = None):
        self.status_code = status_code
        self.body = {"error": {"code": code}} if code else {}
        super().__init__(f"FreeModel request failed (HTTP {status_code}).")

def _serialize_messages(messages) -> list[dict[str, str]]:
    roles = {"system": "system", "human": "user", "ai": "assistant"}
    payload = []
    for message in messages:
        role = roles.get(getattr(message, "type", ""), "user")
        content = getattr(message, "content", message)
        if not isinstance(content, str):
            content = extract_writer_text(content)
        if content:
            payload.append({"role": role, "content": content})
    return payload

def invoke_freemodel_writer(messages, *, api_key: str, base_url: str,
                            models: list[str], timeout: int = 60,
                            http_post: Callable | None = None,
                            sleep: Callable | None = None):
    """Call /chat/completions, normalize replies and retry transient provider errors once."""
    post = http_post or requests.post
    pause = sleep or time.sleep
    endpoint = base_url.rstrip("/") + "/chat/completions"
    headers = {"Authorization": f"Bearer {api_key}", "Content-Type": "application/json", "Accept": "application/json"}
    chat_messages = _serialize_messages(messages)
    errors, request_count = [], 0
    for model_name in models:
        for retry in range(2):
            try:
                request_count += 1
                response = post(endpoint, headers=headers, json={
                    "model": model_name, "messages": chat_messages,
                    "temperature": 0, "max_tokens": 2048, "stream": False,
                }, timeout=(10, timeout))
                try:
                    payload = response.json()
                except (TypeError, ValueError):
                    raise ValueError("FreeModel returned a non-JSON response.") from None
                if not isinstance(payload, dict):
                    raise ValueError("FreeModel returned a non-object JSON response.")
                status_code = int(getattr(response, "status_code", 200))
                if status_code >= 400:
                    error = payload.get("error") or {}
                    code = error.get("code") if isinstance(error, dict) else None
                    if status_code in {429, 500, 502, 503, 504} and retry == 0:
                        raw_delay = getattr(response, "headers", {}).get("Retry-After", "1")
                        try:
                            delay = max(0.0, min(float(raw_delay), 3.0))
                        except (TypeError, ValueError):
                            delay = 1.0
                        pause(delay)
                        continue
                    raise WriterAPIError(status_code, str(code)[:80] if code else None)
                choices = payload.get("choices")
                if not isinstance(choices, list) or not choices or not isinstance(choices[0], dict):
                    raise ValueError("FreeModel response did not contain a chat completion choice.")
                message = choices[0].get("message") or {}
                content = extract_writer_text(message.get("content") if isinstance(message, dict) else None)
                if not content:
                    errors.append((model_name, "empty_answer"))
                    break
                usage = payload.get("usage")
                metadata = {"token_usage": usage} if isinstance(usage, dict) else {}
                return AIMessage(content=content, response_metadata=metadata), model_name != models[0], request_count
            except Exception as exc:
                errors.append((model_name, describe_writer_error(exc).strip(" ()")))
                break
    failures = ", ".join(f"{model}: {reason}" for model, reason in errors)
    raise RuntimeError(f"All itinerary writer models failed ({failures}).")
