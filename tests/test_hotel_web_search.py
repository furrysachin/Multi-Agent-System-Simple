from __future__ import annotations

from tools import hotel_web_search


def test_no_provider_keys_returns_explicit_not_configured(monkeypatch):
    for key in ("TAVILY_API_KEY", "BRAVE_SEARCH_API_KEY", "FIRECRAWL_API_KEY",
                "SERPER_API_KEY", "EXA_API_KEY"):
        monkeypatch.delenv(key, raising=False)
    result = hotel_web_search.search_hotel_web("Goa", "2027-01-10", "2027-01-12", 2)
    assert result["status"] == "not_configured"
    assert result["hotels"] == []


def test_search_normalizes_source_and_never_claims_live_availability(monkeypatch):
    monkeypatch.setenv("TAVILY_API_KEY", "test-key")
    monkeypatch.setattr(hotel_web_search, "_SEARCHERS", {
        "Tavily": lambda query, limit: [{
            "title": "Sample Goa Hotel",
            "url": "https://example.com/hotel",
            "content": "Address: Candolim, North Goa. Stay from INR 4,500 per night in Goa",
            "image_url": "https://example.com/hotel.jpg",
        }]
    })
    result = hotel_web_search.search_hotel_web("Goa", "2027-01-10", "2027-01-12", 2)
    assert result["status"] == "web_results"
    hotel = result["hotels"][0]
    assert hotel["name"] == "Sample Goa Hotel"
    assert hotel["price"] == "INR 4,500"\n    assert hotel["location"] == "Candolim, North Goa"
    assert hotel["price_status"] == "snippet_evidence"
    assert hotel["availability_status"] == "not_verified"
    assert hotel["source_url"] == "https://example.com/hotel"
    assert hotel["image_url"] == "https://example.com/hotel.jpg"
    assert hotel["location"] is None


def test_ignores_non_https_sources_and_deduplicates(monkeypatch):
    monkeypatch.setenv("TAVILY_API_KEY", "test-key")
    monkeypatch.setattr(hotel_web_search, "_SEARCHERS", {
        "Tavily": lambda query, limit: [
            {"title": "Same Hotel", "url": "http://insecure.example/hotel", "content": ""},
            {"title": "Same Hotel", "url": "https://example.com/hotel", "content": ""},
            {"title": "Same Hotel", "url": "https://example.com/duplicate", "content": ""},
        ]
    })
    result = hotel_web_search.search_hotel_web("Goa", None, None, 1)
    assert len(result["hotels"]) == 1
    assert result["hotels"][0]["source_url"] == "https://example.com/hotel"


def test_provider_error_isolated(monkeypatch):
    monkeypatch.setenv("TAVILY_API_KEY", "test-key")
    monkeypatch.setattr(hotel_web_search, "_SEARCHERS", {
        "Tavily": lambda query, limit: (_ for _ in ()).throw(TimeoutError("timeout"))
    })
    result = hotel_web_search.search_hotel_web("Goa", None, None, 1)
    assert result["status"] == "provider_error"
    assert result["provider_statuses"]["Tavily"]["status"] == "provider_error"
