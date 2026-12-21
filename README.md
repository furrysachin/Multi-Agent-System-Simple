# Agentic Travel Planner

A travel planning application built with FastAPI, LangGraph, FreeModel and PostgreSQL. It validates the trip request, retrieves structured provider results, normalizes each travel domain, reconciles sourced costs and renders a photo-rich report without making bookings.

> **Honest status:** this is a portfolio-grade implementation under active development, not a live travel agency. Real-time airfare, train inventory, hotel availability, restaurant reservations, payments and supplier bookings require approved provider access and credentials. Search snippets are never presented as confirmed inventory.

## Workflow

```text
User request
   |
Request analyzer + preflight (route, exact dates, travellers, budget)
   |
   +-- Flight fare agent (API.SH Skyscanner)
   +-- Provider collector (Booking.com, trains, buses, places, photos, weather, routes)
   +-- Initial budget validation
   |
Structured provider results fan out to deterministic specialists
   |
   +-- Hotel-card normalizer
   +-- Transport normalizer
   +-- Restaurant/cafe normalizer
   +-- Sightseeing normalizer
   |
Provider-backed budget reconciliation
   |
Single FreeModel synthesis call (complete response; no partial tokens)
   |
Deterministic price/route verification
   |
Final report + matching photo cards + map + budget UI over SSE
```

The graph does not run date-specific searches until origin, destination and a usable travel date range are identified. Tavily snippets and flight-status feeds are not treated as live inventory or airfare. The specialist agents consume structured provider results only, so generic web articles and raw API payloads are not shown as travel options. PostgreSQL-backed LangGraph checkpoints support a stable `thread_id` across turns.

## Implemented capabilities

- FreeModel OpenAI-compatible chat endpoint; model configurable by environment.
- Two-stage LangGraph orchestration: parallel provider retrieval followed by one focused normalizer per travel domain.
- Free/low-cost provider enrichment: BusPlease public MCP bus search (live departures, fares and seats-left), Open-Meteo weather, OSRM driving estimates, optional OpenTripMap POI discovery, API.SH Skyscanner flight/hotel search, Booking.com exact-date room rates, Google Maps places/photos/routes, Indian Railways public schedules/indicative fares, and IndiaRestros keyless Indian restaurant/menu search with INR prices where available.
- Google Maps local place cards can include provider coordinates, listing metadata, exact-place photo-gallery URLs and directions links. For Goa (GOI), the planner can request a bounded Google Maps Distance Matrix lookup from Dabolim Airport to up to eight attractions and OSRM road geometry between the exact provider coordinates; airport-reference routes are not hotel-origin routes or guaranteed future ETAs. IndiaRestros restaurant cards include published menu items, INR prices, vegetarian flags, cost-for-two, source links and restaurant detail coordinates/photos where returned; records are periodically refreshed, not live POS data. Photo and route enrichment is bounded and degrades to truthful placeholders when unavailable.
- SSE progress events followed by one complete final answer after verification; failed synthesis uses a deterministic evidence-only fallback.
- Trip/source/cost/budget Pydantic contracts.
- Deterministic budget normalization for per-person vs group costs. Remaining budget is not shown when required categories are missing.
- Inclusive date-range validation: dates determine calendar days/nights; conflicting typed duration is disclosed.
- Adjustable budget envelopes are labeled as planning targets, never as provider quotes.
- Hotel search uses the requested destination, dates and traveller count; cards use only matching provider property photos and exact provider URLs. Goa rail research checks relevant station alternatives.
- Source URL allow-listing/deduplication and unsupported-price warning utility.
- Offline regression tests and a travel golden dataset.
- Provider-neutral hotel booking contract that requires explicit confirmation, offer recheck, idempotency and read-after-write verification. It fails closed without an authorized supplier adapter.

## Important provider distinctions

| Need | Current capability | What is still required |
|---|---|---|
| Flight fares | API.SH Skyscanner public search | Displayed offers are read-only and can change; route IATA codes and travel dates are required |
| Flight fares | API.SH Skyscanner public search; Amadeus TEST fallback | Public displayed prices are read-only and can change; Amadeus TEST is cached/limited |
| Hotels | API.SH Skyscanner date search + Booking.com search and exact-date room-rate lookup | Booking.com room rates are queried for the requested dates, adults and rooms; taxes, availability, cancellation and meal plan are shown only when returned. Public rates can change; no in-app booking or guarantee |
| Indian train schedules | API.SH Indian Railways adapter (station search + trains between stations) | API.SH account has 1,000 free credits/month across supported endpoints; public timetable/indicative fares only, no seats, PNR or booking |
| Intercity buses | BusPlease public MCP connector (live bus search, fares, seats left and booking links) | No API key/sign-in; read-only search. Seat selection and payment happen on BusPlease; inventory changes live |
| Booking.com room availability | API.SH `/booking/v1/search` + `/booking/v1/hotel-rooms` | Same API.SH key; 1 credit per call; exact-date room-rate results are read-only and can change before the user opens Booking.com |
| Weather | Open-Meteo forecast (free non-commercial tier; attribution required) | Commercial use requires a suitable plan/self-hosting |
| Road distance/time | OSRM public demo between city-centre geocodes | Self-host OSRM or contracted routing SLA for production; driving only |
| Attractions, tours and tickets | Google Maps places + API.SH Booking.com attractions (listed price/photos/duration) + optional OpenTripMap POIs | Booking.com ticket prices are public listings, not date/slot-specific availability; OpenTripMap free tier is non-commercial only |
| Local places, photos and driving directions | API.SH Google Maps search/photos/Distance Matrix | 1,000 free credits/month per API.SH account; Google Maps endpoints consume credits per call. Public listings/photos and driving estimates are read-only; confirm hours/traffic.
| Interactive map tiles | Leaflet + OpenStreetMap standard tiles | No API key for light interactive use; show © OpenStreetMap contributors, use the exact tile URL, honour caching and usage policy; no SLA.
| Route geometry | OSRM public demo using exact provider coordinates | No key, but demo has no production SLA; driving routes only. Use a self-hosted/contracted router for production traffic |

| Cafes/restaurants | API.SH Google Maps + IndiaRestros keyless API (menus and INR prices where available) | IndiaRestros reads need no key and allow 120 requests/minute/IP; records are periodically refreshed, not a live POS feed. Recheck menu prices/hours with the venue |
| Reservations/payments | No live booking | Contracted supplier, payment/security/compliance design and explicit user confirmation |

Do not use AviationStack as an airfare provider. Do not claim a hotel room, seat or reservation is available based only on a search result.

## Tech stack

- Python 3.11+
- FastAPI + Uvicorn
- LangGraph + LangChain
- FreeModel through `ChatOpenAI`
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

Optional:
- `AMADEUS_CLIENT_ID` and `AMADEUS_CLIENT_SECRET` (Amadeus TEST offers only; cached/limited, not live inventory)
- `OPENTRIPMAP_API_KEY` (POI discovery; free tier is non-commercial)
- `APISH_API_KEY` (Indian train schedules and indicative fare data; 1,000 free credits/month)
- `TRAVEL_ASSISTANT_USER_AGENT` (identify the app in provider requests)
- LangSmith tracing variables

Start PostgreSQL and create the configured database before starting the app. Then:

```powershell
python -m uvicorn app:app --reload
```

Open http://127.0.0.1:8000.

## Example request

```text
Plan a 5-day trip from Delhi to Goa for 3 people.
Travel dates: 5 January 2027 to 9 January 2027.
Total group budget ₹50,000. Include outbound and return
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

Date ranges are inclusive: 5 January through 10 January is 6 calendar days and 5 nights. When a typed duration conflicts with supplied dates, the report discloses the mismatch and uses the dates as the schedule source of truth. Budget envelopes are adjustable planning targets only; they are never counted as sourced costs or used to calculate remaining budget.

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
