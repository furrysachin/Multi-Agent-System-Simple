import json
from pathlib import Path

import httpx
import pytest

from food_agent.agent import FoodAgent
from food_agent.serpapi_provider import SerpApiFoodProvider

GOLDEN_PATH = Path(__file__).parent.parent / "evals" / "food_golden.jsonl"
GOLDENS = [
    json.loads(line)
    for line in GOLDEN_PATH.read_text("utf-8").splitlines()
    if line
]


def row(name, rating, reviews, lat=18.52, state="Open"):
    return {
        "title": name,
        "rating": rating,
        "reviews": reviews,
        "open_state": state,
        "gps_coordinates": {"latitude": lat, "longitude": 73.85},
    }


def request(**extra):
    return {"latitude": 18.52, "longitude": 73.85, **extra}


def agent(status=200, body=None):
    transport = httpx.MockTransport(
        lambda _: httpx.Response(status, json=body or {})
    )
    client = httpx.Client(transport=transport)
    return FoodAgent(SerpApiFoodProvider("secret-key", client))


@pytest.mark.parametrize("case", GOLDENS, ids=lambda case: case["id"])
def test_golden(case):
    body = {"local_results": [row(*place) for place in case["places"]]}
    result = agent(body=body).run(request(**case.get("request", {})))
    assert result.status == case["expected"]["status"]
    assert [place.name for place in result.restaurants] == case["expected"]["names"]


def test_single_place_result():
    result = agent(body={"place_results": row("Solo", 4.5, 10)}).run(request())
    assert [place.name for place in result.restaurants] == ["Solo"]


@pytest.mark.parametrize("code,attempts", [(401, 1), (429, 1), (500, 2)])
def test_errors(code, attempts):
    result = agent(code).run(request())
    assert (result.status, result.attempts) == ("error", attempts)
    assert "secret-key" not in result.model_dump_json()


def test_location_required():
    assert agent().run({"query": "pizza"}).status == "error"


def test_partial_coordinates_rejected():
    result = agent().run({"latitude": 18.52, "query": "pizza"})
    assert result.status == "error"


def test_open_now_and_query_are_sent_to_provider():
    seen = {}

    def handler(request):
        seen.update(dict(request.url.params))
        return httpx.Response(200, json={"local_results": []})

    client = httpx.Client(transport=httpx.MockTransport(handler))
    result = FoodAgent(SerpApiFoodProvider("secret-key", client)).run(
        {"query": "pure veg restaurants", "location": "Pune", "open_now": True}
    )
    assert result.status == "no_results"
    assert seen["q"] == "pure veg restaurants in Pune"
    assert seen["open_state"] == "now"
    assert "api_key" in seen
