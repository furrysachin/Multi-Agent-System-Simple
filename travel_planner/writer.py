"""Reliable OpenAI-compatible writer with optional true SSE token streaming."""
from __future__ import annotations
import json
import os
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

def _stream_completion(response, on_token: Callable[[str], None]) -> tuple[str, dict]:
    """Consume OpenAI-compatible SSE chunks and forward text deltas immediately."""
    parts: list[str] = []
    usage: dict = {}
    for raw_line in response.iter_lines(decode_unicode=True):
        if not raw_line:
            continue
        line = raw_line.decode("utf-8", errors="replace") if isinstance(raw_line, bytes) else str(raw_line)
        if not line.startswith("data:"):
            continue
        data = line[5:].strip()
        if data == "[DONE]":
            break
        try:
            chunk = json.loads(data)
        except (TypeError, ValueError):
            continue
        if not isinstance(chunk, dict):
            continue
        if isinstance(chunk.get("error"), dict):
            raise WriterAPIError(502, str(chunk["error"].get("code") or "stream_error")[:80])
        if isinstance(chunk.get("usage"), dict):
            usage = chunk["usage"]
        choices = chunk.get("choices") or []
        if not choices or not isinstance(choices[0], dict):
            continue
        delta = choices[0].get("delta") or {}
        raw_content = delta.get("content") if isinstance(delta, dict) else None
        text = raw_content if isinstance(raw_content, str) else extract_writer_text(raw_content)
        if text:
            parts.append(text)
            on_token(text)
    return "".join(parts).strip(), usage

def invoke_freemodel_writer(messages, *, api_key: str, base_url: str,
                            models: list[str], timeout: int = 60,
                            http_post: Callable | None = None,
                            sleep: Callable | None = None,
                            on_token: Callable[[str], None] | None = None):
    """Call /chat/completions, optionally stream SSE deltas, retry transient failures."""
    post = http_post or requests.post
    pause = sleep or time.sleep
    endpoint = base_url.rstrip("/") + "/chat/completions"
    headers = {"Authorization": f"Bearer {api_key}", "Content-Type": "application/json",
               "Accept": "text/event-stream" if on_token else "application/json"}
    chat_messages = _serialize_messages(messages)
    try:
        max_tokens = int(os.getenv("FREEMODEL_WRITER_MAX_TOKENS", "4096"))
    except (TypeError, ValueError):
        max_tokens = 4096
    max_tokens = max(1024, min(max_tokens, 8192))
    errors, request_count = [], 0
    for model_name in models:
        for retry in range(2):
            try:
                request_count += 1
                response = post(endpoint, headers=headers, json={
                    "model": model_name, "messages": chat_messages,
                    "temperature": 0,
                    "max_tokens": max_tokens,
                    "stream": bool(on_token),
                }, timeout=(10, timeout), stream=bool(on_token))
                status_code = int(getattr(response, "status_code", 200))
                if status_code >= 400:
                    try:
                        payload = response.json()
                    except Exception:
                        payload = {}
                    error = payload.get("error", {}) if isinstance(payload, dict) else {}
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
                if on_token:
                    content, usage = _stream_completion(response, on_token)
                    if not content:
                        errors.append((model_name, "empty_stream"))
                        break
                    metadata = {"token_usage": usage} if usage else {}
                    return AIMessage(content=content, response_metadata=metadata), model_name != models[0], request_count
                try:
                    payload = response.json()
                except (TypeError, ValueError):
                    raise ValueError("FreeModel returned a non-JSON response.") from None
                if isinstance(payload, str):
                    raw = payload.strip()
                    object_start = raw.find("{")
                    if object_start >= 0:
                        try:
                            nested = json.loads(raw[object_start:])
                            if isinstance(nested, dict) and isinstance(nested.get("error"), dict):
                                payload = nested
                        except (TypeError, ValueError):
                            pass
                if not isinstance(payload, dict):
                    raise ValueError("FreeModel returned a non-object JSON response.")
                error = payload.get("error")
                if isinstance(error, dict):
                    code = error.get("code")
                    if retry == 0:
                        pause(1.0)
                        continue
                    raise WriterAPIError(502, str(code)[:80] if code else None)
                choices = payload.get("choices")
                if not isinstance(choices, list) or not choices or not isinstance(choices[0], dict):
                    raise ValueError("FreeModel response did not contain a chat completion choice.")
                message = choices[0].get("message") or {}
                content = extract_writer_text(message.get("content") if isinstance(message, dict) else None)
                if not content:
                    if retry == 0:
                        pause(1.0)
                        continue
                    errors.append((model_name, "empty_answer"))
                    break
                usage = payload.get("usage")
                metadata = {"token_usage": usage} if isinstance(usage, dict) else {}
                return AIMessage(content=content, response_metadata=metadata), model_name != models[0], request_count
            except (requests.Timeout, requests.ConnectionError):
                if retry == 0:
                    pause(1.0)
                    continue
                errors.append((model_name, "NetworkTimeoutOrConnectionError"))
                break
            except Exception as exc:
                errors.append((model_name, describe_writer_error(exc).strip(" ()")))
                break
    failures = ", ".join(f"{model}: {reason}" for model, reason in errors)
    raise RuntimeError(f"All itinerary writer models failed ({failures}).")
