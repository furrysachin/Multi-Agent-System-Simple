from pathlib import Path
import logging
import json

from fastapi import FastAPI, HTTPException, Header, Depends
from fastapi.responses import FileResponse, StreamingResponse, Response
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

@app.middleware('http')
async def security_headers(request, call_next):
    response = await call_next(request)
    response.headers['X-Content-Type-Options'] = 'nosniff'
    response.headers['X-Frame-Options'] = 'DENY'
    response.headers['Referrer-Policy'] = 'strict-origin-when-cross-origin'
    response.headers['Permissions-Policy'] = 'camera=(), microphone=(), geolocation=()'
    response.headers['Content-Security-Policy'] = (
        "default-src 'self'; script-src 'self' https://unpkg.com https://cdn.jsdelivr.net; "
        "style-src 'self' https://unpkg.com 'unsafe-inline'; img-src 'self' data: https:; "
        "font-src 'self' data: https:; connect-src 'self' https:; "
        "base-uri 'self'; form-action 'self'; frame-ancestors 'none'"
    )
    if request.url.scheme == 'https':
        response.headers['Strict-Transport-Security'] = 'max-age=31536000; includeSubDomains'
    return response



class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=4000)
    thread_id: str | None = Field(default=None, max_length=128)


class BusSearchRequest(BaseModel):
    source_city: str = Field(min_length=1, max_length=100)
    destination_city: str = Field(min_length=1, max_length=100)
    journey_date: str = Field(min_length=10, max_length=10)

class AuthRequest(BaseModel):
    email: str = Field(min_length=3, max_length=254)
    password: str = Field(min_length=12, max_length=128)

class SaveTripRequest(BaseModel):
    request_text: str = Field(min_length=1, max_length=4000)
    answer: str = Field(min_length=1, max_length=100000)
    title: str | None = Field(default=None, max_length=120)
    dashboard: dict = Field(default_factory=dict)

def _authenticated_user(authorization: str | None = Header(default=None)):
    from travel_planner import accounts
    if not authorization or not authorization.startswith('Bearer '):
        raise HTTPException(status_code=401, detail='Sign in to access this resource.')
    try:
        user_id = accounts.verify_access_token(authorization[7:].strip())
        user = accounts.get_user(user_id)
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail='Account authentication is not configured.') from exc
    except accounts.AccountError as exc:
        raise HTTPException(status_code=401, detail=str(exc)) from exc
    except Exception as exc:
        logging.warning('Account lookup failed: %s', type(exc).__name__)
        raise HTTPException(status_code=503, detail='Account service is temporarily unavailable.') from exc
    if not user:
        raise HTTPException(status_code=401, detail='Account session is no longer valid.')
    return user

@app.post('/api/auth/register')
async def register(request: AuthRequest):
    from travel_planner import accounts
    try:
        accounts.create_access_token('configuration-check')
        user = await run_in_threadpool(accounts.register_user, request.email, request.password)
        return {'access_token': accounts.create_access_token(user['id']), 'token_type': 'bearer', 'user': user}
    except accounts.AccountExistsError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except accounts.AccountError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except Exception as exc:
        logging.warning('Account operation failed: %s', type(exc).__name__)
        raise HTTPException(status_code=503, detail='Account service is not configured or database is unavailable.') from exc

@app.post('/api/auth/login')
async def login(request: AuthRequest):
    from travel_planner import accounts
    try:
        accounts.create_access_token('configuration-check')
        user = await run_in_threadpool(accounts.authenticate_user, request.email, request.password)
        if not user:
            raise HTTPException(status_code=401, detail='Email or password is incorrect.')
        return {'access_token': accounts.create_access_token(user['id']), 'token_type': 'bearer', 'user': user}
    except HTTPException:
        raise
    except Exception as exc:
        logging.warning('Account operation failed: %s', type(exc).__name__)
        raise HTTPException(status_code=503, detail='Account service is not configured or database is unavailable.') from exc

@app.get('/api/auth/me')
async def auth_me(user: dict = Depends(_authenticated_user)):
    return {'user': user}

@app.post('/api/trips', status_code=201)
async def create_saved_trip(request: SaveTripRequest, user: dict = Depends(_authenticated_user)):
    from travel_planner import accounts
    try:
        return await run_in_threadpool(accounts.save_trip, user['id'], request.request_text, request.answer, request.dashboard, request.title)
    except accounts.AccountError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except Exception as exc:
        logging.warning('Trip storage operation failed: %s', type(exc).__name__)
        raise HTTPException(status_code=503, detail='Trip storage is unavailable.') from exc

@app.get('/api/trips')
async def get_saved_trips(user: dict = Depends(_authenticated_user)):
    from travel_planner import accounts
    try:
        return {'trips': await run_in_threadpool(accounts.list_trips, user['id'])}
    except Exception as exc:
        logging.warning('Trip storage operation failed: %s', type(exc).__name__)
        raise HTTPException(status_code=503, detail='Trip storage is unavailable.') from exc

@app.get('/api/trips/{trip_id}')
async def get_saved_trip(trip_id: str, user: dict = Depends(_authenticated_user)):
    from travel_planner import accounts
    try:
        trip = await run_in_threadpool(accounts.get_trip, user['id'], trip_id)
        if not trip:
            raise HTTPException(status_code=404, detail='Saved trip not found.')
        return trip
    except HTTPException:
        raise
    except Exception as exc:
        logging.warning('Trip storage operation failed: %s', type(exc).__name__)
        raise HTTPException(status_code=503, detail='Trip storage is unavailable.') from exc

@app.delete('/api/trips/{trip_id}', status_code=204)
async def remove_saved_trip(trip_id: str, user: dict = Depends(_authenticated_user)):
    from travel_planner import accounts
    try:
        deleted = await run_in_threadpool(accounts.delete_trip, user['id'], trip_id)
        if not deleted:
            raise HTTPException(status_code=404, detail='Saved trip not found.')
        return Response(status_code=204)
    except HTTPException:
        raise
    except Exception as exc:
        logging.warning('Trip storage operation failed: %s', type(exc).__name__)
        raise HTTPException(status_code=503, detail='Trip storage is unavailable.') from exc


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
