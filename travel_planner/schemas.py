"""Typed domain contracts shared by planner agents and API layers."""
from typing import Literal
from pydantic import BaseModel, Field, HttpUrl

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
