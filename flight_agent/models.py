from __future__ import annotations

from datetime import date
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


class FlightRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    departure_id: str = Field(pattern=r"^[A-Z]{3}$")
    arrival_id: str = Field(pattern=r"^[A-Z]{3}$")
    outbound_date: date
    return_date: date | None = None
    adults: int = Field(default=1, ge=1, le=9)
    currency: str = Field(default="INR", pattern=r"^[A-Z]{3}$")
    max_price: int | None = Field(default=None, gt=0)
    max_stops: int | None = Field(default=None, ge=0, le=2)
    limit: int = Field(default=5, ge=1, le=10)

    @model_validator(mode="after")
    def route_and_dates_are_valid(self):
        if self.departure_id == self.arrival_id:
            raise ValueError("departure and arrival must differ")
        if self.return_date and self.return_date < self.outbound_date:
            raise ValueError("return_date is before outbound_date")
        return self


class Segment(BaseModel):
    airline: str
    flight_number: str
    departure_airport: str
    departure_time: str
    arrival_airport: str
    arrival_time: str


class Flight(BaseModel):
    price: float
    currency: str
    total_duration_minutes: int
    stops: int
    segments: list[Segment]
    layovers: list[str] = Field(default_factory=list)
    often_delayed: bool = False
    booking_token: str | None = None
    departure_token: str | None = None


class FlightSearchResponse(BaseModel):
    status: Literal["success", "no_results", "error"]
    flights: list[Flight] = Field(default_factory=list)
    price_level: str | None = None
    warnings: list[str] = Field(default_factory=list)
    attempts: int = Field(default=0, ge=0, le=2)
