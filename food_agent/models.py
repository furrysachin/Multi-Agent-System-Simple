from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


class FoodRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    query: str = Field(default="restaurants", min_length=2, max_length=100)
    location: str | None = Field(default=None, min_length=2, max_length=100)
    latitude: float | None = Field(default=None, ge=-90, le=90)
    longitude: float | None = Field(default=None, ge=-180, le=180)
    min_rating: float | None = Field(default=None, ge=0, le=5)
    max_distance_km: float | None = Field(default=None, gt=0)
    open_now: bool = False
    limit: int = Field(default=5, ge=1, le=20)

    @model_validator(mode="after")
    def place_is_valid(self):
        if (self.latitude is None) != (self.longitude is None):
            raise ValueError("give latitude and longitude together")
        if self.latitude is None and not self.location:
            raise ValueError("give location or latitude/longitude")
        if self.max_distance_km is not None and self.latitude is None:
            raise ValueError("max_distance_km needs latitude/longitude")
        return self


class Restaurant(BaseModel):
    name: str
    rating: float | None = None
    reviews: int = 0
    price: str | None = None
    type: str | None = None
    address: str | None = None
    open_state: str | None = None
    phone: str | None = None
    website: str | None = None
    distance_km: float | None = None
    maps_url: str | None = None
    image_url: str | None = None
    description: str | None = None


class FoodSearchResponse(BaseModel):
    status: Literal["success", "no_results", "error"]
    restaurants: list[Restaurant] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    attempts: int = Field(default=0, ge=0, le=2)
