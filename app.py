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
    description="Offline dataset-based travel planner with FreeModel reasoning. It does not book travel.",
    version="1.2.0",
)
app.mount("/static", StaticFiles(directory=BASE_DIR / "static"), name="static")


class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=4000)
    thread_id: str | None = Field(default=None, max_length=128)


@app.get("/", include_in_schema=False)
async def home():
    return FileResponse(BASE_DIR / "templates" / "index.html")


@app.get("/health")
async def health():
    # Liveness only: this does not assert that PostgreSQL or FreeModel are reachable.
    return {"status": "ok", "service": "travel-assistant"}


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
            detail="The travel assistant could not complete this request. Check server logs and FreeModel/PostgreSQL configuration.",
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
