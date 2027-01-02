from __future__ import annotations

import os
from datetime import date

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

from food_agent import FoodAgent

from .intent import extract_trip_intent
from .models import TripChatRequest, TripRequest
from .workflow import parse_chat_message, plan_trip

load_dotenv()


class FoodFollowupRequest(BaseModel):
    destination: str = Field(min_length=2, max_length=100)
    preference: str = Field(min_length=2, max_length=120)


app = FastAPI(
    title="AI Travel Planner API",
    version="1.0.0",
    description="Parallel flight, train and hotel research with opt-in food search and transparent budgeting. Search only; no booking or payment.",
)
origins = [
    item.strip()
    for item in os.getenv(
        "TRAVEL_PLANNER_CORS_ORIGINS",
        "http://localhost:5173,http://127.0.0.1:5173",
    ).split(",")
    if item.strip()
]
app.add_middleware(
    CORSMiddleware,
    allow_origins=origins,
    allow_credentials=False,
    allow_methods=["GET", "POST"],
    allow_headers=["Content-Type"],
)


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok", "service": "travel-planner"}


@app.post("/api/trips/chat")
def chat(request: TripChatRequest) -> dict:
    parsed = extract_trip_intent(request.message) or parse_chat_message(request.message)
    if parsed.get("status") == "needs_details":
        return parsed

    # A journey date is required for meaningful transport and hotel searches.
    # Ask for it before optional group details so the clarification order is
    # predictable and the user is not asked for details prematurely.
    try:
        departure = (
            date.fromisoformat(parsed["departure_date"])
            if parsed.get("departure_date")
            else request.departure_date
        )
        if departure is None:
            return {
                "status": "needs_details",
                "message": "What date should the trip start? Tell me the departure date so I can check flight, train and hotel availability.",
            }

        if not parsed.get("travelers_explicit"):
            return {
                "status": "needs_details",
                "message": "How many people are travelling? Tell me the number of travellers.",
            }

        # The chat flow defaults to one room; users needing multiple rooms
        # can set rooms through the structured planning endpoint.
        trip = TripRequest(
            origin=parsed["origin"],
            destination=parsed["destination"],
            departure_date=departure,
            days=parsed.get("days") or 3,
            travelers=parsed["travelers"] if parsed.get("travelers_explicit") else request.travelers,
            rooms=parsed["rooms"] if parsed.get("rooms_explicit") else request.rooms,
            food_budget_per_person_per_day=request.food_budget_per_person_per_day,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail="Invalid trip details: " + str(exc)) from None
    return plan_trip(trip)


@app.post("/api/trips/plan")
def plan(request: TripRequest) -> dict:
    return plan_trip(request)


@app.post("/api/trips/food")
def food_followup(request: FoodFollowupRequest) -> dict:
    """Run a preference-specific restaurant search requested in the chat."""
    preference = request.preference.strip()
    if preference.casefold() in {"no", "no thanks", "nah", "not now", "nahi", "नहीं"}:
        return {"status": "no_results", "restaurants": [], "warnings": ["Food recommendations skipped at the user's request."]}
    response = FoodAgent().run({
        "query": f"{preference} restaurants and local dishes",
        "location": request.destination,
        "limit": 5,
    })
    return response.model_dump(mode="json")
