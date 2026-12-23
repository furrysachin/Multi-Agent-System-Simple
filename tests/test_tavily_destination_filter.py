from tools import tavily_tool


def test_goa_web_research_discards_explicit_genoa_and_italy_results(monkeypatch):
    monkeypatch.setenv("TAVILY_API_KEY", "test-key")

    class FakeTavily:
        def __init__(self, api_key):
            assert api_key == "test-key"

        def search(self, query, max_results):
            return {"results": [
                {"title": "Hotels in Genoa", "url": "https://example.com/genoa", "content": "Genoa, Italy hotels"},
                {"title": "Goa beach stays", "url": "https://example.com/goa", "content": "Calangute, Goa, India"},
            ]}

    monkeypatch.setattr(tavily_tool, "TavilyClient", FakeTavily)
    result = tavily_tool.tavily_search("Find hotels in Goa, India")
    assert "Goa beach stays" in result
    assert "Genoa" not in result
    assert "Italy" not in result


def test_tavily_requires_india_identity_for_india_scoped_destination(monkeypatch):
    monkeypatch.setenv("TAVILY_API_KEY", "test-key")

    class FakeTavily:
        def __init__(self, api_key):
            pass

        def search(self, query, max_results):
            return {"results": [
                {"title": "Pune hotels", "url": "https://example.in/pune", "content": "Pune, Maharashtra, India"},
                {"title": "Pune hotels USA", "url": "https://example.com/pune", "content": "Pune, Illinois, USA"},
            ]}

    monkeypatch.setattr(tavily_tool, "TavilyClient", FakeTavily)
    result = tavily_tool.tavily_search(
        "Hotels in Pune, India", destination="Pune, India"
    )
    assert "Pune, Maharashtra, India" in result
    assert "Illinois" not in result
