from evals.run_hotel_eval import load_cases
from travel_planner.stay_research import stay_nights


def test_hotel_golden_set_has_at_least_25_cases_and_unique_ids():
    cases = load_cases()
    assert len(cases) >= 25
    ids = [case["case_id"] for case in cases]
    assert len(ids) == len(set(ids))


def test_hotel_golden_cases_have_deterministic_night_expectations():
    for case in load_cases():
        expected = case["expected"]["night_count"]
        if case.get("checkin") and case.get("checkout"):
            actual = stay_nights({
                "departure_date": case["checkin"],
                "checkout_date": case["checkout"],
            })
        else:
            actual = stay_nights({"nights": case.get("nights")})
        assert actual == expected, case["case_id"]


def test_hotel_golden_set_covers_required_destinations_and_edge_cases():
    cases = load_cases()
    destinations = {case["destination"] for case in cases}
    assert {"Goa", "Jaipur", "Manali", "Coorg", "Pondicherry",
            "Darjeeling", "Rishikesh", "Udaipur", "Alleppey"} <= destinations
    tags = {tag for case in cases for tag in case.get("tags", [])}
    assert {"prompt_injection", "no_dates", "hinglish", "peak_season"} <= tags
