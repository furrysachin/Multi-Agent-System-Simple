from __future__ import annotations

from datetime import date
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


class HotelRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    origin: str = Field(min_length=2, max_length=100)
    destination: str = Field(min_length=2, max_length=100)
    country: str = Field(min_length=2, max_length=80)
    start_date: date
    end_date: date
    travelers: int = Field(ge=1, le=20)
    currency: str = Field(default="INR", pattern=r"^[A-Z]{3}$")
    max_nightly_price: int | None = Field(default=None, gt=0)
    limit: int = Field(default=5, ge=1, le=10)

    @model_validator(mode="after")
    def dates_are_valid(self):
        if self.end_date <= self.start_date:
            raise ValueError("end_date must be after start_date")
        return self


class Hotel(BaseModel):
    name: str
    nightly_price: float | None = None
    stay_total: float | None = None
    currency: str | None = None
    rating: float | None = None
    reviews: int | None = None
    hotel_class: int | None = None
    amenities: list[str] = Field(default_factory=list)
    image_url: str | None = None
    source_url: str | None = None
    latitude: float | None = None
    longitude: float | None = None
    missing_fields: list[str] = Field(default_factory=list)


class HotelSearchResponse(BaseModel):
    status: Literal["success", "partial", "no_results", "error"]
    hotels: list[Hotel] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    attempts: int = Field(default=0, ge=0, le=2)
