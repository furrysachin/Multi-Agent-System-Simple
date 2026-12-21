"""Provider-neutral research task definitions for parallel specialist workers."""
from dataclasses import dataclass


@dataclass(frozen=True)
class ResearchTask:
    agent: str
    query_template: str


RESEARCH_TASKS = (
    ResearchTask(
        "accommodation",
        "Find accommodation for exactly {travelers} guest(s) in {destination}. Check-in/check-out dates: {dates}. "
        "Return 2–4 named properties with official property/booking URLs, occupancy, room type, total stay price, currency, "
        "taxes/fees, cancellation terms and retrieval date. Separate per-night from full-stay totals. Do not call a property "
        "a budget fit without matching guest count and total price evidence."
    ),
    ResearchTask(
        "transport",
        "Find outbound AND return transport from {origin} to {destination} for {travelers} traveler(s), dates: {dates}. "
        "Compare flight, train and bus where available; include operator, exact stations/airports, schedules, fare, currency, "
        "official booking URL and retrieval time. For Goa rail destinations, check Madgaon (MAO), Thivim (THVM) and Karmali "
        "(KRMI) where relevant; consider nearby origin stations only when route evidence supports them. Never confuse flight "
        "status with ticket fares or train timetables with seat availability."
    ),
    ResearchTask(
        "food",
        "Find named restaurants, cafes and food streets in {destination}; prioritize official menus, current opening information, "
        "address, price evidence, dietary options and source URLs. Label menu prices and opening status by source and retrieval date."
    ),
    ResearchTask(
        "sightseeing",
        "Find major attractions in {destination} for {dates}; group nearby places by locality and correctly distinguish "
        "North/South/East/West regions. For every attraction, return its exact locality/address, source URL, and coordinates "
        "only when the source supplies them. For every claimed distance or travel time, identify BOTH the exact origin and "
        "destination points, travel mode, route provider, returned distance/duration, and source URL. Prefer routes from the "
        "actual accommodation when known; otherwise state the explicit reference point used (such as the arrival airport), "
        "and never imply it is the accommodation. Do not estimate a route from general knowledge, straight-line distance, "
        "city-centre geocodes, or a different landmark. If exact route evidence is absent, write 'Distance/time not verified' "
        "and omit numeric distance/time. Do not infer opening hours, ticket prices, or booking availability. Avoid duplicate "
        "attractions and do not mix attractions from different Goa regions in one short local cluster."
    ),
)


def build_research_queries(origin: str, destination: str, dates: str, travelers: int) -> dict[str, str]:
    values = {
        "origin": origin or "not supplied",
        "destination": destination,
        "dates": dates or "not supplied",
        "travelers": travelers,
    }
    return {task.agent: task.query_template.format(**values) for task in RESEARCH_TASKS}
