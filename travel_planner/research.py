"""Role-specific, India-market research task definitions for specialist agents."""
from dataclasses import dataclass


@dataclass(frozen=True)
class ResearchTask:
    agent: str
    query_template: str


RESEARCH_TASKS = (
    ResearchTask(
        "accommodation",
        "Search hotels, hostels and resorts in {destination}, India only. "
        "Dates: {dates}; guests: {travelers}. Prioritize official property pages and reputable booking listings. "
        "Find exact INR prices only when the page states currency, date/occupancy basis and taxes; include property area, "
        "amenities, cancellation terms and direct source URLs when available. Never claim room availability from a snippet."
    ),
    ResearchTask(
        "transport",
        "Search India-market outbound and return flights, Indian Railways trains and intercity buses from {origin} "
        "to {destination}, India. Dates: {dates}; travelers: {travelers}. Prioritize airline/operator/IRCTC or official "
        "provider pages. Separate flight status from airfare, listed fare from confirmed fare, and timetable from seat "
        "availability. Return exact schedule/fare evidence and source URLs; never invent flight/train numbers."
    ),
    ResearchTask(
        "food",
        "Find restaurants, cafes and local food in {destination}, India only. Prioritize named venues, exact address/area, "
        "official menu links, INR menu prices, opening hours and reputable rating evidence. Do not infer a menu price "
        "from a price-level icon or claim a venue is open unless a source says so."
    ),
    ResearchTask(
        "sightseeing",
        "Find attractions and experiences in {destination}, India only, for {dates}. Group nearby places by area. "
        "Prioritize official tourism/venue pages for opening days, entry fees in INR, booking links and coordinates. "
        "Do not invent hours, ticket prices, coordinates or current operating status."
    ),
)


def build_research_queries(origin: str, destination: str, dates: str, travelers: int) -> dict[str, str]:
    values = {
        "origin": origin or "not supplied",
        "destination": destination,
        "dates": dates or "not supplied",
        "travelers": travelers,
    }
    return {
        task.agent: task.query_template.format(**values)
        for task in RESEARCH_TASKS
    }
