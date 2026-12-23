import sys
import types

from tools.keenable_tool import keenable_search_fetch


def test_keenable_search_fetch_normalizes_search_and_fetch(monkeypatch):
    class FakeSearch:
        def invoke(self, payload):
            assert "India" in payload["query"]
            return [
                {"title": "Official hotel", "url": "https://example.in/hotel", "content": "Property details"},
                {"title": "Unsafe URL", "url": "javascript:alert(1)", "content": "ignore"},
                {"title": "Genoa Hotel Italy", "url": "https://example.it/hotel", "content": "Genoa, Italy"},
            ]

    class FakeFetch:
        def invoke(self, payload):
            assert payload["url"] == "https://example.in/hotel"
            return {"content": "Fetched official property page"}

    monkeypatch.setitem(sys.modules, "langchain_keenable", types.SimpleNamespace(
        KeenableSearch=FakeSearch, KeenableFetch=FakeFetch
    ))
    result = keenable_search_fetch("Hotels in Goa, India", max_results=3, fetch_limit=2)

    assert result["status"] == "web_results"
    assert len(result["results"]) == 1
    assert result["results"][0]["page_content"] == "Fetched official property page"
    assert result["results"][0]["evidence_type"] == "web_research"
    assert "not live inventory" in result["note"].lower()


def test_keenable_search_fetch_handles_missing_package(monkeypatch):
    monkeypatch.setitem(sys.modules, "langchain_keenable", None)
    result = keenable_search_fetch("Hotels in Pune, India")

    assert result["status"] == "not_installed"
    assert result["results"] == []


def test_keenable_search_fetch_handles_provider_failure(monkeypatch):
    class BrokenSearch:
        def invoke(self, payload):
            raise TimeoutError("provider timeout")

    class UnusedFetch:
        def invoke(self, payload):
            raise AssertionError("fetch should not be called")

    monkeypatch.setitem(sys.modules, "langchain_keenable", types.SimpleNamespace(
        KeenableSearch=BrokenSearch, KeenableFetch=UnusedFetch
    ))
    result = keenable_search_fetch("Trains Delhi to Pune India")

    assert result["status"] == "provider_error"
    assert "TimeoutError" in result["reason"]
    assert result["results"] == []


def test_keenable_search_fetch_surfaces_tool_error_string(monkeypatch):
    class ErrorSearch:
        def invoke(self, payload):
            return "Error: rate limit exceeded TAVILY_API_KEY=topsecret"

    class UnusedFetch:
        def invoke(self, payload):
            raise AssertionError("fetch should not be called")

    monkeypatch.setitem(sys.modules, "langchain_keenable", types.SimpleNamespace(
        KeenableSearch=ErrorSearch, KeenableFetch=UnusedFetch
    ))
    result = keenable_search_fetch("Hotels in Goa, India")

    assert result["status"] == "provider_error"
    assert "rate limit" in result["reason"].lower()
    assert "topsecret" not in result["reason"]
    assert result["results"] == []


def test_keenable_fetch_error_string_is_not_added_as_page_content(monkeypatch):
    class FakeSearch:
        def invoke(self, payload):
            return [{"title": "Goa tourism", "url": "https://example.in/goa", "snippet": "Goa India"}]

    class ErrorFetch:
        def invoke(self, payload):
            return "Error: HTTP 429 rate limit exceeded TAVILY_API_KEY=secret"

    monkeypatch.setitem(sys.modules, "langchain_keenable", types.SimpleNamespace(
        KeenableSearch=FakeSearch, KeenableFetch=ErrorFetch
    ))
    result = keenable_search_fetch("Goa India tourism", max_results=1, fetch_limit=1)

    assert result["status"] == "web_results"
    assert result["results"][0]["snippet"] == "Goa India"
    assert result["results"][0]["page_content"] == ""


def test_keenable_search_filters_non_india_results_for_india_destination(monkeypatch):
    class FakeSearch:
        def invoke(self, payload):
            return [
                {"title": "Goa resort", "url": "https://example.in/goa", "snippet": "Calangute, Goa, India"},
                {"title": "Goa resort overseas", "url": "https://example.com/goa", "snippet": "Goa, Queensland, Australia"},
            ]

    class FakeFetch:
        def invoke(self, payload):
            return {"content": "Goa India property details"}

    monkeypatch.setitem(sys.modules, "langchain_keenable", types.SimpleNamespace(
        KeenableSearch=FakeSearch, KeenableFetch=FakeFetch
    ))
    result = keenable_search_fetch(
        "Hotels in Goa, India", max_results=3, fetch_limit=2, destination="Goa, India"
    )

    assert result["status"] == "web_results"
    assert len(result["results"]) == 1
    assert result["rejected_destination_records"] == 1
    assert result["results"][0]["title"] == "Goa resort"
