import pytest

from travel_planner import accounts


def test_scrypt_password_hash_round_trip():
    encoded = accounts._hash_password("correct horse battery staple")
    assert encoded.startswith("scrypt$")
    assert accounts._verify_password("correct horse battery staple", encoded)
    assert not accounts._verify_password("incorrect password", encoded)


def test_signed_access_token_round_trip_and_expiry(monkeypatch):
    monkeypatch.setenv("AUTH_SECRET_KEY", "test-secret-key-that-is-at-least-32-characters")
    token = accounts.create_access_token("user-123")
    assert accounts.verify_access_token(token) == "user-123"

    monkeypatch.setattr(accounts.time, "time", lambda: 4_000_000_000)
    with pytest.raises(accounts.AccountError, match="expired"):
        accounts.verify_access_token(token)


def test_token_rejects_tampering(monkeypatch):
    monkeypatch.setenv("AUTH_SECRET_KEY", "test-secret-key-that-is-at-least-32-characters")
    token = accounts.create_access_token("user-123")
    body, signature = token.split(".", 1)
    tampered = body[:-1] + ("A" if body[-1] != "A" else "B") + "." + signature
    with pytest.raises(accounts.AccountError):
        accounts.verify_access_token(tampered)


def test_auth_requires_a_strong_server_secret(monkeypatch):
    monkeypatch.setenv("AUTH_SECRET_KEY", "too-short")
    with pytest.raises(RuntimeError, match="32 characters"):
        accounts.create_access_token("user-123")
