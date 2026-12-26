from __future__ import annotations
from datetime import date
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field, model_validator

class HotelRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    origin: str = Field(min_length=2, max_length=100)
    destination: str = Field(min_length=2, max_length=100)
    country: str = Field(min_length=2, max_length=80)
    start_date: date
    end_date: date
    travelers: int = Field(ge=1, le=20)

    @model_validator(mode="after")
    def dates_are_valid(self):
        if self.end_date <= self.start_date:
            raise ValueError("end_date must be after start_date")
        return self

class EvidenceQuote(BaseModel):
    text: str
    source_url: str

class Hotel(BaseModel):
    name: str
    area: str | None = None
    nightly_price: float | None = None
    currency: str | None = None
    starting_price: float | None = None
    starting_price_currency: str | None = None
    estimated_stay_total: float | None = None
    rating: float | None = None
    rating_scale: str | None = None
    image_url: str | None = None
    source_url: str
    evidence_quotes: list[EvidenceQuote] = Field(default_factory=list)
    verification: Literal["verified", "partial", "rejected"]
    missing_fields: list[str] = Field(default_factory=list)

class HotelSearchResponse(BaseModel):
    status: Literal["success", "partial", "no_evidence", "error"]
    hotels: list[Hotel] = Field(default_factory=list, max_length=3)
    warnings: list[str] = Field(default_factory=list)
    attempts: int = Field(ge=0, le=2)
