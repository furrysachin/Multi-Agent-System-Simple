import json
import re
from datetime import date
from pathlib import Path

from tools.flight_tool import parse_route
from travel_planner.date_parser import (
    extract_city_route,
    extract_trip_dates,
    extract_trip_days,
    extract_traveler_count,
    is_one_way_request,
)


GOLDEN_CASES = json.loads(Path(__file__).with_name("golden_travel_requests.json").read_text(encoding="utf-8"))


def test_golden_trip_request_parsing_cases():
    for case in GOLDEN_CASES:
        query = case["query"]
        assert extract_city_route(query) == (case["origin"], case["destination"]), case["name"]
        assert parse_route(query) == (case["origin_iata"], case["destination_iata"]), case["name"]
        dates = extract_trip_dates(query)
        assert (dates[0] if dates else None) == case["departure_date"], case["name"]
        assert (dates[1] if len(dates) > 1 else None) == case["return_date"], case["name"]
        assert extract_trip_days(query) == case["declared_days"], case["name"]
        assert extract_traveler_count(query) == case["travelers"], case["name"]
        assert is_one_way_request(query) is case["one_way"], case["name"]

        budget = re.search(r"(₹|INR|USD|\$|EUR|€|¥)\s?([\d,]+)", query, re.I)
        parsed_budget = int(budget.group(2).replace(",", "")) if budget else None
        assert parsed_budget == case["budget"], case["name"]

        if case["departure_date"] and case["return_date"]:
            nights = (date.fromisoformat(case["return_date"]) - date.fromisoformat(case["departure_date"])).days
            assert nights == case["nights"], case["name"]
            assert nights + 1 == case["inclusive_days"], case["name"]
