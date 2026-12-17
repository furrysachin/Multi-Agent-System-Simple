"""Provider-neutral research task definitions for parallel specialist workers."""
from dataclasses import dataclass

@dataclass(frozen=True)
class ResearchTask:
    agent: str
    query_template: str

RESEARCH_TASKS = (
    ResearchTask("accommodation", "Find current accommodation options, official property pages, cancellation terms and indicative rates for {destination}. Dates: {dates}. Guests: {travelers}. Clearly distinguish web snippets from live availability."),
    ResearchTask("transport", "Find outbound and return transport options from {origin} to {destination}, including official flight/train/bus providers, schedules and fare sources for {dates}. Never confuse flight status with ticket prices."),
    ResearchTask("food", "Find well-reviewed local food streets, cafes and restaurants in {destination}; prioritize official menus, current opening information and price evidence."),
    ResearchTask("sightseeing", "Find major attractions in {destination}, group nearby places by area, and retrieve official opening days, ticket prices and booking pages for {dates}."),
)

def build_research_queries(origin: str, destination: str, dates: str, travelers: int) -> dict[str, str]:
    values = {"origin": origin or "not supplied", "destination": destination, "dates": dates or "not supplied", "travelers": travelers}
    return {task.agent: task.query_template.format(**values) for task in RESEARCH_TASKS}
