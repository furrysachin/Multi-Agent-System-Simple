from pathlib import Path
import logging
import json

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from starlette.concurrency import run_in_threadpool

BASE_DIR = Path(__file__).resolve().parent

app = FastAPI(
    title="Travel AI Assistant",
    description="Research and itinerary planning assistant. It does not book travel.",
    version="1.2.0",
)
app.mount("/static", StaticFiles(directory=BASE_DIR / "static"), name="static")


class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=4000)
    thread_id: str | None = Field(default=None, max_length=128)


class BusSearchRequest(BaseModel):
    source_city: str = Field(min_length=1, max_length=100)
    destination_city: str = Field(min_length=1, max_length=100)
    journey_date: str = Field(min_length=10, max_length=10)


@app.get("/", include_in_schema=False)
async def home():
    return FileResponse(BASE_DIR / "templates" / "index.html")


@app.get("/health")
async def health():
    # Backward-compatible liveness endpoint.
    return {"status": "ok", "service": "travel-assistant"}


@app.get("/health/live")
async def health_live():
    """Liveness: confirms only that the API process can respond."""
    return {"status": "ok", "service": "travel-assistant", "check": "live"}


@app.get("/health/ready")
async def health_ready():
    """Readiness: checks that the configured LangGraph PostgreSQL connection responds."""
    try:
        from backend import _conn
        cursor = _conn.execute("SELECT 1")
        cursor.fetchone()
    except Exception as exc:
        logging.warning("Travel assistant readiness check failed: %s", type(exc).__name__)
        raise HTTPException(
            status_code=503,
            detail="Travel assistant is not ready. Check server configuration and database connectivity.",
        ) from exc
    return {"status": "ok", "service": "travel-assistant", "check": "ready", "database": "reachable"}


@app.post("/api/bus/search")
async def bus_search(request: BusSearchRequest):
    """Search live BusPlease buses, fares and seats-left counts; never books."""
    from travel_planner.busplease import search_buses
    result = await run_in_threadpool(
        search_buses,
        request.source_city.strip(),
        request.destination_city.strip(),
        request.journey_date,
    )
    if result.get("status") in {"invalid_route", "invalid_date"}:
        raise HTTPException(status_code=422, detail=result["reason"])
    result.setdefault("provider", "BusPlease")
    return result


@app.post("/chat")
async def chat(request: ChatRequest):
    message = request.message.strip()
    if not message:
        raise HTTPException(status_code=422, detail="Message cannot be empty.")

    try:
        from backend import run_travel_agent
        return await run_in_threadpool(run_travel_agent, message, request.thread_id)
    except Exception as exc:
        # Keep provider credentials and internal exception details out of API responses.
        logging.exception("Travel assistant request failed")
        raise HTTPException(
            status_code=502,
            detail="The travel assistant could not complete this request. Check server logs and provider configuration.",
        ) from exc


@app.post("/chat/stream")
async def chat_stream(request: ChatRequest):
    message = request.message.strip()
    if not message:
        raise HTTPException(status_code=422, detail="Message cannot be empty.")

    def event_stream():
        try:
            from backend import stream_travel_agent
            for event in stream_travel_agent(message, request.thread_id):
                yield f"data: {json.dumps(event, ensure_ascii=False)}\n\n"
        except Exception:
            logging.exception("Streaming travel assistant request failed")
            error = {"type": "error", "content": "The travel assistant could not complete this request. Check server logs and provider configuration."}
            yield f"data: {json.dumps(error, ensure_ascii=False)}\n\n"

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
