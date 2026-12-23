# Agentic Travel Planner

A production-oriented travel planning application built with FastAPI, LangGraph, FreeModel, Tavily and PostgreSQL. It researches a trip across specialist domains, streams progress and answer tokens, and keeps price/booking uncertainty explicit.

> **Honest status:** this is a portfolio-grade implementation under active development, not a live travel agency. Real-time airfare, train inventory, hotel availability, restaurant reservations, payments and supplier bookings require approved provider access and credentials. Search snippets are never presented as confirmed inventory.

## Workflow

```text
User request
   |
Request analyzer (route, dates, travelers, budget hints)
   |
   |
   +-- Flight status agent (AviationStack; status only)
   +-- Flight fare API agent (API.SH Skyscanner; read-only offers)
   +-- Hotel agent (Tavily research + API.SH date-priced listings)
   +-- Train agent (API.SH Indian Railways; public schedules/indicative fares)
   +-- Bus agent (BusPlease MCP; provider-listed buses/fares/seats)
   +-- Structured API collection (Skyscanner, Booking RapidAPI, Tripadvisor RapidAPI, Indian Rail, BusPlease, Maps, Open-Meteo, OSRM)
   |
API fan-in
   |
   +-- Accommodation specialist (API first; Tavily, then Keenable fallback)
   +-- Transport specialist (flight/train/bus API first; Tavily, then Keenable fallback)
   +-- Food specialist (Maps API first; Tavily, then Keenable fallback)
   +-- Sightseeing specialist (Places API first; Tavily, then Keenable fallback)
   +-- Weather / route web fallback only when structured APIs are unavailable
   |
Evidence Analyzer (reconcile sources, reject mismatches, preserve provenance)
   |
Budget Validator (deterministic Python; provider quotes only)
   |
Itinerary Planner (single FreeModel synthesis call)
   |
Deterministic verification checks
   |
Markdown response streamed over Server-Sent Events
```

The graph uses parallel research branches to reduce wall-clock time and one final LLM call to control latency and token cost. PostgreSQL-backed LangGraph checkpoints support a stable `thread_id` across turns.

## Implemented capabilities

- FreeModel OpenAI-compatible chat endpoint; model configurable by environment.
- API-first specialist agents with Tavily web research and Keenable Search + Fetch as a fallback when Tavily is unavailable or returns no usable sources.
- Free provider enrichment: BusPlease public MCP bus search (live departures, fares and seats-left), Open-Meteo destination weather, OSRM city-centre driving estimate, optional OpenTripMap POI discovery, API.SH Skyscanner flight fares, Skyscanner date-specific hotel offers, Indian Railways schedules/indicative fares, and optional Amadeus TEST offers.
- SSE status events followed by incremental final-answer tokens.
- Trip/source/cost/budget Pydantic contracts.
- Deterministic budget normalization for per-person vs group costs. The budget agent runs after research fan-in, selects the cheapest numeric quote per category instead of adding alternative offers, and withholds remaining budget while required categories are missing.
- Separate streamed status events for flight fares, hotels, trains, buses, food/places, sightseeing, weather and routing API lookups.
- A budget overview card shows the user's stated cap and only provider-quoted totals; it does not invent a spend or remaining balance.
- Source URL allow-listing/deduplication and unsupported-price warning utility.
- Offline regression tests and a 40-case India-focused golden dataset covering route/date parsing, provider failures, fallback behavior, price hallucination, prompt injection, out-of-scope requests and secret leakage.
- Deterministic retrieval precision/recall, expected-fact recall and credential-leakage smoke checks. These are offline guardrails, not a claim of measured live LLM answer quality.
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
- Tavily Search (primary web research)
- Keenable Search + Fetch (keyless secondary web fallback; optional `KEENABLE_API_KEY` for higher limits)
- AviationStack flight status
- PostgreSQL + LangGraph Postgres checkpointer
- Pydantic, pytest, Docker

## Setup (Windows PowerShell)

```powershell
git clone https://github.com/furrysachin/Multi-Agent-System-Simple.git
cd Multi-Agent-System-Simple
git switch feat/production-travel-platform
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
- `DATABASE_URL` pointing to a running PostgreSQL database

Optional web search configuration:
- `TAVILY_API_KEY` (primary web search; existing integration retained)
- `KEENABLE_API_KEY` (optional; Keenable works keyless on a shared, rate-limited public tier)
- `KEENABLE_API_URL` (defaults to `https://api.keenable.ai`)

Optional:
- `AVIATIONSTACK_API_KEY` (flight status only)
- `AMADEUS_CLIENT_ID` and `AMADEUS_CLIENT_SECRET` (Amadeus TEST offers only; cached/limited, not live inventory)
- `OPENTRIPMAP_API_KEY` (POI discovery; free tier is non-commercial)
- `APISH_API_KEY` (Indian train schedules and indicative fare data; 1,000 free credits/month)
- `TRAVEL_ASSISTANT_USER_AGENT` (identify the app in provider requests)
- `DEFAULT_ORIGIN_IATA` (leave empty to ask for origin)
- LangSmith tracing variables

Start PostgreSQL and create the configured database before starting the app. Then:

```powershell
python -m uvicorn app:app --reload
```

Open http://127.0.0.1:8000.

## Example request

```text
Plan a 5-day trip from Delhi to Goa for 3 people.
Total group budget ₹50,000. Include outbound and return
transport, hotel, local travel, food, cafes and sightseeing.
```

## One-command local verification (Windows PowerShell)

After activating the project virtual environment and installing `requirements-dev.txt`, run:

```powershell
.\scripts\verify_project.ps1
```

This runs Python compilation, the full pytest suite, golden-data/safety evaluation, frontend syntax validation, whitespace checks and a Docker image build. To include the external Keenable live smoke test as well:

```powershell
$env:RUN_KEENABLE_LIVE_SMOKE = "1"
.\scripts\verify_project.ps1
Remove-Item Env:RUN_KEENABLE_LIVE_SMOKE
```

## Live Keenable smoke test

After installing requirements, run the optional live Search + Fetch check:

```powershell
python -m evals.live_provider_smoke
```

It makes one small public-tier Keenable search and fetch request, prints only status/counts/source URLs, and never prints credentials or full page contents. Keyless access is rate-limited per IP; set `KEENABLE_API_KEY` in your local `.env` only if you need higher limits. This live check is intentionally not part of CI so temporary external outages do not make deterministic tests flaky.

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
- Add authentication, per-user authorization, rate limiting, CSRF/origin policy, request limits and log redaction before exposing a public deployment.
- Never store payment-card data in this application.
- Require explicit user confirmation before any irreversible booking or cancellation.
- Configure HTTPS, database backups, retention/deletion policy and observability before production traffic.

## Author

**Sachin Kumar** · [GitHub](https://github.com/furrysachin) · [LinkedIn](https://www.linkedin.com/in/sachin-kumar-3476aa24a/)
