"""Typed domain contracts shared by planner agents and API layers."""
from typing import Literal
from pydantic import BaseModel, Field

class TripRequest(BaseModel):
    origin: str | None = None
    destination: str
    days: int = Field(ge=1, le=60)
    travelers: int = Field(default=1, ge=1, le=20)
    total_budget: float | None = Field(default=None, gt=0)
    budget_currency: str = "INR"
    departure_date: str | None = None
    return_date: str | None = None
    accommodation: Literal["private", "hostel", "capsule", "any"] = "any"
    transport_preference: Literal["any", "flight", "train", "bus", "car"] = "any"

class ResearchSource(BaseModel):
    title: str
    url: str | None = None
    snippet: str = ""
    provider: str
    retrieved_at: str | None = None
    evidence_type: Literal["live_offer", "schedule", "web_research", "official_info", "unknown"] = "unknown"

class CostLine(BaseModel):
    category: str
    description: str
    amount: float | None = None
    currency: str = "INR"
    scope: Literal["group", "per_person", "unknown"] = "unknown"
    evidence: Literal["provider_quote", "user_input", "estimate", "unknown"] = "unknown"
    source_url: str | None = None

class BudgetSummary(BaseModel):
    currency: str
    group_total: float | None
    per_person: float | None
    remaining: float | None
    complete: bool
    missing_categories: list[str] = []
    items: list[CostLine] = []

class AgentStatus(BaseModel):
    agent: str
    status: Literal["completed", "partial", "unavailable", "failed"]
    duration_ms: int | None = None
    sources_count: int = 0
    message: str = ""


class ResearchEvidenceItem(BaseModel):
    """Structured, source-attributed web evidence passed to the grounding gate."""
    name: str
    source_url: str
    source_domain: str
    fetched_at: str
    evidence_snippet: str
    page_text: str = ""
    price_amounts: list[str] = Field(default_factory=list)
    images: list[dict] = Field(default_factory=list)
    provider: str | None = None


class GroundedEntity(BaseModel):
    """One structured travel fact tied to a specific fetched source page."""
    name: str
    area: str | None = None
    price_amount: float | None = None
    currency: str = "INR"
    scope: Literal["per_person", "group", "per_night", "total", "unknown"] = "unknown"
    price_text: str | None = None
    price_evidence: list[str] = Field(default_factory=list)
    source_url: str
    evidence_quote: str
    retrieved_at: str
    image_url: str | None = None
    image_credit: str | None = None


class TransportOption(GroundedEntity):
    mode: Literal["bus", "train", "flight", "taxi", "other"] = "other"
    direction: Literal["outbound", "return", "unknown"] = "unknown"
    operator: str | None = None
    train_number: str | None = None
    departure_time: str | None = None
    arrival_time: str | None = None
    duration: str | None = None
    departure_station: str | None = None
    arrival_station: str | None = None


class StayOption(GroundedEntity):
    """Accommodation option; every source-stated field is independently grounded."""
    property_type: Literal["hotel", "guesthouse", "hostel", "resort", "homestay", "other"] | None = None
    area: str | None = None
    address: str | None = None
    price_per_night: float | None = None
    total_price: float | None = None
    total_price_text: str | None = None
    nights: int | None = Field(default=None, ge=1, le=60)
    occupancy: str | None = None
    price_basis: Literal["per_room", "per_bed", "per_night", "unknown"] = "unknown"
    guests: int | None = Field(default=None, ge=1, le=20)
    taxes_note: str | None = None
    rating: float | None = Field(default=None, ge=0, le=10)
    review_count: int | None = Field(default=None, ge=0)
    cancellation: str | None = None
    amenities: list[str] = Field(default_factory=list)
    images: list[dict] = Field(default_factory=list)
    map_link: str | None = None
    total_price_basis: Literal["source_listed", "calculated", "unknown"] = "unknown"
    budget_share_percent: float | None = None
    budget_fit: Literal["budget", "mid-range", "comfort", "not_assessed"] = "not_assessed"


class Restaurant(GroundedEntity):
    cuisine: str | None = None
    veg_tag: Literal["veg", "non-veg", "mixed", "not stated"] = "not stated"
    price_per_person: float | None = None


class Attraction(GroundedEntity):
    opening_hours: str | None = None
    entry_price: float | None = None
    region: str | None = None


class DayPlan(GroundedEntity):
    day_number: int = Field(ge=1, le=60)
    date: str | None = None
    morning: list[str] = Field(default_factory=list)
    afternoon: list[str] = Field(default_factory=list)
    evening: list[str] = Field(default_factory=list)
    estimated_spend: float | None = None
