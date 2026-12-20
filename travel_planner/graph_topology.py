"""Declarative LangGraph topology for the travel-planning workflow."""

RESEARCH_AGENTS = (
    "flight_agent",
    "accommodation_agent",
    "transport_agent",
    "food_agent",
    "sightseeing_agent",
    "weather_agent",
    "route_agent",
)


def add_travel_workflow_edges(workflow, end_node) -> None:
    """Fan out single-responsibility specialists, then join before budget/writing."""
    for agent_name in RESEARCH_AGENTS:
        workflow.add_edge("request_analyzer", agent_name)
    workflow.add_edge(list(RESEARCH_AGENTS), "budget_agent")
    workflow.add_edge("budget_agent", "final_agent")
    workflow.add_edge("final_agent", "verification_agent")
    workflow.add_edge("verification_agent", end_node)
