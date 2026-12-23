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
