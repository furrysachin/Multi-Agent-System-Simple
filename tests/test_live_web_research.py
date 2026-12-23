"""Opt-in public web smoke tests: pytest -m live tests/test_live_web_research.py."""
import pytest
from tools.web_research import search
pytestmark = pytest.mark.live

@pytest.mark.parametrize("query", [
    "Pune Goa overnight bus ticket price", "Delhi Goa sleeper train fare",
    "Mumbai Jaipur bus fare", "Bengaluru Coorg bus price",
    "Chennai Pondicherry bus fare",
])
def test_live_search_returns_source_metadata(query):
    result = search(query, max_results=3)
    assert result["status"] in {"ok", "unavailable", "search_cap_reached"}
    assert result.get("fetched_at")
    assert all(row.get("url", "").startswith(("http://", "https://")) for row in result["results"])
