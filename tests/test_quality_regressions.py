from travel_planner.quality import find_unsupported_prices, missing_itinerary_days


def test_user_budget_and_proposed_caps_are_not_provider_price_warnings():
    answer = """
    User-stated group budget cap: ₹25,000.
    Proposed spending cap: ₹5,000 for stay.
    Per-person budget: ₹12,500.
    """
    assert find_unsupported_prices(answer, "No provider quotes retrieved.") == []


def test_real_unsupported_hotel_rate_is_flagged():
    answer = "Hotel nightly rate: ₹4,500 per night."
    assert find_unsupported_prices(answer, "No hotel price in provider evidence.") == ["₹4,500"]


def test_supported_provider_rate_is_not_flagged():
    answer = "Hotel nightly rate: INR 4,500 per night."
    assert find_unsupported_prices(answer, '{"nightly_price": "INR 4,500"}') == []


def test_incomplete_itinerary_reports_missing_days():
    answer = "### Day 1 — 5 Jan\n### Day 2 — 6 Jan\n"
    assert missing_itinerary_days(answer, 6) == [3, 4, 5, 6]


def test_complete_six_day_itinerary_passes_completeness_check():
    answer = "\n".join(f"### Day {day} — date" for day in range(1, 7))
    assert missing_itinerary_days(answer, 6) == []



def test_plain_budget_line_and_excluded_foreign_quote_are_not_price_warnings():
    answer = "Budget: ₹25,000\nExcluded Genoa quote: ₹8,000\nHotel nightly price: ₹4,500"
    assert find_unsupported_prices(answer, "No matching provider prices.") == ["₹4,500"]
