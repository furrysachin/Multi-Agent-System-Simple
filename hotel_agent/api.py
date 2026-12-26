from __future__ import annotations

import os

from dotenv import load_dotenv
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from .agent import HotelAgent
from .models import HotelRequest, HotelSearchResponse

load_dotenv()

app = FastAPI(
    title="SerpApi Hotel Agent API",
    description="Research hotel options with Google Hotels via SerpApi. No booking or payment.",
    version="1.0.0",
)

allowed_origins = [
    origin.strip()
    for origin in os.getenv(
        "HOTEL_AGENT_CORS_ORIGINS",
        "http://localhost:5173,http://127.0.0.1:5173",
    ).split(",")
    if origin.strip()
]
app.add_middleware(
    CORSMiddleware,
    allow_origins=allowed_origins,
    allow_credentials=False,
    allow_methods=["GET", "POST"],
    allow_headers=["Content-Type"],
)

agent = HotelAgent()


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok", "service": "hotel-agent"}


@app.post("/api/hotels/search", response_model=HotelSearchResponse)
def search_hotels(request: HotelRequest) -> HotelSearchResponse:
    return agent.run(request)
