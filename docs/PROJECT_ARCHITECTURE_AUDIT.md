# Project Architecture Audit — Stage 1

**Audit snapshot:** 2026-12-21  
**Repository:** furrysachin/Multi-Agent-System-Simple  
**Branch:** feat/premium-travel-report-ui  
**Audited HEAD:** 341fa75d00582cb9799e6457be7bce8f84bf2ebb  
**PR:** https://github.com/furrysachin/Multi-Agent-System-Simple/pull/29 — open, base main. This audit does not merge it.  
**Scope:** Stage 1 only. No application source, behavior, tests, or dependencies changed.

## 1. Executive summary

The repository is a FastAPI + LangGraph travel research planner. It fans out specialist research, calls the configured FreeModel-compatible endpoint for synthesis, streams progress and text over SSE, and decorates the Markdown response with browser-side cards and a Leaflet map.

The current implementation is not yet the requested typed visual-report architecture:

1. The main report is still LLM-generated Markdown. static/app.js parses/decorates headings and inserts DOM cards. There is no travel_planner/report.py, no Pydantic TripReport contract, and no single typed report payload consumed by the frontend.
2. The budget node calls summarize_budget(items=[]). The arithmetic helper itself is deterministic and correctly withholds remaining balance when categories are missing, but actual provider costs are not converted into CostLine values and therefore are not included.
3. backend.py reads FREEMODEL_API_KEY, creates the model client, requires DATABASE_URL, opens a PostgreSQL connection, calls PostgresSaver.setup(), and compiles the graph at import time. This prevents importing the workflow independently of production environment/database setup.
4. Airport mapping silently chooses one airport for city names. The curated mapping maps Goa to GOI; GOX is not presented as an alternative. A literal three-letter GOA is also accepted as an IATA code by the generic code path, which is not the same as the city name Goa. The UI does not surface this ambiguity.
5. There is no authentication/authorization, rate limiting, explicit origin/CSRF policy, or server-side ownership binding for the client-supplied thread_id. SSE disconnect handling is not explicit. The app uses one module-global psycopg connection rather than a managed pool.
6. The Docker image runs as root. Some CDN scripts are unpinned and do not have integrity attributes.
7. The UI already has hotel/place/transport cards, a Leaflet map, budget card, day-card decoration and print action, but these are not driven by a typed report schema. Per-item provenance/status is not consistently normalized.

Positive findings: the configured LLM endpoint defaults to FreeModel and deepseek-v4.1-flash-1017; the writer adapter uses that configured endpoint rather than an OpenAI-hosted endpoint. Money calculations live in Python. Inclusive date arithmetic is implemented: 5 Jan through 10 Jan is 6 calendar days and 5 nights. Provider adapters are best-effort and most have explicit unavailable/not-configured outcomes. The current GitHub Actions run on the audited HEAD passed all configured CI steps and reports 115 passing tests.

## 2. Repository tree

Snapshot contains 71 Git tree entries, including directories.

    .
    ├── .dockerignore
    ├── .env.example
    ├── .github/workflows/tests.yml
    ├── .gitignore
    ├── Dockerfile
    ├── README.md
    ├── app.py
    ├── backend.py
    ├── booking/ (PROVIDER_SETUP.md, README.md, __init__.py, contracts.py, service.py)
    ├── docs/ (PRODUCTION_STATUS.md, STREAMING_AND_DOCKER.md, TRAVEL_REPORT_VALIDATION.md)
    ├── evals/ (__init__.py, datasets/travel_golden.jsonl, metrics.py, run_evaluation.py, tests/)
    ├── mcp_clientTest.py
    ├── mcp_server.py
    ├── requirements-dev.txt
    ├── requirements-prod-additions.txt
    ├── requirements.txt
    ├── static/ (app.css, app.js)
    ├── templates/index.html
    ├── test.py
    ├── tests/ (conftest.py and 11 test modules)
    ├── tools/ (__init__.py, flight_tool.py, tavily_tool.py)
    └── travel_planner/ (__init__.py, agent_runtime.py, budget.py, busplease.py, date_parser.py, observability.py, providers.py, providers.py.tmp, quality.py, research.py, schemas.py, writer.py)

## 3. File-by-file responsibility and inspection level

Inspection labels are conservative:
- Read-in-full: complete file content was fetched and reviewed.
- Outline-only: file was fetched and its structure/critical sections were inspected, but not every line was reviewed in detail.

| File | Responsibility / key functions or contents | Current status | Inspection |
|---|---|---|---|
| .dockerignore | Excludes local env, venv, caches, logs and Git data from Docker context. | Useful; Dockerfile itself is excluded from context but remains the build definition. | Read-in-full |
| .env.example | Documents FreeModel, Tavily, AviationStack, Amadeus TEST, OpenTripMap, API.SH, DB and tracing configuration. | No live secrets observed; sample DB URL uses local development credentials. | Read-in-full |
| .github/workflows/tests.yml | CI: Python 3.11, install deps, compileall, Node syntax, Docker build, pytest. | No browser/DOM test; no lint/type-check job. | Read-in-full |
| .gitignore | Ignores local env, venv, Python cache and logs. | Basic coverage; add test/build/browser artifacts if introduced. | Read-in-full |
| Dockerfile | Python 3.11 slim image, installs requirements, copies app, runs Uvicorn. | Runs as root; no healthcheck or non-root user. | Read-in-full |
| README.md | Product overview, workflow, providers, setup, limitations, tests and production notes. | Useful, but some branch/setup instructions need reconciliation with current branch. | Read-in-full |
| app.py | FastAPI app; ChatRequest, BusSearchRequest; home, health, bus search, chat and SSE routes. | Lazy-imports backend per request, but backend import still has global env/DB side effects. No auth/rate-limit/origin policy. | Read-in-full |
| backend.py | request_analyzer, specialist agents, budget_agent, final_agent, verification_agent, graph assembly, run_travel_agent, card normalizers, stream_travel_agent. | Oversized orchestration module; model/DB/checkpointer initialization at import; empty CostLine list; Markdown report contract. | Outline-only |
| booking/PROVIDER_SETUP.md | Booking.com Demand API access requirements and future adapter acceptance criteria. | Documentation only; partner access and adapter are not present. | Read-in-full |
| booking/README.md | Explains booking integration boundary and fail-closed requirements. | Accurate: this is not a live booking integration. | Read-in-full |
| booking/__init__.py | Package marker/docstring. | No behavior. | Read-in-full |
| booking/contracts.py | Booking exceptions, dataclasses and HotelBookingProvider protocol. | Provider-neutral contract only. | Read-in-full |
| booking/service.py | HotelBookingService: explicit confirmation, idempotency, offer recheck, book, retrieve verification, cancel. | Fail-closed without provider; not wired into planner UI. Keep product read-only. | Read-in-full |
| docs/PRODUCTION_STATUS.md | Records implemented domain work and production gaps. | Useful; update after implementation stages. | Read-in-full |
| docs/STREAMING_AND_DOCKER.md | Describes SSE behavior and local compile/JS/test/Docker commands. | Commands are appropriate; add disconnect/browser tests when implemented. | Read-in-full |
| docs/TRAVEL_REPORT_VALIDATION.md | Rules for inclusive dates, budgets, accommodation, transport, geography and evidence. | Useful domain rules; extend with typed report/status semantics. | Read-in-full |
| evals/__init__.py | Package marker. | No behavior. | Read-in-full |
| evals/datasets/travel_golden.jsonl | 25 travel prompts with intents, must-ask fields, expected facts and forbidden claims. | Dataset validation only; no end-to-end model quality benchmark. | Read-in-full |
| evals/metrics.py | Precision/recall/F1, reciprocal rank, context coverage and golden schema validation. | Deterministic utility metrics. | Read-in-full |
| evals/run_evaluation.py | Loads golden JSONL, validates rows and runs metric smoke test. | Does not call the agent or measure factuality/latency/cost. | Read-in-full |
| evals/tests/test_booking_service.py | Tests confirmation, idempotency, recheck/book/retrieve and no-provider behavior. | Good contract tests; booking code is not used by report. | Read-in-full |
| evals/tests/test_golden_dataset.py | Tests golden data schema and unique IDs. | Basic dataset validation. | Read-in-full |
| evals/tests/test_metrics.py | Tests retrieval metrics and golden validation. | Deterministic metric coverage. | Read-in-full |
| mcp_clientTest.py | Manual stdio MCP client that lists tools and calls flight search. | Manual smoke script; provider output is printed. | Read-in-full |
| mcp_server.py | Exposes flight and hotel web-research tools over stdio MCP. | Tool descriptions should distinguish flight status from fares and research from inventory. | Read-in-full |
| requirements-dev.txt | Includes production requirements plus pytest/httpx. | Duplicates some dependencies in base file. | Read-in-full |
| requirements-prod-additions.txt | Lists Pydantic and pytest additions. | Not referenced by Dockerfile or workflow; reconcile after dependency audit. | Read-in-full |
| requirements.txt | Runtime Python dependencies. | Mostly unpinned; includes pytest/httpx in runtime set; add constraints and separate dev deps. | Read-in-full |
| static/app.css | Application layout, report cards, responsive styling, print styles and visual theme. | Existing premium styling is substantial; print/PDF behavior not browser-verified. | Outline-only |
| static/app.js | Chat state, SSE parser, Markdown rendering, report decoration, transport/hotel/place/map/budget cards, print toolbar. | DOM decoration of Markdown, not typed report rendering. DOM hierarchy fix exists but is not browser-tested. | Outline-only |
| templates/index.html | Single-page chat shell, sidebar, suggestions, composer, Leaflet/Marked/DOMPurify CDN scripts. | Marked and DOMPurify URLs are not version-pinned and lack SRI; Leaflet is version-pinned with SRI. | Read-in-full |
| test.py | Interactive manual CLI wrapper calling run_travel_agent. | Imports backend directly and requires runtime secrets/database; not a unit test. | Read-in-full |
| tests/conftest.py | Adds repository root to Python import path. | Minimal pytest setup. | Read-in-full |
| tests/test_agent_runtime.py | Tests safe agent success, retries, timeout and fallback node. | Good bounded-worker unit coverage; not proof of real provider timeout behavior. | Read-in-full |
| tests/test_api_validation.py | Tests health and chat input validation. | Does not test backend initialization, auth, rate limits or SSE disconnect. | Read-in-full |
| tests/test_busplease.py | Tests BusPlease input validation, normalized results and provider errors. | Useful adapter tests; add network/timeout/session cases. | Read-in-full |
| tests/test_busplease_api.py | Tests BusPlease route and API validation. | Basic endpoint coverage. | Read-in-full |
| tests/test_eval_metrics.py | Tests retrieval metrics and golden dataset validator. | Deterministic metrics only. | Read-in-full |
| tests/test_flight_routes.py | Tests city/IATA resolution and route parsing. | Existing assertions include Goa→GOI and generic three-letter IATA acceptance; no airport ambiguity contract. | Outline-only |
| tests/test_free_providers.py | Tests optional provider configuration, train terminals and inclusive checkout. | Missing-key paths covered; success/failure/shape coverage incomplete. | Outline-only |
| tests/test_observability.py | Tests provider usage aggregation and token normalization. | Focused unit coverage. | Read-in-full |
| tests/test_travel_planner.py | Tests budget helpers, research, fallback, evidence and fixed report headings. | Fallback Markdown contract tested, not typed report serialization/rendering. | Outline-only |
| tests/test_trip_date_parser.py | Tests date/route parsing and flight route mismatch filtering. | Good parser regression coverage; no single typed request contract. | Outline-only |
| tests/test_writer.py | Tests FreeModel HTTP adapter, retry/failover, redaction and SSE chunks. | Useful isolated writer tests; graph remains coupled to import-time resources. | Outline-only |
| tools/__init__.py | Package marker. | No behavior. | Read-in-full |
| tools/flight_tool.py | AviationStack flight-status API; city/country/IATA parsing and flight formatting. | Status-only; static city airport mapping; Goa ambiguity is silently collapsed. | Read-in-full |
| tools/tavily_tool.py | Tavily web search formatter. | Research snippets only, not room inventory, menu availability or verified pricing. | Read-in-full |
| travel_planner/__init__.py | Package marker/docstring. | No behavior. | Read-in-full |
| travel_planner/agent_runtime.py | Bounded thread pool, retries, timeouts and safe LangGraph node wrapper. | Good resilience baseline; timed-out threads may continue in background and pool lifecycle is global. | Read-in-full |
| travel_planner/budget.py | planning_envelopes, summarize_budget; group/per-person normalization and missing-category logic. | Arithmetic is deterministic; actual provider costs are not wired in. | Read-in-full |
| travel_planner/busplease.py | Read-only Streamable HTTP MCP BusPlease adapter; input validation and result normalization. | Live bus listing adapter with explicit errors; validate source URLs/schema before report ingestion. | Read-in-full |
| travel_planner/date_parser.py | Natural-language date, route and duration extraction. | Inclusive-date handling is in backend; parser heuristics need broader ambiguous-language tests. | Read-in-full |
| travel_planner/observability.py | Provider call/credit aggregation and LLM token normalization. | Does not invent missing values; needs correlation IDs and safe structured logs. | Read-in-full |
| travel_planner/providers.py | Open-Meteo, OSRM, OpenTripMap, Amadeus TEST, API.SH flights/hotels/Google Maps/Indian Rail and parallel collector. | Many adapters in one module; status shapes/provenance inconsistent; hotel occupancy is estimated. | Outline-only |
| travel_planner/providers.py.tmp | Contains only the text temporary. | Stray temporary artifact; remove in cleanup after confirming no references. | Read-in-full |
| travel_planner/quality.py | Evidence/source helpers, writer error handling, Tavily parsing and deterministic Markdown fallback. | Fallback has 10 sections, but output is still Markdown; safe diagnostics are appended in fallback path. | Outline-only |
| travel_planner/research.py | ResearchTask templates for accommodation, transport, food and sightseeing. | Prompts request exact evidence, but Tavily snippets cannot guarantee inventory/availability. | Read-in-full |
| travel_planner/schemas.py | Pydantic TripRequest, ResearchSource, CostLine, BudgetSummary and AgentStatus. | Missing typed per-item report and section-level report schema. | Read-in-full |
| travel_planner/writer.py | FreeModel-compatible HTTP writer, SSE parsing, retries and model fallback. | Configurable endpoint; fallback list must remain within configured FreeModel service per project requirement. | Read-in-full |

## 4. Agent-to-code mapping

| Graph node / role | Implementation | Inputs | Output / notes |
|---|---|---|---|
| Request analysis | backend.request_analyzer | User text | Extracts route, dates, duration, travellers, budget; resolves airport codes and derives checkout date. |
| Flight status | backend.flight_agent → tools.flight_tool.search_flights | User text | AviationStack flight status only; never an airfare source. |
| Free provider research | backend.free_provider_agent → travel_planner.providers.collect_free_travel_context and busplease.search_buses | Parsed route/date/party | Best-effort fares, hotel offers, rail schedules, bus listings, weather, places and route. |
| Accommodation research | backend._research_agent("accommodation") → travel_planner.research + tools.tavily_tool.tavily_search | Destination, dates, guests | Web research only; not live room inventory. |
| Transport research | backend._research_agent("transport") | Origin/destination/dates | Web research for outbound and return; not guaranteed schedules/fare inventory. |
| Food research | backend._research_agent("food") | Destination | Restaurant/cafe web research; no reservation or live menu guarantee. |
| Sightseeing research | backend._research_agent("sightseeing") | Destination/dates | Attraction research; opening times/tickets need source evidence. |
| Budget | backend.budget_agent → travel_planner.budget.summarize_budget | Budget/travellers | Current bug: passes an empty cost list; only planning envelopes are meaningful. |
| Final writer | backend.final_agent → travel_planner.writer.invoke_freemodel_writer | Research + context + budget text | Produces Markdown using configured FreeModel endpoint. |
| Verification | backend.verification_agent → travel_planner.quality | Markdown answer + evidence text | Detects price strings not found in evidence; does not build a typed report. |
| Safe execution wrapper | travel_planner.agent_runtime.safe_agent_node | Agent worker/state | Bounded wait/retry; one failure should not cancel siblings. |

Graph topology: START → request_analyzer → parallel specialist nodes → final_agent → verification_agent → END.

## 5. Provider capability matrix

| Provider / adapter | Current capability | Evidence/status limitations |
|---|---|---|
| FreeModel | OpenAI-compatible chat completion endpoint via travel_planner/writer.py; default deepseek-v4.1-flash-1017. | Configured endpoint only. Do not add OpenAI-hosted or other paid LLM dependencies. |
| AviationStack | Flight status, schedule, aircraft, departure and arrival status fields. | Not fares, not seats, not booking. |
| API.SH Skyscanner Flights | Public displayed flight offers/fare results. | Prices and availability may change; preserve currency/cache/retrieval metadata and external seller link. |
| API.SH Skyscanner Hotels | Public hotel search/listings and displayed price fields. | Provider code estimates adults per room; exact room occupancy and taxes/full-stay total require verification. |
| API.SH Google Maps | Place/business search and route/distance matrix. | Use returned addresses, ratings, coordinates, photos and URLs only; do not infer open status. |
| API.SH Indian Railways | Station search and train schedule/indicative fare results; Goa terminal selection checks MAO/THVM/KRMI only when returned. | Not live seat inventory, PNR or booking. |
| BusPlease public MCP | Read-only bus departures, fares, seats-left where returned, operator and provider links; outbound and return searches. | Inventory/fare can change; recheck at provider. No booking/hold/payment. |
| Open-Meteo | Geocoding and up to 16 forecast days. | Forecast horizon only; outside horizon = unavailable. No climate-average substitution. |
| OSRM public demo | City-centre driving route geometry/distance/duration. | Driving estimate only; not public transport or guaranteed traffic ETA. |
| OpenTripMap | Optional POI discovery. | POIs do not prove opening hours, ticket prices or availability; free plan is non-commercial. |
| Amadeus TEST | Optional test flight/hotel offers. | Cached/limited test data; not production live inventory and not bookable. |
| Tavily | Attributed web search snippets for stay/transport/food/sightseeing. | Research only; never inventory or a verified quote. |
| Booking.com Demand API | No adapter found. booking/ contains protocol and fail-closed orchestration only. | Partner approval, credentials, adapter and tests absent. Not required for this read-only planner. |

Required normalized evidence statuses: live, cached, indicative, research, unavailable. Current code uses provider-specific strings (forecast, estimate, public_fare_results, schedule_results, not_configured, provider_error) and does not normalize all displayed entities. Provider, source URL and retrieval time are not guaranteed on every card.

## 6. Request-to-response flow

1. Browser creates an in-memory chat and sends POST /chat/stream with message and client-generated thread_id.
2. FastAPI validates ChatRequest, imports backend inside the stream generator, then iterates stream_travel_agent.
3. Backend initializes a LangGraph run using a module-global graph/checkpointer; emits analysis/research status events.
4. request_analyzer extracts city route, IATA, inclusive dates, duration, traveller count and budget.
5. Parallel graph nodes call flight status, free provider adapters and four Tavily research tasks; budget node currently computes from an empty list.
6. final_agent builds a large prompt and asks FreeModel to write the complete report in Markdown. On failure, build_research_fallback creates deterministic 10-heading Markdown.
7. verification_agent scans displayed prices against collected evidence and may append a warning.
8. Stream sends text tokens plus a final done event containing hotel cards, transport cards, place cards, map route, budget summary, agent statuses and metrics.
9. Browser parses SSE, renders Markdown, decorates headings into DOM cards, injects provider-backed hotel/place/transport cards, creates Leaflet map and budget card, and adds print toolbar.
10. Chat history exists only in browser memory; refresh loses it. Browser-provided thread ID is not bound to an authenticated user.

## 7. Verified defects and product-contract gaps

### P0 — required before claiming the requested report is implemented

- Typed report is absent. Add travel_planner/report.py with Pydantic report/section/item contracts. Python should assemble deterministic TripReport; LLM should generate prose fields only. Frontend should render the object, not infer structure from Markdown headings.
- Budget costs are not wired. budget_agent passes items=[]. Normalize provider data into CostLine with category, amount, currency, group/per-person scope, evidence type, provider and source URL. Keep planning envelopes separate. Do not calculate remaining budget unless every required category is complete and comparable.
- Backend import side effects. Move FreeModel client, database connection/pool, checkpointer setup and graph compilation into an explicit lazy factory/lifecycle. Tests must construct the graph with fake checkpointer and fake model/provider dependencies.
- Airport ambiguity. Ask/offer Goa airport alternatives (GOI Dabolim and GOX Mopa) or clearly label a selected default and allow user choice. Do not silently treat a three-letter string as a city. Validate IATA codes against city/airport identity.
- UI report contract. Enforce cover metadata and exact section order, with every section always rendered. Section 7 must be named exactly Interactive Map and Route. Every item must have normalized status, provider, source URL and retrieval timestamp or an explicit unavailable state. Include the exact no-booking statement in section 10.

### P1 — reliability, security and correctness

- Add authentication and per-user authorization before persisting or accepting thread_id; never trust client thread IDs as ownership proof.
- Define request origin/CORS/CSRF policy, rate limiting and request size limits.
- Handle client disconnect/cancellation in SSE and close provider/model/database resources safely.
- Replace module-global psycopg connection with a managed pool and app lifecycle cleanup.
- Redact credentials, authorization headers, query tokens and provider exception details in structured logs. Do not return internal diagnostics to the report.
- Run Docker as non-root; add healthcheck and least-privilege filesystem settings.
- Pin runtime/development dependencies; pin CDN versions and integrity hashes or self-host assets; add CSP.
- Add adapter contract tests for success normalization, malformed payloads, timeouts, rate limits, missing credentials and provider outage for every provider.
- Ensure hotel total-stay amounts only display when exact dates, occupancy, currency and taxes/fees support the total. Do not infer occupancy from a generic room count.
- Keep flight status separate from fares, rail schedules separate from seats, and road estimates separate from taxi/public transport prices.
- Add per-item provenance/status and exact source/retrieval time to cards, including explicit placeholders for unavailable photos, map pins, rates, schedules and forecasts.
- Weather must show only the forecast horizon; never display climate averages as a forecast.
- Add browser-level DOM hierarchy tests for the insertBefore regression and section order; JS syntax checking is not a DOM test.
- Add SSE tests for status/token/done/error sequences, disconnect behavior and secret redaction.

### P2 — product polish and operations

- Add true skeleton loaders and per-provider partial-failure states; one provider failure must not block other sections.
- Make photo gallery, day-wise itinerary photos, hotel photos and restaurant photos distinct and tied to matching provider entities; never reuse unrelated images.
- Add A4 print rules for all report cards, maps and tables; avoid splitting all cards and hide interactive controls.
- Add accessibility checks, keyboard navigation, heading order, contrast, alt text, reduced motion and responsive viewport tests.
- Add request correlation IDs, provider latency/error metrics, cache age, retry counts and trace-safe logs.
- Reconcile README/setup branch names and dependency documentation with current branch.
- Remove stray travel_planner/providers.py.tmp in a cleanup stage after confirming no references.

## 8. Tests required by the requested contract

| Area | Existing coverage | Add/extend |
|---|---|---|
| Request parsing | Date/route parsing tests; API basic validation | Typed request parsing, missing/ambiguous origin/destination, party/budget bounds, one-way vs return intent. |
| Inclusive dates | Existing date parser/backend fallback tests | 5–10 Jan = 6 days/5 nights, duration-only checkout, invalid/reversed dates, timezone boundary. |
| Airport mapping | Curated city/IATA tests | Goa GOI/GOX choice, GOA code vs Goa city, multi-airport cities, unknown airport and ambiguous city. |
| Provider adapters | Partial missing-key and BusPlease tests | Success/failure/timeout/malformed payload/429 for each provider; source URL and retrieval timestamp validation. |
| Budget math | Helper tests exist | Provider→CostLine conversion, group vs per-person, currencies, duplicate categories, missing categories, taxes and full-stay totals. |
| Report schema/order | Markdown fallback heading-order test exists | Pydantic validation, all 10 typed sections in exact order, serialization, unknown/unavailable data. |
| Missing photos/data | Some fallback text tests | No photo, broken photo URL, missing coordinates, missing hotel rate, unavailable weather, provider failure. |
| No fabrication | Unsupported-price and fallback tests | No invented URL/photo/rating/availability/forecast/price; no nightly rate as total; status/provenance assertions. |
| SSE | Writer SSE chunk unit test exists | FastAPI event sequence, final done payload, errors, disconnect/cancellation, no duplicate final text, secret redaction. |
| Security | Writer error redaction tests exist | Auth/ownership, thread ID tampering, origin policy, rate limiting, log redaction and prompt-injection boundaries. |
| DOM hierarchy | No jsdom/Playwright test found | jsdom or Playwright test for section insertion/wrapping and the reported insertBefore hierarchy exception. |
| Print/browser | No browser test found | Chromium/Playwright print-to-PDF, A4 page breaks, desktop/mobile layouts, failed-image fallback. |

## 9. Stage 1 verification

### Local execution limitation

No checkout of this repository is mounted in the execution container, so local PowerShell commands and local browser tests were not claimed. The following checks were verified from GitHub Actions on the exact audited HEAD instead.

### GitHub Actions

- Push run: https://github.com/furrysachin/Multi-Agent-System-Simple/actions/runs/50668525151 — completed, success.
- Pull-request run: https://github.com/furrysachin/Multi-Agent-System-Simple/actions/runs/50668520422 — completed, success.
- Both target HEAD 341fa75d00582cb9799e6457be7bce8f84bf2ebb.
- Workflow steps on push run: dependency install, Python compile, JavaScript syntax, Docker build and regression tests all completed successfully.
- Regression output from workflow log: 115 passed in 0.54s.
- Commands configured and successfully executed by CI:
  - python -m compileall -q .
  - node --check static/app.js
  - docker build --tag travel-assistant:ci .
  - pytest -q
- CI emitted a GitHub Actions warning that Node.js 20 is deprecated/being forced to Node.js 24 for the used actions. No CI step failed.
- No jsdom/Playwright/browser test exists in this workflow. The DOM hierarchy fix is therefore not browser-verified.

## 10. Stage 1 outcome

Audit complete; implementation has not started. This document is the only intended Stage 1 repository change. No application files, tests, provider integrations, branch base or PR merge state are changed by this stage.

Stage 2 should begin only after explicit approval. Recommended order:
1. Typed Pydantic TripReport schema + deterministic Python report assembler and tests.
2. Provider evidence normalization + real CostLine budget pipeline.
3. Lazy backend/model/database/checkpointer factory with fake dependencies for tests.
4. Airport ambiguity handling and request contract.
5. Frontend renderer consuming typed report, with unavailable/skeleton states and exact 10-section order.
6. Security, SSE cancellation, Docker hardening and browser tests.
