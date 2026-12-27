from __future__ import annotations

from datetime import date, timedelta

from pydantic import BaseModel, ConfigDict, Field, model_validator


class TripRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    origin: str = Field(min_length=2, max_length=100)
    destination: str = Field(min_length=2, max_length=100)
    departure_date: date
    days: int = Field(default=3, ge=1, le=14)
    travelers: int = Field(default=1, ge=1, le=6, strict=True)
    rooms: int = Field(default=1, ge=1, le=4, strict=True)
    travel_class: str = Field(default="3A", min_length=2, max_length=3)
    food_budget_per_person_per_day: int = Field(default=900, ge=100, le=10000)
    currency: str = Field(default="INR", pattern=r"^[A-Z]{3}$")
    result_limit: int = Field(default=5, ge=1, le=10)

    @model_validator(mode="after")
    def validate_trip(self):
        if self.origin.casefold() == self.destination.casefold():
            raise ValueError("Origin and destination must be different")
        if self.departure_date < date.today():
            raise ValueError("departure_date cannot be in the past")
        self.travel_class = self.travel_class.strip().upper()
        if self.travel_class not in {"1A", "2A", "3A", "3E", "CC", "EC", "SL", "2S"}:
            raise ValueError("Unsupported train class")
        return self

    @property
    def nights(self) -> int:
        return max(self.days - 1, 0)

    @property
    def checkout_date(self) -> date:
        return self.departure_date + timedelta(days=self.nights)


class TripChatRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    message: str = Field(min_length=8, max_length=1200)
    departure_date: date | None = None
    travelers: int = Field(default=1, ge=1, le=6, strict=True)
    rooms: int = Field(default=1, ge=1, le=4, strict=True)
    food_budget_per_person_per_day: int = Field(default=900, ge=100, le=10000)
