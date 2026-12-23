from travel_planner.grounding import validate_research_item
from travel_planner.budget_engine import calculate_budget

def test_price_requires_literal_fetched_page_evidence():
    row = {
        "name": "Night Express",
        "price_amount": "799",
        "source_url": "https://x.test",
        "evidence_snippet": "Night Express fare ₹799",
        "page_text": "Night Express fare ₹799 per person",
    }
    assert validate_research_item(row)[0]

    # A search snippet cannot override the contents of the fetched source page.
    row["page_text"] = "Night Express bus service. Fare details are unavailable."
    valid, errors = validate_research_item(row)
    assert not valid
    assert "price_not_in_evidence" in errors

def test_budget_withholds_remaining_when_category_missing():
    row = {"category":"outbound_transport","amount":500,"scope":"group","source_url":"https://x.test","evidence_snippet":"₹500"}
    result = calculate_budget([row], 2, 10000)
    assert result["remaining_buffer"] is None
    assert "stay" in result["missing_categories"]



def test_extract_sourced_cost_items_only_keeps_explicit_attributed_rows():
    from travel_planner.budget_engine import extract_sourced_cost_items
    payload = {
        "offers": [
            {"category": "outbound_transport", "amount": 1200, "scope": "per_person",
             "currency": "INR", "source_url": "https://provider.test/fare",
             "evidence_snippet": "Fare INR 1200 per person"},
            {"category": "stay", "amount": 5000, "scope": "group",
             "source_url": "https://provider.test/hotel", "evidence_snippet": "Stay INR 5000"},
            {"category": "stay", "amount": 5000, "scope": "group",
             "currency": "INR", "source_url": "https://provider.test/hotel",
             "evidence_snippet": "Stay INR 5000"},
            {"category": "unknown", "amount": 999, "scope": "group",
             "currency": "INR", "source_url": "https://provider.test/unknown",
             "evidence_snippet": "Not a supported budget category"},
        ]
    }
    result = extract_sourced_cost_items(payload)
    assert len(result) == 2
    assert {item["category"] for item in result} == {"outbound_transport", "stay"}



def test_budget_uses_cheapest_grounded_option_per_category():
    required = [
        ("outbound_transport", 1000),
        ("return_transport", 1000),
        ("stay", 7000),
        ("stay", 5000),
        ("food", 3000),
        ("local_transport", 1000),
        ("sightseeing", 500),
    ]
    rows = [
        {"category": category, "amount": amount, "scope": "group",
         "source_url": f"https://prices.example/{category}/{index}",
         "evidence_snippet": f"Listed group amount INR {amount}", "currency": "INR"}
        for index, (category, amount) in enumerate(required)
    ]
    result = calculate_budget(rows, travelers=2, budget=25000)
    assert result["categories"]["stay"] == 5000
    assert result["estimated_total"] == 11500


def test_budget_multiplies_per_night_cost_by_inclusive_night_count():
    row = {"category": "stay", "amount": 1500, "scope": "per_night",
           "source_url": "https://stay.example/rate",
           "evidence_snippet": "Room rate INR 1500 per night", "currency": "INR"}
    result = calculate_budget([row], travelers=2, budget=10000, nights=4)
    assert result["categories"]["stay"] == 6000
    assert result["remaining_buffer"] is None


def test_budget_extraction_ignores_rejected_research_items():
    from travel_planner.budget_engine import extract_sourced_cost_items
    accepted = {"category": "stay", "amount": 5000, "scope": "group",
                "source_url": "https://source.example/stay",
                "evidence_snippet": "INR 5000 group total", "currency": "INR"}
    rejected = {"category": "stay", "amount": 1, "scope": "group",
                "source_url": "https://rejected.example/stay",
                "evidence_snippet": "INR 1 group total", "currency": "INR"}
    result = extract_sourced_cost_items({
        "stay_results": {"items": [accepted], "rejected_items": [rejected]},
    })
    assert result == [{
        "category": "stay", "amount": 5000, "scope": "group",
        "currency": "INR", "source_url": "https://source.example/stay",
        "evidence_snippet": "INR 5000 group total",
    }]
