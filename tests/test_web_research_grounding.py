from travel_planner.grounding import validate_research_item, validate_research_payload
from travel_planner.budget_engine import calculate_budget

def test_grounding_accepts_literal_name_and_price():
    item = {"name": "Express Bus", "price_amount": "899", "source_url": "https://example.com",
            "evidence_snippet": "Express Bus tickets from Pune at ₹899",
            "page_text": "Express Bus tickets from Pune at ₹899"}
    assert validate_research_item(item)[0]

def test_grounding_rejects_missing_price_literal():
    item = {"name": "Express Bus", "price_amount": "899", "source_url": "https://example.com",
            "evidence_snippet": "Express Bus tickets from Pune",
            "page_text": "Express Bus tickets from Pune"}
    valid, errors = validate_research_item(item)
    assert not valid and "price_not_in_evidence" in errors

def test_grounding_rejects_unseen_name():
    item = {"name": "Invented Hotel", "source_url": "https://example.com",
            "evidence_snippet": "A hotel in Calangute",
            "page_text": "A hotel in Calangute"}
    assert not validate_research_item(item)[0]

def test_payload_keeps_rejected_items_for_audit():
    result = validate_research_payload({"items": [{"name": "Fake", "source_url": "https://x.test"}]})
    assert not result["items"] and len(result["rejected_items"]) == 1

def test_budget_only_counts_sourced_comparable_lines():
    items = [
        {"category": "outbound_transport", "amount": 500, "scope": "per_person", "currency": "INR", "source_url": "https://a.test", "evidence_snippet": "₹500"},
        {"category": "return_transport", "amount": 500, "scope": "per_person", "currency": "INR", "source_url": "https://b.test", "evidence_snippet": "₹500"},
        {"category": "stay", "amount": 2000, "scope": "group", "currency": "INR", "source_url": "https://c.test", "evidence_snippet": "₹2000"},
        {"category": "food", "amount": 1000, "scope": "group", "currency": "INR", "source_url": "https://d.test", "evidence_snippet": "₹1000"},
        {"category": "local_transport", "amount": 500, "scope": "group", "currency": "INR", "source_url": "https://e.test", "evidence_snippet": "₹500"},
        {"category": "sightseeing", "amount": 300, "scope": "group", "currency": "INR", "source_url": "https://f.test", "evidence_snippet": "₹300"},
    ]
    result = calculate_budget(items, 2, 10000)
    assert result["estimated_total"] == 5800
    assert result["remaining_buffer"] == 4200
    assert result["complete"]

def test_search_falls_back_to_keyless_provider(monkeypatch):
    from tools import web_research
    monkeypatch.setattr(web_research, "_tavily_search", lambda *args, **kwargs: None)
    monkeypatch.setattr(web_research, "_ddg_search", lambda query, limit: [
        {"title":"Fallback page", "url":"https://fallback.test/page", "content":"fallback", "provider":"DuckDuckGo"}
    ])
    result = web_research.search("unique fallback chain test 20261224", trip_id="fallback-test")
    assert result["status"] == "ok"
    assert result["results"][0]["provider"] == "DuckDuckGo"

def test_image_extraction_requires_validated_image_and_credits_page(monkeypatch):
    from tools import web_research
    class Response:
        status_code = 200
        headers = {"content-type": "image/jpeg", "content-length": "1024"}
        url = "https://cdn.example.test/photo.jpg"
        content = b"x" * 1024
    class Client:
        def __init__(self, *args, **kwargs): pass
        def __enter__(self): return self
        def __exit__(self, *args): return False
        def head(self, url): return Response()
        def get(self, url): return Response()
    monkeypatch.setattr(web_research.httpx, "Client", Client)
    images = web_research.extract_images("https://example.test/place",
        html='<meta property="og:image" content="https://cdn.example.test/photo.jpg">')
    assert images[0]["image_url"] == "https://cdn.example.test/photo.jpg"
    assert images[0]["source_url"] == "https://example.test/place"


def test_search_falls_back_when_tavily_returns_empty_results(monkeypatch):
    from tools import web_research
    calls = []
    def tavily(query, limit, domains):
        calls.append(("tavily", domains))
        return []
    def ddg(query, limit):
        calls.append(("ddg", None))
        return [{"title": "Goa travel", "url": "https://example.test/goa",
                 "content": "Goa travel information", "provider": "DuckDuckGo"}]
    monkeypatch.setattr(web_research, "_tavily_search", tavily)
    monkeypatch.setattr(web_research, "_ddg_search", ddg)
    monkeypatch.setattr(web_research, "_mcp_search", lambda *args: [])
    result = web_research.search("goa test", include_domains=["example.test"])
    assert result["status"] == "ok"
    assert result["provider_used"] == "DuckDuckGo"
    assert result["providers_attempted"] == ["Tavily", "Tavily (unrestricted)", "DuckDuckGo"]
    assert calls == [("tavily", ["example.test"]), ("tavily", None), ("ddg", None)]



def test_total_search_failure_reports_every_provider_diagnostic(monkeypatch):
    from tools import web_research
    monkeypatch.setattr(web_research, "_tavily_search", lambda *args, **kwargs: None)
    monkeypatch.setattr(web_research, "_ddg_search", lambda *args, **kwargs: [])
    monkeypatch.setattr(web_research, "_mcp_search", lambda *args, **kwargs: [])
    monkeypatch.delenv("WEB_MCP_URL", raising=False)
    result = web_research.search("diagnostic failure test 20261224", include_domains=["example.test"])
    assert result["status"] == "unavailable"
    assert result["providers_attempted"] == ["Tavily", "Tavily (unrestricted)", "DuckDuckGo"]
    assert [item["provider"] for item in result["diagnostics"]] == [
        "Tavily (restricted)", "Tavily (unrestricted)", "DuckDuckGo"
    ]
    assert all("latency_ms" in item and "result_count" in item for item in result["diagnostics"])


def test_grounding_uses_fetched_page_text_not_claimed_snippet():
    item = {
        "name": "Express Bus", "price_amount": "899",
        "source_url": "https://example.com/bus",
        "evidence_snippet": "Express Bus tickets from Pune at INR 899",
        "page_text": "Express Bus route information. Fare details are not published.",
    }
    valid, errors = validate_research_item(item)
    assert not valid
    assert "price_not_in_evidence" in errors


def test_search_negative_cache_expires_quickly(monkeypatch):
    from tools import web_research
    calls = {"count": 0}
    def no_results(*args, **kwargs):
        calls["count"] += 1
        return []
    monkeypatch.setattr(web_research, "_tavily_search", no_results)
    monkeypatch.setattr(web_research, "_ddg_search", no_results)
    monkeypatch.setattr(web_research, "_mcp_search", no_results)
    query = "negative cache regression 20261224 unique"
    first = web_research.search(query, trip_id="negative-cache-regression")
    calls_after_first = calls["count"]
    second = web_research.search(query, trip_id="negative-cache-regression")
    assert first["status"] == "unavailable"
    assert second["cached"] is True
    assert calls_after_first > 0
    assert calls["count"] == calls_after_first


def test_fetch_failure_uses_short_negative_cache(monkeypatch):
    from tools import web_research
    calls = {"http": 0}
    monkeypatch.setattr(web_research, "_tavily_extract", lambda url: None)
    monkeypatch.setattr(web_research, "_mcp_call", lambda *args, **kwargs: None)
    class BrokenClient:
        def __init__(self, *args, **kwargs): pass
        def __enter__(self): return self
        def __exit__(self, *args): return False
        def get(self, url):
            calls["http"] += 1
            raise web_research.httpx.ConnectError("offline")
    monkeypatch.setattr(web_research.httpx, "Client", BrokenClient)
    url = "https://negative-fetch.example/page"
    first = web_research.fetch(url)
    second = web_research.fetch(url)
    assert first["status"] == "unavailable"
    assert second["cached"] is True
    assert calls["http"] == 1


def test_search_snippet_cannot_ground_a_claim_without_fetched_page_text():
    item = {
        "name": "Express Bus", "price_amount": "899", "source_url": "https://example.com/bus",
        "evidence_snippet": "Express Bus fare INR 899 per person",
    }
    valid, errors = validate_research_item(item)
    assert not valid
    assert "fetched_page_text_missing" in errors



def test_fetch_reports_each_fallback_provider_and_cache_diagnostics(monkeypatch):
    from tools import web_research

    monkeypatch.delenv("TAVILY_API_KEY", raising=False)
    monkeypatch.delenv("WEB_MCP_URL", raising=False)
    monkeypatch.setattr(web_research, "_tavily_extract", lambda url: None)
    monkeypatch.setattr(web_research, "_mcp_call", lambda *args, **kwargs: None)

    class Response:
        status_code = 200
        headers = {"content-type": "text/html"}
        text = "<html><body>Goa source page with published information.</body></html>"
        def raise_for_status(self):
            return None

    class Client:
        def __init__(self, *args, **kwargs):
            pass
        def __enter__(self):
            return self
        def __exit__(self, *args):
            return False
        def get(self, url):
            return Response()

    monkeypatch.setattr(web_research.httpx, "Client", Client)
    url = "https://fetch-diagnostics.example/page"
    first = web_research.fetch(url)
    assert first["status"] == "ok"
    assert first["providers_attempted"] == ["Tavily Extract", "DuckDuckGo MCP", "httpx"]
    assert [item["status"] for item in first["diagnostics"]] == ["not_configured", "not_configured", "ok"]
    assert all("latency_ms" in item and "result_count" in item for item in first["diagnostics"])

    second = web_research.fetch(url)
    assert second["cached"] is True
    assert all(item["cache_hit"] is True for item in second["diagnostics"])



def test_tavily_image_from_unrelated_page_is_not_attached(monkeypatch):
    from tools import web_research

    class Response:
        status_code = 200
        headers = {"content-type": "image/jpeg", "content-length": "1024"}
        url = "https://cdn.example.test/photo.jpg"
        content = b"x" * 1024

    class Client:
        def __init__(self, *args, **kwargs):
            pass
        def __enter__(self):
            return self
        def __exit__(self, *args):
            return False
        def head(self, url):
            return Response()
        def get(self, url):
            return Response()

    monkeypatch.setattr(web_research.httpx, "Client", Client)
    images = web_research.extract_images(
        "https://example.test/place",
        search_images=[{
            "image_url": "https://cdn.example.test/photo.jpg",
            "source_url": "https://other.example.test/unrelated-place",
        }],
    )
    assert images == []
