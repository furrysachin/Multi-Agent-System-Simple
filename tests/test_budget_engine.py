from travel_planner.grounding import validate_research_item
from travel_planner.budget_engine import calculate_budget

def test_price_requires_literal_evidence():
    row = {"name":"Night Express","price_amount":"799","source_url":"https://x.test","evidence_snippet":"Night Express fare ₹799"}
    assert validate_research_item(row)[0]
    row["evidence_snippet"] = "Night Express bus service"
    assert "price_not_in_evidence" in validate_research_item(row)[1]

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
