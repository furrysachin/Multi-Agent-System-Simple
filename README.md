# Waypoint — Agentic AI Travel Planner

[![CI](https://github.com/furrysachin/Multi-Agent-System-Simple/actions/workflows/tests.yml/badge.svg?branch=feat%2Fpremium-travel-report-ui)](https://github.com/furrysachin/Multi-Agent-System-Simple/actions/workflows/tests.yml)
[![Python](https://img.shields.io/badge/Python-3.11%2B-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![FastAPI](https://img.shields.io/badge/API-FastAPI-009688?logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com/)
[![LangGraph](https://img.shields.io/badge/Orchestration-LangGraph-1C3C3C)](https://www.langchain.com/langgraph)

**Waypoint** is a research-first AI travel planner. It accepts a natural-language trip request, coordinates specialist research with **LangGraph**, gathers provider-backed travel information, validates evidence and budget data in Python, and streams a travel report into a responsive web interface.

> **Product boundary:** Waypoint researches, compares and plans. It does **not** book tickets or rooms, hold seats, reserve restaurants, collect payments or guarantee supplier inventory. Users follow external provider links and complete any purchase on the provider's own website.

> **Project status:** Active portfolio project. Provider access, data coverage and report completeness depend on the configured API keys, provider response, route and travel dates. Missing or unverified information must remain unavailable—not fabricated.

---

## Contents

- [What the product does](#what-the-product-does)
- [What appears in the UI](#what-appears-in-the-ui)
- [System architecture](#system-architecture)
- [UML diagrams](#uml-diagrams)
- [Agent responsibilities](#agent-responsibilities)
- [Providers and integrations](#providers-and-integrations)
- [Technology stack](#technology-stack)
- [Repository structure](#repository-structure)
- [Run locally](#run-locally)
- [Configuration](#configuration)
- [API endpoints](#api-endpoints)
- [Evidence, dates and budget rules](#evidence-dates-and-budget-rules)
- [Testing and CI](#testing-and-ci)
- [Current limitations and roadmap](#current-limitations-and-roadmap)
- [Security notes](#security-notes)
- [Author](#author)

---

## What the product does

A user can ask for a trip in plain language, for example:

```text
Plan a 5-day trip from Pune to Goa for 2 people.
Travel dates: 5 January 2027 to 10 January 2027.
Total group budget: ₹25,000.
Compare transport, accommodation, food, local travel and sightseeing.
```

The application:

1. Parses the origin, destination, dates, trip duration, traveller count and budget hints.
2. Runs independent research tasks through a LangGraph workflow.
3. Queries configured travel/search providers on a best-effort basis.
4. Keeps flight status separate from airfare search, and web research separate from confirmed inventory.
5. Calculates budget totals and planning envelopes with deterministic Python—not LLM arithmetic.
6. Runs evidence and unsupported-price checks on the generated report.
7. Streams progress and report text to the browser using Server-Sent Events (SSE).
8. Renders available provider results as visual cards, map pins and a printable report.

A provider outage or missing API key should produce an unavailable/partial result rather than being represented as a successful quote.

## What appears in the UI

The current frontend is a single-page **Waypoint Travel Studio** built with HTML, CSS and vanilla JavaScript. It is not a React/Next.js application.

### Main application shell

- Left sidebar with a new-chat action and in-session trip list.
- Welcome screen with suggested trip prompts.
- Main conversation/report area.
- Message composer with streaming assistant response.
- Responsive layout for desktop and smaller screens.

The current chat list is held in browser memory; it is not a durable user account or cross-device chat-history feature.

### Travel report components

The report is produced from the assistant's Markdown response plus structured card data emitted by the backend. The frontend decorates supported sections and adds cards when the corresponding provider data exists.

| Report area | What the UI can display | When data is missing |
|---|---|---|
| Trip cover / overview | Route, dates, duration, travellers and budget text | Missing request fields remain marked as not supplied |
| Destination photo gallery | Provider-supplied report images or place images | “Photo not provided by source” / unavailable note |
| Transport options | Flight/train/bus/road option cards, route, provider facts, price when supplied and external link | No-price or unavailable state; flight status is not shown as a fare |
| Hotels | Property cards, source image when returned, area, displayed price basis, occupancy, dates and external booking-site link | Image/link/price are explicitly unavailable; a nightly price must not be treated as a full-stay total |
| Day-wise itinerary | Markdown day sections decorated as itinerary cards | Writer fallback can produce a generic or incomplete plan; verify before relying on it |
| Restaurants and food | Place cards when local business results are returned | No fabricated restaurant, menu price or opening time |
| Interactive map | Leaflet map, OpenStreetMap tiles, returned place/hotel pins and available road-route geometry | A clear unavailable note when coordinates/route geometry are absent |
| Weather | Weather table transformed into compact weather cards when forecast data is returned | Forecast unavailable; climate averages are not a forecast |
| Budget | Budget envelope card and completeness note when structured budget data is returned | Remaining budget is withheld when verified cost categories are incomplete |
| Print / PDF | “Download / Print itinerary” opens the browser print dialog; choose Save as PDF | Depends on the browser's print support |

Images, prices, ratings, schedules, coordinates and links are not guaranteed for every trip. Cards are conditional on returned data. The current implementation is a Markdown-plus-structured-card renderer; it is **not yet a fully typed, end-to-end `TripReport` schema renderer**.

---

## System architecture

### High-level architecture

```mermaid
flowchart TB
    U[Traveller] --> UI[Waypoint web UI<br/>HTML + CSS + vanilla JS]
    UI --> API[FastAPI application<br/>app.py]
    API --> SSE[SSE streaming endpoint]
    SSE --> GRAPH[LangGraph workflow<br/>backend.py]

    GRAPH --> PARSE[Request analysis<br/>route, dates, travellers, budget]
    PARSE --> FAN{Parallel research fan-out}

    FAN --> FLIGHT[Flight status research]
    FAN --> STAY[Accommodation research]
    FAN --> TRANSPORT[Transport research]
    FAN --> FOOD[Food and cafe research]
    FAN --> PLACES[Sightseeing and place research]
    FAN --> FREE[Free provider enrichment]

    FLIGHT --> SOURCES[Collected provider evidence]
    STAY --> SOURCES
    TRANSPORT --> SOURCES
    FOOD --> SOURCES
    PLACES --> SOURCES
    FREE --> SOURCES

    SOURCES --> BUDGET[Python budget calculations]
    BUDGET --> WRITER[Configured FreeModel writer]
    WRITER --> VERIFY[Source and unsupported-price checks]
    VERIFY --> RESULT[Report text + structured card payload]
    RESULT --> UI

    GRAPH <--> DB[(PostgreSQL<br/>LangGraph checkpoint)]
```

### Request-to-report sequence

```mermaid
sequenceDiagram
    autonumber
    actor Traveller
    participant Browser as Waypoint UI
    participant API as FastAPI (app.py)
    participant Graph as LangGraph (backend.py)
    participant Providers as Provider adapters
    participant DB as PostgreSQL
    participant LLM as FreeModel endpoint

    Traveller->>Browser: Enter trip request
    Browser->>API: POST /chat/stream
    API->>Graph: stream_travel_agent(message, thread_id)
    Graph->>DB: Load/save graph checkpoint
    Graph->>Graph: Parse route, dates, travellers and budget
    par Specialist research
        Graph->>Providers: Flight status + web search
        Graph->>Providers: Hotel and transport research
        Graph->>Providers: Food, POI, weather and route lookups
    end
    Providers-->>Graph: Provider evidence / unavailable states
    Graph->>Graph: Deterministic budget and evidence checks
    Graph->>LLM: Synthesize report using configured model
    LLM-->>Graph: Report text and usage (when exposed)
    Graph-->>API: Status, token and completion events
    API-->>Browser: SSE data events
    Browser->>Browser: Render Markdown, cards, map and print controls
    Browser-->>Traveller: Visual travel report
```

### UML use-case diagram

```mermaid
flowchart LR
    Traveller((Traveller))
    subgraph Waypoint[Waypoint Travel Planner]
      UC1([Describe trip])
      UC2([Compare transport])
      UC3([Review accommodation])
      UC4([Explore places and food])
      UC5([View map and weather])
      UC6([Review budget])
      UC7([Print / save report as PDF])
      UC8([Open external provider link])
    end
    Traveller --> UC1
    Traveller --> UC2
    Traveller --> UC3
    Traveller --> UC4
    Traveller --> UC5
    Traveller --> UC6
    Traveller --> UC7
    Traveller --> UC8
```

### Main backend modules

| Module | Responsibility |
|---|---|
| `app.py` | FastAPI app, home page, health route, bus search endpoint, chat endpoint and SSE endpoint |
| `backend.py` | LangGraph state, request analysis, specialist agent nodes, graph assembly, report streaming and card normalization |
| `travel_planner/writer.py` | OpenAI-compatible HTTP client for the configured FreeModel gateway, bounded retries and optional token streaming |
| `travel_planner/providers.py` | Weather, geocoding, road routing, POI, flight/hotel search, local places and Indian Railways provider adapters |
| `travel_planner/busplease.py` | Read-only BusPlease remote MCP client and bus-search normalization |
| `travel_planner/budget.py` | Deterministic cost aggregation and planning-envelope calculations |
| `travel_planner/schemas.py` | Pydantic request, evidence, cost, budget and agent-status contracts |
| `travel_planner/quality.py` | Source URL validation, unsupported-price checks, writer input compaction and safe diagnostics |
| `travel_planner/date_parser.py` | Natural-language trip date, duration and route extraction |
| `travel_planner/research.py` | Research-query construction |
| `travel_planner/agent_runtime.py` | Safe agent execution wrappers |
| `travel_planner/observability.py` | Provider usage and LLM usage normalization |
| `tools/flight_tool.py` | AviationStack flight-status lookup and airport/IATA route parsing |
| `tools/tavily_tool.py` | Attributed web search |
| `static/app.js` | SSE client, Markdown rendering, cards, Leaflet map and print action |
| `static/app.css` | Responsive Waypoint visual system, report cards and print styles |
| `templates/index.html` | Single-page application shell and frontend dependencies |

---

## Agent responsibilities

The LangGraph workflow coordinates specialist tasks. The precise result available in a report depends on request completeness and provider responses.

| Workflow node / task | Responsibility | Important boundary |
|---|---|---|
| Request analyzer | Extract route, airport codes, dates, travellers, duration and budget hints | Dates are inclusive; unresolved/ambiguous inputs should not be silently invented |
| Flight agent | Retrieve flight-status research through AviationStack when configured | Flight status is not airfare, a ticket offer or seat availability |
| Free provider agent | Collect available flight/hotel fares, train data, local places, weather, route and optional test offers | Each provider's own evidence and cache limitations must be retained |
| Accommodation agent | Search accommodation information and provider-linked research | Web snippets are not room availability or a confirmed full-stay quote |
| Transport agent | Research outbound/return options and available provider results | Timetables, indicative fares and live offers are different evidence types |
| Food agent | Research restaurants, cafes and food options | Do not infer current menu prices or opening status from generic snippets |
| Sightseeing agent | Research attractions and places | POI discovery does not prove current hours, ticket availability or admission price |
| Budget agent | Aggregate known costs and create planning envelopes in Python | Missing required categories prevent a verified remaining-balance calculation |
| Final writer | Synthesize available evidence into the report through configured FreeModel | Model output is checked; writer/provider failures can result in a fallback report |
| Verification agent | Check sources and unsupported price statements | A warning is not a substitute for a provider quote |

---

## Providers and integrations

Provider integrations are best-effort and may be disabled when credentials are absent. A successful API call does not automatically mean the returned result is bookable or guaranteed.

| Provider / service | Used for | Evidence / limitations |
|---|---|---|
| **FreeModel** | Final itinerary/report synthesis through an OpenAI-compatible chat-completions API | Default base URL: `https://freemodel.in/v1`; default model: `deepseek-v4.1-flash-1017`. Optional fallback model IDs must be explicitly configured. The LangChain `ChatOpenAI` class is used as a compatible client; this does not mean the app calls OpenAI-hosted models. |
| **Tavily Search** | Web research for accommodation, transport, food and sightseeing | Search snippets and URLs are research leads, not live supplier inventory or confirmed prices |
| **AviationStack** | Flight status lookup | Status only; never use it as an airfare source |
| **API.SH — Skyscanner Flights** | Public flight-fare search in India market / INR | Read-only search results; price and availability can change; not a ticket hold or booking |
| **API.SH — Skyscanner Hotels** | Date-based hotel listing search | Returned displayed prices need date/occupancy/basis checks; no in-app reservation |
| **API.SH — Indian Railways** | Station lookup, trains between stations and public timetable/indicative fare information | Not seat inventory, PNR status or ticket booking |
| **API.SH — Google Maps** | Local business/place search and Distance Matrix route estimates | Listing details and route estimates can change; check current hours and traffic |
| **BusPlease public MCP** | Intercity bus search, provider-listed fares, departure details, seats-left field and external booking link when returned | Public read-only MCP search; no key or sign-in in this adapter. The provider's returned seats-left value is not a hold or guarantee. Booking happens on BusPlease. |
| **Open-Meteo** | Geocoding and weather forecast | Forecast horizon is limited by the API response; forecasts are not guarantees |
| **OSRM public demo** | City-centre driving route estimate and GeoJSON geometry | Driving only; public demo has no production SLA and is not public transport routing |
| **OpenTripMap** | Optional points-of-interest discovery | API key required; POIs do not establish opening hours, ticket prices or availability; check its free-tier terms |
| **Amadeus TEST** | Optional test-environment flight/hotel offer research | Limited/cached test data; not live production inventory and not a booking integration |
| **PostgreSQL + LangGraph Postgres checkpointer** | Graph checkpoint persistence by thread ID | Requires a reachable PostgreSQL database and valid `DATABASE_URL` |

### Provider setup references

- BusPlease MCP: https://busplease.com/developers
- API.SH: https://api.sh/
- Open-Meteo: https://open-meteo.com/
- OpenTripMap: https://dev.opentripmap.org/
- Amadeus for Developers: https://developers.amadeus.com/
- AviationStack: https://aviationstack.com/
- Tavily: https://tavily.com/

---

## Technology stack

### Backend and orchestration

- **Python 3.11+**
- **FastAPI** — HTTP API and server-side application
- **Uvicorn** — ASGI development/runtime server
- **LangGraph** — stateful workflow orchestration and parallel specialist nodes
- **LangChain** and **langchain-openai** — model interface and message abstractions
- **FreeModel** — configured OpenAI-compatible model gateway
- **Pydantic** — typed request, cost, budget and agent contracts
- **psycopg** and **langgraph-checkpoint-postgres** — PostgreSQL connectivity and graph checkpointing
- **requests**, **python-dotenv**, **certifi**, **airportsdata**, **pycountry** — HTTP, configuration, TLS certificates and travel-location parsing

### Frontend and visualization

- **HTML5** — application shell
- **CSS3** — responsive layout, report cards and print stylesheet
- **Vanilla JavaScript** — chat interactions, SSE parsing and report components
- **Marked** — Markdown-to-HTML rendering
- **DOMPurify** — sanitization of rendered Markdown HTML
- **Leaflet** — interactive map
- **OpenStreetMap tiles** — map tile layer and attribution

### Quality and delivery

- **pytest** and **httpx** — automated tests / API test client
- **GitHub Actions** — CI workflow
- **Docker** — container image build and runtime packaging
- **LangSmith** — optional tracing configuration

---

## Repository structure

```text
Multi-Agent-System-Simple/
├── .github/
│   └── workflows/
│       └── tests.yml              # CI: compile, JS syntax, Docker build, pytest
├── booking/                       # Provider-neutral, fail-closed booking contract
├── docs/                          # Architecture, validation and production notes
├── evals/
│   ├── datasets/                  # Travel golden prompts
│   ├── metrics.py                 # Deterministic retrieval/evaluation metrics
│   └── tests/                     # Evaluation and booking-contract tests
├── static/
│   ├── app.css                    # UI and print styles
│   └── app.js                     # SSE, Markdown, cards, map and print behavior
├── templates/
│   └── index.html                 # Waypoint single-page app shell
├── tests/                         # API, workflow, provider and domain tests
├── tools/
│   ├── flight_tool.py             # AviationStack and airport parsing
│   └── tavily_tool.py             # Web search adapter
├── travel_planner/
│   ├── agent_runtime.py           # Safe agent wrappers
│   ├── budget.py                  # Deterministic budget engine
│   ├── busplease.py               # BusPlease MCP adapter
│   ├── date_parser.py             # Date and route extraction
│   ├── observability.py            # Usage normalization
│   ├── providers.py                # Travel provider adapters
│   ├── quality.py                  # Evidence and writer quality helpers
│   ├── research.py                 # Search query construction
│   ├── schemas.py                  # Pydantic domain contracts
│   └── writer.py                   # FreeModel writer client
├── app.py                         # FastAPI application entry point
├── backend.py                     # LangGraph workflow and orchestration
├── requirements.txt               # Runtime dependencies
├── requirements-dev.txt           # Development/test dependencies
├── Dockerfile                     # Container build
└── README.md
```

---

## Run locally

### 1. Clone the repository

```powershell
git clone https://github.com/furrysachin/Multi-Agent-System-Simple.git
cd Multi-Agent-System-Simple
```

To work on the current UI/audit pull-request branch:

```powershell
git fetch origin
git switch feat/premium-travel-report-ui
git pull origin feat/premium-travel-report-ui
```

### 2. Create and activate a virtual environment

Use Python 3.11 or another version supported by the installed dependencies. CI currently tests Python 3.11.

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
```

If PowerShell blocks activation for this terminal session:

```powershell
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
.\.venv\Scripts\Activate.ps1
```

### 3. Configure environment variables

```powershell
Copy-Item .env.example .env
```

Edit `.env` locally and add the required keys. Do not commit `.env`.

### 4. Start PostgreSQL

The current workflow initializes the PostgreSQL checkpointer when the backend workflow is imported. PostgreSQL must be running and the database in `DATABASE_URL` must already exist.

For a local Windows PostgreSQL installation, a URL typically looks like:

```text
DATABASE_URL=postgresql://USER:PASSWORD@localhost:5432/DATABASE_NAME
```

For an app running directly on Windows, use `localhost` when PostgreSQL is listening on the host. `host.docker.internal` is generally intended for a process running inside Docker that needs to reach the host; it is not the default hostname for a Windows-hosted Uvicorn process.

If PostgreSQL itself is in Docker, publish its container port to a host port and use that published host port from Windows. Do not connect the travel planner to another project's database (for example, an Airflow metadata database) unless you intentionally created a separate database and credentials for this app.

### 5. Start the web application

The FastAPI instance is defined in `app.py`, not `backend.py`.

```powershell
python -m uvicorn app:app --reload
```

Open:

- Web UI: http://127.0.0.1:8000
- Health endpoint: http://127.0.0.1:8000/health
- OpenAPI docs: http://127.0.0.1:8000/docs

The health endpoint is a liveness response; it does not prove PostgreSQL or external providers are reachable.

---

## Configuration

Copy `.env.example` to `.env`. Never put real credentials in README, source code, screenshots, logs or commits.

### Required for the current workflow

| Variable | Purpose |
|---|---|
| `FREEMODEL_API_KEY` | API key for the configured FreeModel gateway |
| `TAVILY_API_KEY` | Web research |
| `DATABASE_URL` | PostgreSQL connection string used by the LangGraph checkpointer |

### Optional integrations

| Variable | Purpose |
|---|---|
| `FREEMODEL_BASE_URL` | Defaults to `https://freemodel.in/v1` |
| `FREEMODEL_MODEL` | Defaults to `deepseek-v4.1-flash-1017` |
| `FREEMODEL_FALLBACK_MODELS` | Explicit comma-separated fallback model IDs supported by the configured gateway; empty by default |
| `FREEMODEL_WRITER_TIMEOUT` | Writer timeout in seconds; code bounds it to a safe range |
| `AVIATIONSTACK_API_KEY` | Flight-status research |
| `APISH_API_KEY` | Skyscanner, Google Maps and Indian Railways adapters |
| `OPENTRIPMAP_API_KEY` | Optional POI discovery |
| `AMADEUS_CLIENT_ID`, `AMADEUS_CLIENT_SECRET` | Optional Amadeus TEST offer research only |
| `TRAVEL_ASSISTANT_USER_AGENT` | User-Agent string for provider requests |
| `DEFAULT_ORIGIN_IATA` | Optional fallback origin airport code |
| `LANGSMITH_TRACING`, `LANGSMITH_API_KEY`, `LANGSMITH_PROJECT` | Optional LangSmith tracing |

BusPlease's public MCP search adapter does not require an API key or sign-in.

---

## API endpoints

| Method | Path | Purpose |
|---|---|---|
| `GET` | `/` | Serve the Waypoint web UI |
| `GET` | `/health` | Liveness response |
| `POST` | `/api/bus/search` | Read-only BusPlease intercity bus search |
| `POST` | `/chat` | Non-streaming chat request |
| `POST` | `/chat/stream` | SSE progress, token and completion events |
| `GET` | `/docs` | FastAPI OpenAPI documentation |

Example bus-search request:

```json
{
  "source_city": "Pune",
  "destination_city": "Goa",
  "journey_date": "2027-01-05"
}
```

Example chat request:

```json
{
  "message": "Plan a 4-day trip from New Delhi to Pune for 1 traveller.",
  "thread_id": "optional-client-thread-id"
}
```

The chat request accepts an optional thread ID for graph checkpointing. The current application does not provide account authentication or per-user ownership enforcement for thread IDs; do not expose it as a multi-user production service without adding those controls.

---

## Evidence, dates and budget rules

### Evidence labels and provider boundaries

- Flight status and flight fares are separate provider capabilities.
- Tavily search results are web research, not confirmed hotel availability or ticket inventory.
- Public Skyscanner fares and hotel listings are read-only search results; prices can change before purchase.
- Indian Railways results are timetable/indicative fare data, not seat inventory, PNR status or booking.
- BusPlease seats-left values are provider-reported search data, not a seat hold or guarantee.
- Amadeus TEST offers are limited/cached test data, not production inventory.
- Open-Meteo provides forecasts for its supported forecast horizon; do not label climate averages as a forecast.
- OSRM returns a driving estimate between geocoded city centres; it is not a train, bus or transit route.
- A place/POI result does not prove opening hours, admission prices or timed-ticket availability.

### Date handling

Date ranges are inclusive. For example, **5 January to 10 January is 6 calendar days and 5 nights**. When the user's stated number of days conflicts with the supplied date range, the application should disclose the mismatch and use the date range as the schedule source of truth. A date-derived checkout date is not the same as a user-confirmed return ticket.

### Budget handling

- Currency and per-person/group scope must be preserved.
- Python performs money arithmetic; the LLM is not the calculator.
- Planning envelopes are budget targets, not supplier quotes.
- Unknown or incompatible cost lines are not silently counted as verified costs.
- Remaining budget is withheld when required cost categories are incomplete.
- LLM dollar cost is not inferred from token counts; it remains unavailable unless a verified model price is supplied.

### Failure handling

Provider failures and writer errors can produce a partial or fallback report. A fallback is not a fully researched itinerary. Check missing evidence, dates, provider links and source timestamps before making travel decisions.

---

## Testing and CI

Install development dependencies:

```powershell
pip install -r requirements-dev.txt
```

Run tests:

```powershell
python -m compileall -q .
node --check static/app.js
pytest -q
python -m evals.run_evaluation
```

The GitHub Actions workflow currently runs:

1. Python 3.11 setup and test dependency installation.
2. Python source compilation.
3. Node.js setup and frontend JavaScript syntax check.
4. Docker image build.
5. Pytest regression suite.

The evaluation command validates the travel golden dataset and runs deterministic metric smoke checks. It is not a full live-LLM factuality benchmark, provider availability test, browser end-to-end suite, load test or production-readiness certification.

---

## Current limitations and roadmap

The following are known engineering gaps, not features to assume are already complete:

- The report is currently Markdown plus structured card payloads; a single typed Pydantic `TripReport` contract and deterministic report assembler are still future work.
- Budget aggregation is deterministic, but the current graph budget node has been audited as passing an empty cost-line list. Real provider evidence still needs normalization into `CostLine` objects before verified actuals can be shown.
- Backend model and PostgreSQL/checkpointer initialization occur at module import time; a lazy application/workflow factory and managed database pool are planned.
- Airport/city ambiguity (including multi-airport destinations such as Goa) needs an explicit user-facing resolution path.
- Authentication, per-user thread ownership, rate limiting, request origin/CSRF policy and stronger public-deployment protections are not implemented.
- Explicit SSE client-disconnect cancellation and browser-level DOM regression tests are still needed.
- Docker currently runs as root; non-root execution and container health checks are planned.
- Some frontend CDN assets should be pinned with integrity metadata.
- Browser print styles exist, but print/PDF layout still needs automated browser verification.
- Provider coverage and photo availability vary; no provider should be described as returning guaranteed results for every route/date.

Suggested implementation order:

1. Typed `TripReport` contract and deterministic assembler with schema tests.
2. Normalize provider offers, schedules and web evidence into typed source/cost records.
3. Feed verified `CostLine` records into the budget engine.
4. Add lazy backend/model/database lifecycle and PostgreSQL connection pooling.
5. Add explicit airport ambiguity handling and request validation.
6. Render the typed report contract in the frontend with stable empty/loading/error states.
7. Add auth/ownership/rate-limit/origin protections, SSE cancellation and non-root Docker.
8. Add browser tests for DOM hierarchy, responsive layout, maps and print output.

---

## Security notes

- Keep API keys and database credentials in local environment variables or a secret manager.
- Do not commit `.env`, tokens, provider responses containing sensitive data or raw prompts with private information.
- API error responses should not expose credentials or provider response bodies.
- Add authentication, authorization, per-user thread ownership, rate limiting, request-size limits and CSRF/origin policy before public multi-user deployment.
- Use HTTPS, database backups, retention/deletion controls and operational monitoring before production traffic.
- The product is read-only for travel planning. Do not wire a payment or booking action into the UI without a separate, explicit product/security review and user-confirmation flow.

## Author

**Sachin Kumar**  
[GitHub](https://github.com/furrysachin) · [LinkedIn](https://www.linkedin.com/in/sachin-kumar-3476aa24a/)


## Web research and grounding

Specialist research uses Tavily advanced search/extract when configured, with keyless DuckDuckGo fallback and direct HTTP page fetch. The shared adapter caches searches for 12 hours by normalized query and limits searches per trip. Retrieved pages are untrusted data. The deterministic grounding gate rejects names/prices that do not occur in the evidence; budget totals are computed in Python and withheld when comparable categories are missing. Paid API.SH, Amadeus TEST and AviationStack integrations are opt-in and disabled by default. Optional live smoke tests run with `pytest -m live`; the default suite excludes them. Offline golden assertions run with `python -m evals.run_evaluation`.


### Optional keyless DuckDuckGo MCP server

A candidate was checked before integration: [nickclyde/duckduckgo-mcp-server](https://github.com/nickclyde/duckduckgo-mcp-server). Its repository declares MIT; the package is `duckduckgo-mcp-server`; GitHub showed its latest commit as 2026-12-23 (v0.8.0). It provides `search` and `fetch_content` tools and requires no search API key. The application does not install or launch third-party server code automatically. To opt in, install/run it separately with `uvx duckduckgo-mcp-server --transport streamable-http --host 127.0.0.1 --port 8000`, then set `WEB_MCP_URL=http://127.0.0.1:8000/mcp`; the shared adapter calls `search` and `fetch_content` only when configured and the built-in DuckDuckGo fallback has no results.


## Developer scripts

Optional manual MCP smoke-test utilities live under `scripts/`. Automated regression
tests live under `tests/`; use `pytest -q` rather than the removed interactive root
`test.py`.
