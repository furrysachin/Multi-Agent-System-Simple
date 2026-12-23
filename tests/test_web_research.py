from tools import web_research


def test_tavily_is_preferred_and_keenable_is_not_called(monkeypatch):
    monkeypatch.setattr(
        "tools.tavily_tool.tavily_search",
        lambda query, max_results=5, destination=None: "WEB SEARCH RESULTS\n\n1. Goa hotel\nSource: https://example.in/hotel\nSummary: Goa, India",
    )
    monkeypatch.setattr(
        web_research,
        "keenable_search_fetch",
        lambda *args, **kwargs: (_ for _ in ()).throw(AssertionError("Keenable should not run")),
    )

    result = web_research.search_web_research("Hotels in Goa, India", destination="Goa, India")

    assert result["status"] == "web_results"
    assert result["provider"] == "Tavily"
    assert result["fallback_used"] is False
    assert "https://example.in/hotel" in result["text"]


def test_keenable_is_used_when_tavily_is_unavailable(monkeypatch):
    monkeypatch.setattr(
        "tools.tavily_tool.tavily_search",
        lambda *args, **kwargs: (_ for _ in ()).throw(RuntimeError("missing key")),
    )
    monkeypatch.setattr(web_research, "keenable_search_fetch", lambda *args, **kwargs: {
        "status": "web_results",
        "results": [{
            "title": "Official Goa tourism",
            "url": "https://example.in/goa",
            "snippet": "Goa, India visitor information",
            "page_content": "Official visitor information",
        }],
    })

    result = web_research.search_web_research("Goa India tourism", destination="Goa, India")

    assert result["status"] == "web_results"
    assert result["provider"] == "Keenable Search + Fetch"
    assert result["fallback_used"] is True
    assert "Fetched page excerpt" in result["text"]
    assert "https://example.in/goa" in result["text"]


def test_empty_tavily_results_trigger_keenable(monkeypatch):
    monkeypatch.setattr(
        "tools.tavily_tool.tavily_search",
        lambda *args, **kwargs: "No web research results were returned.",
    )
    monkeypatch.setattr(web_research, "keenable_search_fetch", lambda *args, **kwargs: {
        "status": "web_results",
        "results": [{"title": "Goa", "url": "https://example.in", "snippet": "Goa India"}],
    })

    result = web_research.search_web_research("Goa India", destination="Goa, India")

    assert result["provider"] == "Keenable Search + Fetch"


def test_both_search_providers_fail_gracefully(monkeypatch):
    monkeypatch.setattr(
        "tools.tavily_tool.tavily_search",
        lambda *args, **kwargs: (_ for _ in ()).throw(TimeoutError("Tavily timeout")),
    )
    monkeypatch.setattr(web_research, "keenable_search_fetch", lambda *args, **kwargs: {
        "status": "provider_error",
        "reason": "rate limited",
        "results": [],
    })

    result = web_research.search_web_research("Hotels in Pune, India")

    assert result["status"] == "unavailable"
    assert "Do not invent prices" in result["text"]
    assert result["tavily_error"] == "TimeoutError"
