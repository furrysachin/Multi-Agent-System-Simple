# AI Travel SaaS — Agentic Travel Planner

A natural-language AI travel planning product built with FastAPI, LangGraph, FreeModel, Tavily and PostgreSQL. A traveller describes a trip; specialist agents research transport, stays, food and sightseeing; the system prepares and verifies a day-wise plan with transparent costs and evidence.

**Product specification:** [docs/PRODUCT_SPEC.md](docs/PRODUCT_SPEC.md) — complete target user journey, agent responsibilities, LangGraph dependencies, dashboard, APIs, security, testing and release acceptance criteria.

> **Honest status:** this is a portfolio-grade implementation under active development, not a live travel agency. Real-time airfare, train inventory, hotel availability, restaurant reservations, payments and supplier bookings require approved provider access and credentials. Search snippets are never presented as confirmed inventory.

## Current workflow (implementation snapshot)

```text
User request
   |
Request analyzer (route, dates, travelers, budget hints)
   |
   +-- Flight status agent (AviationStack; status only)
   +-- Accommodation research agent (Tavily web research)
   +-- Transport research agent (Tavily; provider links, not live seats)
   +-- Food & cafe research agent (Tavily)
   +-- Sightseeing research agent (Tavily)
   |
   +-- Research fan-in barrier
           |
      Deterministic budget aggregation
           |
      FreeModel itinerary writer
           |
      Deterministic verification
   |
Final report + interactive dashboard streamed over Server-Sent Events
```

Independent research branches run concurrently. A fan-in barrier waits for all research workers before deterministic budget aggregation, itinerary writing and verification. PostgreSQL-backed LangGraph checkpoints support a stable `thread_id` across turns.

## Implemented capabilities

- FreeModel OpenAI-compatible chat endpoint; model configurable by environment.
- Parallel flight-status and web research for accommodation, transport, food and sightseeing.
- Free provider enrichment: BusPlease public MCP bus search (live departures, fares and seats-left), Open-Meteo destination weather, OSRM city-centre driving estimate, optional OpenTripMap POI discovery, API.SH Skyscanner flight fares, Skyscanner date-specific hotel offers, Indian Railways schedules/indicative fares, and optional Amadeus TEST offers.
- SSE status events followed by incremental final-answer tokens.
- Trip/source/cost/budget Pydantic contracts.
- Deterministic post-research budget aggregation for explicit BusPlease per-person fares and explicit total-stay hotel amounts. Competing offers are not summed; missing categories and currencies prevent a remaining-budget claim.
- Responsive trip dashboard with evidence-backed cost lines, provider source links, agent execution status, hotel/place cards and map view.
- Optional PostgreSQL-backed accounts and user-owned saved trips via `/api/auth/register`, `/api/auth/login`, `/api/auth/me`, and `/api/trips`; password hashes use scrypt and bearer sessions require `AUTH_SECRET_KEY`.
- Source URL allow-listing/deduplication and unsupported-price warning utility.
- Offline regression tests and a travel golden dataset.
- Provider-neutral hotel booking contract that requires explicit confirmation, offer recheck, idempotency and read-after-write verification. It fails closed without an authorized supplier adapter.

## Important provider distinctions

| Need | Current capability | What is still required |
|---|---|---|
| Flight schedules/status | AviationStack status feed | Fare/seat provider such as an approved Amadeus/Duffel integration |
| Flight fares | API.SH Skyscanner public search; Amadeus TEST fallback | Public displayed prices are read-only and can change; Amadeus TEST is cached/limited |
| Hotels | API.SH Skyscanner public date search; optional Amadeus TEST | Public listing availability/prices can change; no in-app booking or guarantee |
| Indian train schedules | API.SH Indian Railways adapter (station search + trains between stations) | 1,000 free credits/month; public timetable/indicative fares only, no seats, PNR or booking |
| Intercity buses | BusPlease public MCP connector (live bus search, fares, seats left and booking links) | No API key/sign-in; read-only search. Seat selection and payment happen on BusPlease; inventory changes live |
| Hotels | Tavily research + optional Amadeus TEST hotel-offer adapter | Amadeus TEST hotel inventory is limited/cached (e.g. selected test cities); live inventory/booking requires approved production supplier access |
| Weather | Open-Meteo forecast (free non-commercial tier; attribution required) | Commercial use requires a suitable plan/self-hosting |
| Road distance/time | OSRM public demo between city-centre geocodes | Self-host OSRM or contracted routing SLA for production; driving only |
| Attractions / POIs | Optional OpenTripMap API | Free plan is non-commercial only; check terms before commercial use |
| Local places and driving route estimates | API.SH Google Maps search + Distance Matrix | Public listing data and route estimates; confirm current opening hours and traffic; transit directions still need separate verification |

| Cafes/restaurants | Tavily research | Places/menu/availability provider for current operational details |
| Reservations/payments | No live booking | Contracted supplier, payment/security/compliance design and explicit user confirmation |

Do not use AviationStack as an airfare provider. Do not claim a hotel room, seat or reservation is available based only on a search result.

## Tech stack

- Python 3.11+
- FastAPI + Uvicorn
- LangGraph + LangChain
- FreeModel through `ChatOpenAI`
- Tavily Search
- AviationStack flight status
- PostgreSQL + LangGraph Postgres checkpointer
- Pydantic, pytest, Docker

## Setup (Windows PowerShell)

```powershell
git clone https://github.com/furrysachin/Multi-Agent-System-Simple.git
cd Multi-Agent-System-Simple
git switch feat/core-workflow-budget
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
```

Create local configuration:

```powershell
Copy-Item .env.example .env
```

Edit `.env` and provide your own keys. Never commit this file or paste credentials into chat.

Required for the current application:
- `FREEMODEL_API_KEY`
- `TAVILY_API_KEY`
- `DATABASE_URL` pointing to a running PostgreSQL database (or let Docker Compose set it for the app)

Optional:
- `AVIATIONSTACK_API_KEY` (flight status only)
- `AMADEUS_CLIENT_ID` and `AMADEUS_CLIENT_SECRET` (Amadeus TEST offers only; cached/limited, not live inventory)
- `OPENTRIPMAP_API_KEY` (POI discovery; free tier is non-commercial)
- `APISH_API_KEY` (Indian train schedules and indicative fare data; 1,000 free credits/month)
- `TRAVEL_ASSISTANT_USER_AGENT` (identify the app in provider requests)
- `DEFAULT_ORIGIN_IATA` (leave empty to ask for origin)
- `AUTH_SECRET_KEY` (required for account registration, login and saved trips; random 32+ characters)
- `POSTGRES_DB`, `POSTGRES_USER`, `POSTGRES_PASSWORD` (Docker Compose only)
- LangSmith tracing variables

### Docker Compose (recommended)

Set `FREEMODEL_API_KEY`, `TAVILY_API_KEY`, `AUTH_SECRET_KEY` (random 32+ characters), and `POSTGRES_PASSWORD` in `.env`. Start the app and PostgreSQL together:

```powershell
docker compose up --build
```

Open http://localhost:8000. The Compose stack stores PostgreSQL data in the `travel_postgres_data` volume and checks application/database readiness.

For a manual local run, start PostgreSQL yourself, set `DATABASE_URL` and the required provider keys, then:

```powershell
python -m uvicorn app:app --reload
```

Open http://127.0.0.1:8000.

## Example request

```text
Plan a 5-day trip from Pune to Goa for 2 people.
Total group budget ₹30,000. Include outbound and return
transport, hotel, local travel, food, cafes and sightseeing.
```

## BusPlease live bus search

The project uses BusPlease's public remote MCP connector at https://busplease.com/api/mcp. It requires **no API key, username or password** and is called server-side using Streamable HTTP MCP. The read-only search_buses tool returns provider-listed departures, operator, bus type, departure/arrival times, fare per seat, seats left, boarding information and a seat/booking link. The app never books, holds seats or takes payment; users recheck availability and complete booking on BusPlease. The provider asks clients not to bulk-copy timetables and rate-limits to 60 requests/minute per network address. See https://busplease.com/developers.

## Free provider setup

1. **Bus search:** BusPlease is integrated through its public MCP endpoint; no key or account setup is required. It returns live bus search results and seats-left counts where listed. It is read-only; seat selection and payment happen on BusPlease.
2. **Weather:** Open-Meteo works without a key for non-commercial use. Forecast requests are integrated automatically; cite Open-Meteo and show retrieval time.
3. **Attractions:** create an OpenTripMap account at https://dev.opentripmap.org/ and set `OPENTRIPMAP_API_KEY`. Its free tier is non-commercial and currently lists 5,000 requests/day; POIs do not imply current hours or ticket inventory.
4. **Public flight, hotel, local places, routing and Indian train search:** create one API.SH account at https://api.sh/ and set `APISH_API_KEY`. Each account currently receives 1,000 free credits/month. The project uses Skyscanner flight/hotel searches, Google Maps business search and Distance Matrix, and Indian Railways station/train search. Flight/hotel searches request India market and INR. Each endpoint is generally 1 credit/call (except providers whose docs list different prices). These are read-only public results: fares/availability can change, Indian train results do not include seat availability/PNR/booking, and nothing is purchased. API.SH response cache and `fetched_at` metadata are preserved.
5. **Amadeus TEST (optional):** create an app at https://developers.amadeus.com/ and set `AMADEUS_CLIENT_ID` + `AMADEUS_CLIENT_SECRET`. The code calls Amadeus TEST Flight Offers and Hotel Offers. Test data is limited/cached; hotel tests are mainly supported for selected chains/cities such as London/New York. It is not live bookable inventory. Production access requires moving the app to production and billing details.
6. **Road routing:** OSRM public demo is used for city-centre driving estimates only. It has no production SLA; self-host OSRM or choose a contracted provider before public commercial deployment.
7. **Hotels:** Amadeus test hotel data is limited to selected test chains/cities; no real-time room inventory is promised by this project yet. A hotel supplier/affiliate agreement is needed for bookable inventory.

Provider calls are best-effort: a provider timeout or missing key is recorded as unavailable and must not prevent the rest of the itinerary from being generated.

## Tests and evaluation

Offline regression tests:

```powershell
pip install -r requirements-dev.txt
pytest -q
python -m evals.run_evaluation
```

The tests validate deterministic code paths only. They do not prove live provider credentials, provider quotas, current prices, booking, deployment or production load behavior.

The API response includes end-to-end `latency_ms`, provider call/credit totals where returned, and LLM token usage when the model gateway exposes it. LLM dollar cost is deliberately left unavailable unless the gateway supplies a verified price; do not infer cost from token counts alone.

`python -m evals.run_evaluation` validates the golden dataset and runs metric smoke checks. It is not an end-to-end LLM quality benchmark. Run the live workflow with controlled test requests and record task success, factuality, source coverage, latency and provider usage separately.

Track these metrics before claiming production readiness:
- Task success and required-field completeness
- Source coverage and unsupported-price rate
- Budget arithmetic correctness
- Tool success/error/timeout rates
- End-to-end p50/p95 latency
- LLM token usage and estimated cost per trip
- Regression pass rate on the golden dataset

## Project structure

```text
app.py
backend.py
travel_planner/       # typed contracts, budget engine, research tasks, quality guards
tools/                # AviationStack and Tavily adapters
booking/              # fail-closed supplier booking contract
evals/                # golden dataset and offline metrics
tests/                # API, route and domain regression tests
static/ templates/     # browser UI
docs/                 # production readiness status
```

## Security notes

- Keep all secrets in environment variables or deployment secret stores.
- Authentication, expiring sessions and per-user saved-trip ownership are implemented; anonymous chat remains available. Add distributed rate limiting, origin policy, request quotas and stronger log redaction before public traffic.
- Never store payment-card data in this application.
- Account deletion/export, password reset, email verification and session revocation still need implementation before broad public release.
- Require explicit user confirmation before any irreversible booking or cancellation.
- Configure HTTPS, database backups, retention/deletion policy and observability before production traffic.

## Author

**Sachin Kumar** · [GitHub](https://github.com/furrysachin) · [LinkedIn](https://www.linkedin.com/in/sachin-kumar-3476aa24a/)
