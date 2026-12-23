"""Provider-neutral research task definitions for parallel specialist workers."""
from dataclasses import dataclass

@dataclass(frozen=True)
class ResearchTask:
    agent: str
    query_template: str

RESEARCH_TASKS = (
    ResearchTask("accommodation", "HOTEL-ONLY WEB SEARCH. For {destination}, find hotel properties and report ONLY these fields: (1) hotel/property name, (2) exact area/address/location, (3) displayed room price and currency for dates {dates} and {travelers} guests, or clearly say price not found, and (4) a direct hotel/photo image URL if the source provides one. Return source page URL for every result. Prefer official hotel pages and reputable booking/listing pages. Do not spend tokens on amenities, reviews, cancellation policy, restaurants, attractions, transport, or general destination advice. Never invent prices, image URLs, addresses, or availability. Mark search snippets/old prices as web-research evidence, not live/confirmed availability; if dates are not provided, state that date-specific pricing cannot be verified."),
    ResearchTask("transport", "Find outbound and return transport options from {origin} to {destination}, including official flight/train/bus providers, schedules and fare sources for {dates}. Never confuse flight status with ticket prices."),
    ResearchTask("food", "Find well-reviewed local food streets, cafes and restaurants in {destination}; prioritize official menus, current opening information and price evidence."),
    ResearchTask("sightseeing", "Find major attractions in {destination}, group nearby places by area, and retrieve official opening days, ticket prices and booking pages for {dates}."),
)

def build_research_queries(origin: str, destination: str, dates: str, travelers: int) -> dict[str, str]:
    values = {"origin": origin or "not supplied", "destination": destination, "dates": dates or "not supplied", "travelers": travelers}
    return {task.agent: task.query_template.format(**values) for task in RESEARCH_TASKS}
