# Travel AI Assistant — LangGraph + MCP

A FastAPI travel assistant that coordinates flight search, hotel/web research, and itinerary generation. The core workflow is implemented as a LangGraph state graph, with PostgreSQL-backed checkpointing so conversations can continue using a thread identifier.

## What it does

1. Receives a travel request through the `POST /chat` endpoint.
2. Searches flight information using the AviationStack-backed flight tool.
3. Searches for hotel information using Tavily.
4. Runs independent flight and hotel research nodes in parallel.
5. Uses FreeModel's free-tier `deepseek-v4.1-flash-1017` model for itinerary generation and final response synthesis.
6. Persists graph checkpoints with PostgreSQL and tracks actual LLM calls (not tool-node executions).

The graph is a parallel research-and-synthesis workflow. It does not currently perform autonomous booking or dynamic planner-based routing.

The repository also includes an MCP server exposing flight and hotel search as tools over stdio.

## Architecture

```text
Browser UI
   |
   v
FastAPI: POST /chat
   |
   v
LangGraph state workflow
   |
   +--> Flight research agent (AviationStack) --+
   |                                            |
   +--> Hotel research agent (Tavily) ----------+--> Itinerary specialist (FreeModel)
                                                |
                                                +--> Final response (FreeModel)
   |
   v
PostgreSQL checkpoint store (thread_id)

Separate MCP stdio server
   +--> search_flights_tool
   +--> search_hotels_tool
```

## Tech stack

- Python 3.11+
- FastAPI, Uvicorn, Pydantic
- LangGraph and LangChain
- FreeModel OpenAI-compatible API via LangChain's ChatOpenAI
- Tavily search
- AviationStack flight search integration
- PostgreSQL with psycopg and LangGraph Postgres checkpointing
- MCP Python SDK (stdio transport)
- Docker support

## Requirements

- Python 3.11+
- PostgreSQL database
- FreeModel API key (free-tier model available)
- Tavily API key
- AviationStack API key
- Docker Desktop (optional)

## Configuration

Create a `.env` file in the project root:

```env
FREEMODEL_API_KEY=your_freemodel_api_key
FREEMODEL_BASE_URL=https://freemodel.in/v1
FREEMODEL_MODEL=deepseek-v4.1-flash-1017
TAVILY_API_KEY=your_tavily_api_key
AVIATIONSTACK_API_KEY=your_aviationstack_api_key
# Optional fallback origin (IATA code). Without it, destination-only requests ask for an origin.
DEFAULT_ORIGIN_IATA=PNQ
DATABASE_URL=postgresql://user:password@localhost:5432/agent

# Optional LangSmith tracing
LANGSMITH_TRACING=false
LANGSMITH_API_KEY=your_langsmith_api_key
LANGSMITH_PROJECT=travel-assistant
```

Use the exact variable names read by the source code. Never commit `.env` or real credentials.

## Run locally

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
uvicorn app:app --reload
```

Open `http://localhost:8000`.

On macOS/Linux, activate with:

```bash
source .venv/bin/activate
```

## HTTP API

### `GET /`

Serves the browser interface.

### `POST /chat`

Request:

```json
{
  "message": "Plan a five-day trip from Dhaka to Japan",
  "thread_id": "optional-conversation-id"
}
```

The `thread_id` is used for conversation checkpoint continuity. Messages are limited to 4,000 characters. The API returns a generic gateway-style error if the assistant workflow fails; detailed exceptions are written to server logs.

## Evaluation and tests

Run the deterministic regression suite locally:

```bash
pytest -q
```

The tests cover common city/country-to-airport mappings, route parsing in both directions, the missing-origin guard, API input validation, and the liveness endpoint. GitHub Actions runs these tests on pushes to `main` and feature branches and on pull requests to `main`.

These are offline regression tests. They do not prove that FreeModel, Tavily, AviationStack, or PostgreSQL credentials and live services are working. A live integration run is still required with your own environment variables.

## MCP tools

Run the MCP server separately:

```bash
python mcp_server.py
```

It uses stdio transport and exposes:

- `search_flights_tool(query)`
- `search_hotels_tool(query)`

## Docker

The repository includes a Dockerfile. Build and run:

```bash
docker build -t travel-ai-assistant .
docker run --rm --env-file .env -p 8000:8000 travel-ai-assistant
```

If PostgreSQL is running on the host machine, configure the database host appropriately for Docker (for example, `host.docker.internal` on Docker Desktop).

## Limitations

- Search results depend on external provider availability and API quotas.
- This assistant provides travel research and planning; it does not complete flight or hotel bookings.
- Prices and availability must be verified with the relevant provider before purchase.

## Author

**Sachin Kumar** · [GitHub](https://github.com/furrysachin) · [LinkedIn](https://www.linkedin.com/in/sachin-kumar-3476aa24a/)
