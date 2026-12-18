"""Minimal PostgreSQL-backed accounts and per-user saved-trip storage.

Authentication is opt-in until AUTH_SECRET_KEY is configured. Passwords are
stored as salted scrypt hashes; bearer tokens are HMAC-SHA256 signed and expire.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import re
import secrets
import time
import uuid
from typing import Any

from dotenv import load_dotenv
load_dotenv()

TOKEN_TTL_SECONDS = 8 * 60 * 60
EMAIL_RE = re.compile(r"^[^\s@]+@[^\s@]+\.[^\s@]+$")


class AccountError(ValueError):
    pass


class AccountExistsError(AccountError):
    pass


def _secret() -> bytes:
    value = os.getenv("AUTH_SECRET_KEY", "")
    if len(value) < 32:
        raise RuntimeError("AUTH_SECRET_KEY must contain at least 32 characters to enable account sessions.")
    return value.encode("utf-8")


def _connect():
    dsn = os.getenv("DATABASE_URL")
    if not dsn:
        raise RuntimeError("DATABASE_URL is not configured.")
    import psycopg
    from psycopg.rows import dict_row
    return psycopg.connect(dsn, autocommit=True, row_factory=dict_row)


def initialize_schema() -> None:
    statements = [
        """
        CREATE TABLE IF NOT EXISTS app_users (
            id TEXT PRIMARY KEY,
            email TEXT NOT NULL UNIQUE,
            password_hash TEXT NOT NULL,
            created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS saved_trips (
            id TEXT PRIMARY KEY,
            user_id TEXT NOT NULL REFERENCES app_users(id) ON DELETE CASCADE,
            title TEXT NOT NULL,
            request_text TEXT NOT NULL,
            answer TEXT NOT NULL,
            dashboard JSONB NOT NULL DEFAULT '{}'::jsonb,
            created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
            updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
        )
        """,
        "CREATE INDEX IF NOT EXISTS saved_trips_user_updated_idx ON saved_trips(user_id, updated_at DESC)",
    ]
    with _connect() as conn:
        for statement in statements:
            conn.execute(statement)


def _hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(password.encode("utf-8"), salt=salt, n=2**14, r=8, p=1, dklen=32)
    return "scrypt$16384$8$1$" + base64.urlsafe_b64encode(salt).decode() + "$" + base64.urlsafe_b64encode(digest).decode()


def _verify_password(password: str, encoded: str) -> bool:
    try:
        scheme, n, r, p, salt_text, digest_text = encoded.split("$", 5)
        if scheme != "scrypt":
            return False
        salt = base64.urlsafe_b64decode(salt_text.encode())
        expected = base64.urlsafe_b64decode(digest_text.encode())
        actual = hashlib.scrypt(
            password.encode("utf-8"), salt=salt, n=int(n), r=int(r), p=int(p), dklen=len(expected)
        )
        return hmac.compare_digest(actual, expected)
    except (ValueError, TypeError):
        return False


def _b64encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _b64decode(value: str) -> bytes:
    return base64.urlsafe_b64decode(value + "=" * (-len(value) % 4))


def create_access_token(user_id: str) -> str:
    now = int(time.time())
    payload = {"sub": user_id, "iat": now, "exp": now + TOKEN_TTL_SECONDS}
    body = _b64encode(json.dumps(payload, separators=(",", ":"), sort_keys=True).encode())
    signature = hmac.new(_secret(), body.encode(), hashlib.sha256).digest()
    return body + "." + _b64encode(signature)


def verify_access_token(token: str) -> str:
    try:
        body, signature_text = token.split(".", 1)
        expected = hmac.new(_secret(), body.encode(), hashlib.sha256).digest()
        if not hmac.compare_digest(expected, _b64decode(signature_text)):
            raise AccountError("Invalid session.")
        payload = json.loads(_b64decode(body))
        if int(payload.get("exp", 0)) <= int(time.time()) or not payload.get("sub"):
            raise AccountError("Session expired.")
        return str(payload["sub"])
    except AccountError:
        raise
    except Exception as exc:
        raise AccountError("Invalid session.") from exc


def register_user(email: str, password: str) -> dict[str, Any]:
    normalized = email.strip().lower()
    if not EMAIL_RE.fullmatch(normalized):
        raise AccountError("Enter a valid email address.")
    if len(password) < 12:
        raise AccountError("Password must contain at least 12 characters.")
    initialize_schema()
    user_id = str(uuid.uuid4())
    with _connect() as conn:
        row = conn.execute(
            "INSERT INTO app_users (id, email, password_hash) VALUES (%s, %s, %s) "
            "ON CONFLICT (email) DO NOTHING RETURNING id, email, created_at",
            (user_id, normalized, _hash_password(password)),
        ).fetchone()
    if not row:
        raise AccountExistsError("An account with this email already exists.")
    return dict(row)


def authenticate_user(email: str, password: str) -> dict[str, Any] | None:
    normalized = email.strip().lower()
    initialize_schema()
    with _connect() as conn:
        row = conn.execute(
            "SELECT id, email, password_hash, created_at FROM app_users WHERE email = %s",
            (normalized,),
        ).fetchone()
    if not row or not _verify_password(password, row["password_hash"]):
        return None
    return {"id": row["id"], "email": row["email"], "created_at": row["created_at"]}


def get_user(user_id: str) -> dict[str, Any] | None:
    initialize_schema()
    with _connect() as conn:
        row = conn.execute(
            "SELECT id, email, created_at FROM app_users WHERE id = %s", (user_id,)
        ).fetchone()
    return dict(row) if row else None


def save_trip(user_id: str, request_text: str, answer: str, dashboard: dict[str, Any] | None = None,
              title: str | None = None) -> dict[str, Any]:
    if not request_text.strip() or not answer.strip():
        raise AccountError("Trip request and answer cannot be empty.")
    dashboard_payload = dashboard or {}
    if len(request_text) > 4000 or len(answer) > 100000 or len(json.dumps(dashboard_payload, ensure_ascii=False, default=str)) > 100000:
        raise AccountError("Trip content exceeds the allowed size.")
    initialize_schema()
    from psycopg.types.json import Jsonb
    trip_id = str(uuid.uuid4())
    trip_title = (title or " ".join(request_text.split()[:7])).strip()[:120] or "Saved trip"
    with _connect() as conn:
        row = conn.execute(
            "INSERT INTO saved_trips (id, user_id, title, request_text, answer, dashboard) "
            "VALUES (%s, %s, %s, %s, %s, %s) RETURNING id, title, request_text, answer, dashboard, created_at, updated_at",
            (trip_id, user_id, trip_title, request_text, answer, Jsonb(dashboard or {})),
        ).fetchone()
    return dict(row)


def list_trips(user_id: str) -> list[dict[str, Any]]:
    initialize_schema()
    with _connect() as conn:
        rows = conn.execute(
            "SELECT id, title, request_text, created_at, updated_at FROM saved_trips "
            "WHERE user_id = %s ORDER BY updated_at DESC LIMIT 100",
            (user_id,),
        ).fetchall()
    return [dict(row) for row in rows]


def get_trip(user_id: str, trip_id: str) -> dict[str, Any] | None:
    initialize_schema()
    with _connect() as conn:
        row = conn.execute(
            "SELECT id, title, request_text, answer, dashboard, created_at, updated_at "
            "FROM saved_trips WHERE id = %s AND user_id = %s",
            (trip_id, user_id),
        ).fetchone()
    return dict(row) if row else None


def delete_trip(user_id: str, trip_id: str) -> bool:
    initialize_schema()
    with _connect() as conn:
        cursor = conn.execute(
            "DELETE FROM saved_trips WHERE id = %s AND user_id = %s",
            (trip_id, user_id),
        )
    return cursor.rowcount > 0
