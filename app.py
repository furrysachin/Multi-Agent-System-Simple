from pathlib import Path
from contextlib import asynccontextmanager
import logging
import json

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from starlette.concurrency import run_in_threadpool

BASE_DIR = Path(__file__).resolve().parent

@asynccontextmanager
async def lifespan(_app):
    # Configuration-only diagnostics; never prints secrets or contacts paid APIs.
    from backend import log_provider_configuration
    log_provider_configuration()
    yield


app = FastAPI(
    title="Travel AI Assistant",
    description="Research and itinerary planning assistant. It does not book travel.",
    version="1.2.0",
    lifespan=lifespan,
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
    # Backend import is safe; graph/checkpointer initialization happens on first chat.
    try:
        from backend import database_health
        database = await run_in_threadpool(database_health)
    except Exception as exc:
        database = {"status": "down", "error": type(exc).__name__}
    healthy = database.get("status") == "ok"
    payload = {"status": "ok" if healthy else "degraded",
               "service": "travel-assistant", "database": database}
    if not healthy:
        from fastapi.responses import JSONResponse
        return JSONResponse(status_code=503, content=payload)
    return payload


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
        except Exception as exc:
            logging.exception("Streaming travel assistant request failed")
            error_message = "The travel assistant could not complete this request. Check server logs and provider configuration."
            if "PostgreSQL unreachable" in str(exc) or "DATABASE_URL is not configured" in str(exc):
                error_message = str(exc)
            error = {"type": "error", "content": error_message, "error_class": type(exc).__name__}
            yield f"data: {json.dumps(error, ensure_ascii=False)}\n\n"

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
