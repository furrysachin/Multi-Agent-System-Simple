import pytest


def test_backend_import_does_not_initialize_database_graph():
    import backend
    assert backend._travel_graph is None
    assert backend._pool is None


def test_database_health_reports_missing_database_url(monkeypatch):
    import backend
    monkeypatch.delenv("DATABASE_URL", raising=False)
    result = backend.database_health()
    assert result["status"] == "down"
    assert result["host"] == "not configured"


def test_graph_failure_reports_database_host_without_credentials(monkeypatch):
    import backend
    monkeypatch.setenv("DATABASE_URL", "postgresql://user:secret@db.example.test:5432/travel")
    monkeypatch.setenv("ALLOW_IN_MEMORY_CHECKPOINTS", "false")
    monkeypatch.setattr(backend, "_travel_graph", None)
    monkeypatch.setattr(backend, "_pool", None)
    def broken_pool(**kwargs):
        raise OSError("connection refused")
    monkeypatch.setattr(backend, "ConnectionPool", broken_pool)
    with pytest.raises(RuntimeError, match="PostgreSQL unreachable.*db.example.test"):
        backend.get_travel_graph()


def test_memory_checkpoint_fallback_requires_explicit_development_flag(monkeypatch):
    import backend
    sentinel = object()
    monkeypatch.setenv("DATABASE_URL", "")
    monkeypatch.setenv("ALLOW_IN_MEMORY_CHECKPOINTS", "true")
    monkeypatch.setenv("APP_ENV", "development")
    monkeypatch.setattr(backend, "_travel_graph", None)
    monkeypatch.setattr(backend.workflow, "compile", lambda **kwargs: sentinel)
    assert backend.get_travel_graph() is sentinel
