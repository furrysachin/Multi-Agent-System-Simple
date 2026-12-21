from travel_planner.budget import planning_envelopes, summarize_budget
from travel_planner.schemas import CostLine


def test_planning_envelopes_are_targets_not_observed_costs():
    result = planning_envelopes(25000, "INR")
    assert round(sum(result.values()), 2) == 25000
    assert result["Accommodation"] > 0
    assert result["Transport (round trip)"] > 0


def test_incomplete_budget_never_invents_remaining_balance():
    result = summarize_budget(
        [CostLine(
            category="stay",
            description="Historical dataset hotel price",
            amount=5000,
            currency="INR",
            scope="group",
            evidence="historical_dataset",
        )],
        travelers=2,
        currency="INR",
        total_budget=25000,
    )
    assert result.group_total == 5000
    assert result.complete is False
    assert result.remaining is None
    assert {"outbound_transport", "return_transport", "food", "local_transport", "activities"}.issubset(
        set(result.missing_categories)
    )
