# AI Travel SaaS — Product Specification

**Status:** Target product specification  
**Implementation status:** In progress; this document defines the intended end state and does not claim that every capability is already implemented.  
**Primary experience:** One natural-language trip request becomes a researched, verified, interactive travel plan.

## 1. Product objective

Build a web application where a traveller can write a request such as:

> Plan a 5-day trip from Pune to Goa for 2 people. Find transport, hotels, restaurants, sightseeing places and create a budget-friendly itinerary.

The application must understand the request, research independent travel categories concurrently, collect real provider evidence where configured, calculate a transparent budget, create a day-by-day itinerary, verify the result, and present everything in a clean travel dashboard.

The product is a travel research and planning SaaS. It must never imply that a ticket, room, table, or activity has been booked unless an authorized booking integration has completed and verified that transaction.

## 2. Product principles

1. **Evidence before confidence:** Every sourced price, schedule, rating, listing, and availability claim must retain its provider, source URL or reference, retrieval time, currency, and status when available.
2. **Honest uncertainty:** Missing, stale, cached, test, estimated, and live data must be visibly distinguished. Never fabricate a fare, hotel, opening time, rating, or URL.
3. **Parallel where independent; sequential where dependent:** Research agents run concurrently. Budget aggregation and itinerary writing wait for the evidence they depend on.
4. **Deterministic money math:** Python calculates totals. The LLM may explain and organize budget information but must not perform authoritative arithmetic.
5. **Graceful degradation:** A failed provider or agent must not erase successful results from other agents. Return partial results with clear status and retry guidance.
6. **User control:** The user can edit trip details, regenerate selected sections, compare options, and open the original provider source before acting.
7. **Privacy and security by default:** Secrets stay server-side; user trip data is isolated by account; logs must not expose credentials or unnecessary personal data.
8. **Honest product status:** Offline tests do not prove live provider access, live inventory, booking, or production-scale reliability.

## 3. Target user journey

1. The user opens the website and enters a trip request in natural language.
2. The request analyzer extracts origin, destination, travel dates, duration, travellers, currency, total budget, transport preferences, accommodation preferences, dietary needs, and other constraints. Unspecified fields remain explicitly unknown; the system asks only for essential missing information.
3. The user sees a live execution timeline showing analysis, parallel research agents, budget aggregation, itinerary writing, and verification.
4. The research agents independently gather evidence for transport, accommodation, restaurants/cafes, sightseeing, and destination context such as weather and local routing.
5. The budget engine normalizes supported numeric costs into a common currency and group/per-person basis. It reports missing categories and never invents a remaining balance.
6. The itinerary writer turns the evidence into a practical, geographically sensible, day-wise plan.
7. The verification stage checks source references, price claims, dates, route consistency, unsupported availability claims, budget arithmetic, and required sections.
8. The dashboard renders the report as interactive sections and cards. The user can open sources, view map pins, compare options, edit the request, and regenerate the plan.
9. The user can save and revisit trips when authenticated persistence is implemented.

## 4. Functional requirements

### 4.1 Natural-language trip intake

The request parser should support:
- Origin and destination city, airport, station, or region.
- Outbound and return dates; date ranges; duration in days/nights.
- Number of adults and children where the request states them.
- Total group budget and currency; per-person budgets where explicit.
- Preferred transport modes, departure-time constraints, and flexibility.
- Accommodation type, room count, stay area, and nightly/total budget.
- Food preferences, dietary restrictions, accessibility requirements, pace, interests, and must-see places.
- Follow-up turns that modify only the named trip detail while preserving the rest of the trip context.

Validation must reject impossible or malformed dates and unsafe input sizes. Ambiguous city names must be resolved using country/state context or clarified with the user rather than silently choosing a wrong location.

### 4.2 Specialist research agents

Each agent returns structured evidence, not just free-form prose.

| Agent | Responsibility | Minimum useful output |
|---|---|---|
| Request analyzer | Parse and normalize trip intent | Validated trip context, assumptions, missing fields |
| Flight research | Search supported flight schedules/fares | Provider, route, dates, fare/currency if returned, source, retrieval time, limitations |
| Ground transport | Search bus/train/road options | Mode, operator/provider, stations/stops, times, duration, fare, availability status, source |
| Accommodation | Find relevant properties and supported offers | Property name, area/address, dates, nightly/total price, rating if sourced, source, availability caveat |
| Food and cafes | Find relevant dining options | Name, category/cuisine, address, rating if sourced, hours only when returned, source |
| Sightseeing | Find attractions and activities | Name, location, description, opening/ticket details only when sourced, source |
| Destination context | Weather, geocoding, maps and routing | Provider, location, forecast/route data, retrieval time, method and limitations |
| Budget aggregator | Normalize and total evidence-backed costs | Cost lines, category coverage, group/per-person totals, missing categories, budget variance |
| Itinerary writer | Build the travel plan from validated evidence | Day-wise schedule, nearby-area grouping, transfers, meal suggestions, source-linked options |
| Verification agent | Audit the final plan | Warnings, unsupported claims, missing sections, consistency checks, final verified status |

Agents that do not need each other's output should run in parallel. The budget aggregator must run after relevant research has completed. The itinerary writer must run after research and budget aggregation. Verification must run after itinerary generation.

### 4.3 Real provider evidence

- Use configured and permitted provider integrations; keep provider adapters isolated from orchestration.
- Persist provider name, source URL/reference, retrieval timestamp, cache metadata, currency, and evidence status.
- Distinguish live provider results from public web research, cached results, test-environment results, estimates, and unavailable providers.
- Provider timeouts, quotas, authentication errors, and empty result sets must produce explicit statuses.
- Never label web snippets as confirmed inventory.
- Never treat a route estimate as a public-transport timetable.
- Never treat flight-status data as airfare or seat availability.
- Provider links must be validated before rendering as external links.
- Respect provider terms, attribution requirements, quotas, and commercial-use restrictions.

### 4.4 Budget engine

The budget engine must:
- Normalize cost lines into a selected reporting currency only when a trusted conversion rate and timestamp are available; otherwise keep currencies separate.
- Distinguish per-person, per-group, per-night, per-room, per-ticket, and unknown scopes.
- Multiply per-person costs by the traveller count exactly once.
- Multiply nightly accommodation rates by nights and rooms only when those inputs are explicit or clearly marked assumptions.
- Prevent duplicate cost lines from being counted twice.
- Show known subtotal, per-person equivalent, missing categories, and budget variance only when mathematically valid.
- Provide category coverage for outbound transport, return transport, stay, food, local transport, and activities.
- Separate provider quotes from user-entered spending caps and planning estimates.
- Never claim that an incomplete subtotal is the full trip cost.

### 4.5 Itinerary generation

The report should include:
1. Trip snapshot and assumptions.
2. Outbound and return transport comparison.
3. Budget breakdown and missing-cost warnings.
4. Hotel shortlist and stay-area guidance.
5. Day-by-day plan with morning, afternoon, and evening.
6. Restaurants/cafes linked to supported evidence.
7. Sightseeing and activity options.
8. Map and local transfer notes where coordinates/routing evidence exists.
9. Weather context where forecast coverage exists.
10. Provider sources, retrieval timestamps, caveats, and next actions.

Each day must respect the trip duration, arrival/departure constraints, opening-hour evidence when available, sensible geographic grouping, and realistic transfer buffers. If dates or hours are unknown, label them for user verification.

### 4.6 Verification and quality gates

The verifier must check:
- The itinerary duration matches the requested duration.
- Origin, destination, dates, and traveller count match the parsed request.
- Outbound and return journeys are addressed.
- Every displayed numeric price is supported by evidence or explicitly labelled as a planning estimate/user budget.
- Currency and price scope are not mixed.
- Budget arithmetic is reproducible and complete/incomplete status is correct.
- Provider availability is not overstated.
- Links use safe HTTP(S) destinations and are attributed.
- Required report sections exist.
- Failed agents/providers remain visible as partial-result warnings.

A failed verification check must be shown as a warning or block the affected claim; it must not be silently ignored.

## 5. Interactive dashboard requirements

The website should present a responsive SaaS workspace, not a plain chat transcript.

### Core layout
- Sidebar: brand, new trip, recent/saved trips, account/settings.
- Main workspace: trip request composer, execution timeline, report sections.
- Header: current trip title, trip status, actions such as edit/share/export when supported.

### Dashboard sections
- **Trip overview:** route, dates, travellers, nights, budget and assumptions.
- **Agent activity:** live per-agent status, duration, retries, source count, and readable failure reasons.
- **Transport:** outbound/return options with provider, time, fare, source and status.
- **Stays:** property cards with sourced image, area, price, rating, source and provider link where available.
- **Food:** restaurant/cafe cards with sourced details and links.
- **Explore:** sightseeing cards, categories, map pins and directions.
- **Itinerary:** day tabs or timeline with morning/afternoon/evening blocks.
- **Budget:** category totals, group/per-person comparison, budget cap, missing categories and evidence coverage.
- **Sources and verification:** provider attribution, retrieval timestamps, cache/test/live labels and warnings.

### Interaction and accessibility
- Mobile, tablet and desktop responsive layouts.
- Keyboard-operable controls, visible focus, semantic headings and accessible labels.
- Streaming progress must announce meaningful status updates without flooding screen readers.
- Empty, loading, partial, error, and success states for every major dashboard section.
- External links open safely with appropriate rel attributes.
- Maps must have a non-map list alternative.
- The user can copy/share/export only data that the backend actually provides.

## 6. Technical architecture and non-negotiable stack

| Layer | Required technology | Responsibility |
|---|---|---|
| Frontend | JavaScript, HTML, CSS | UI, dashboard rendering, SSE client, map and interactions |
| API | Python + FastAPI | Request validation, auth boundary, API endpoints, streaming |
| Orchestration | LangGraph | State, fan-out/fan-in, dependencies, retries, checkpoints |
| LLM integration | Configurable OpenAI-compatible provider | Request understanding and evidence-grounded synthesis |
| Provider adapters | Python | Flights, trains, buses, hotels, maps, weather, food and attractions |
| Data validation | Pydantic | Typed request, evidence, cost, itinerary and response contracts |
| Persistence | PostgreSQL | Users, trips, trip versions, provider evidence, audit metadata |
| Graph checkpointing | LangGraph Postgres checkpointer | Durable execution state and resumable conversations |
| Quality | pytest + deterministic evaluation fixtures | Regression, API, graph, provider-contract and budget tests |
| Delivery | Docker + GitHub Actions | Reproducible runtime and automated checks |

**Language boundary:** JavaScript is used only in the frontend. Python is used for backend APIs, agents, orchestration, providers, scripts, tests, and automation. Do not introduce a Node.js backend.

### Target LangGraph dependency graph

```text
START
  |
request_analyzer
  |
  +--> flight_agent -----------+
  +--> ground_transport_agent -+
  +--> accommodation_agent ----+
  +--> food_agent -------------+--> budget_aggregator
  +--> sightseeing_agent -----+          |
  +--> destination_context ---+          v
                                  itinerary_writer
                                         |
                                    verifier
                                         |
                                        END
```

The graph should use explicit typed state, reducers for parallel updates, bounded retries/timeouts, per-agent status, structured errors, checkpointing, and a deterministic fan-in barrier. Independent research is parallel; dependent aggregation is sequential.

## 7. Backend/API expectations

Expected API surface (exact routes may evolve without breaking documented contracts):
- `POST /api/trips` — create a trip from a natural-language request.
- `POST /api/trips/{trip_id}/plan` — start or regenerate a plan.
- `GET /api/trips/{trip_id}` — retrieve saved trip and latest result.
- `GET /api/trips/{trip_id}/events` — stream progress and final dashboard payload over SSE.
- `PATCH /api/trips/{trip_id}` — update explicit trip fields.
- `POST /api/trips/{trip_id}/sections/{section}/regenerate` — regenerate one supported section.
- `GET /health/live` — process liveness.
- `GET /health/ready` — readiness for required dependencies.
- Provider-specific search endpoints may remain available where they serve a clear UI use case.

Every endpoint must validate input, enforce ownership where authentication is enabled, apply request limits, return stable error contracts, and avoid leaking secrets or stack traces.

## 8. Persistence and SaaS foundations

Target data entities:
- User/account and authentication identity.
- Trip and trip version.
- Normalized trip preferences and assumptions.
- Agent execution and status records.
- Provider evidence and source metadata.
- Cost lines and budget summaries.
- Itinerary days and itinerary items.
- Verification results and audit events.

A user must only be able to read or modify trips they own. Thread/checkpoint identifiers are not authorization tokens. Retention, deletion, export, and privacy disclosures must be defined before broad public release.

## 9. Security, reliability and operations

Before public production deployment:
- Authentication and per-user authorization.
- Rate limiting by account/IP and provider-specific quota protection.
- CORS/origin policy, CSRF protection where cookie auth is used, secure headers, and request-size limits.
- Secret management through environment variables or a deployment secret store.
- SSRF-safe URL handling and external-link validation.
- HTML sanitization for rendered model output.
- Log redaction and privacy-conscious telemetry.
- Database connection pooling, migrations, backups, and recovery tests.
- Provider timeouts, bounded concurrency, retry budgets, circuit breaking or cooldowns, and graceful degradation.
- Readiness checks distinct from liveness.
- Structured logs, trace/correlation IDs, metrics, and error monitoring.
- Docker image build, dependency/security checks, test suite and deployment smoke tests in CI.
- Provider terms, rate limits, commercial permissions and attribution reviewed before monetization.

## 10. Testing and acceptance criteria

### Automated tests
- Request parsing: city disambiguation, dates, duration, traveller count, currency, budget and follow-up edits.
- Graph: independent branches actually fan out; fan-in waits for all required branches; downstream nodes do not run early.
- Failure isolation: one or multiple provider failures still produce a clearly marked partial plan.
- Budget: scopes, nights, rooms, currency mismatch, duplicates, missing categories and arithmetic.
- Verification: unsupported prices, invented availability, invalid URLs, date/duration mismatch and missing sections.
- API: validation, auth/ownership, stable errors, streaming event sequence and readiness.
- Frontend: safe Markdown rendering, empty/loading/error states, SSE disconnect/reconnect behavior and responsive interactions.
- Integration: mocked providers and model, plus opt-in live smoke tests that never run against paid providers by default.

### Release acceptance
A release is accepted only when:
1. The example Pune-to-Goa request parses correctly.
2. Independent research agents run concurrently and all agent outcomes are observable.
3. Provider evidence is traceable and its status is labelled correctly.
4. Budget aggregation runs after research and arithmetic is deterministic.
5. Itinerary writing runs after the budget/evidence fan-in.
6. Verification runs after writing and exposes unsupported claims.
7. The dashboard renders transport, stays, dining, sightseeing, itinerary, budget, maps and sources gracefully when some sections are unavailable.
8. CI passes compilation, frontend syntax, automated tests, and Docker build.
9. Security and deployment checks are completed before calling the product production-ready.

## 11. Delivery phases

### Phase 1 — Reliable core workflow
- Fix and test request parsing.
- Define structured provider evidence and cost contracts.
- Make the LangGraph dependency graph explicit and test real parallel fan-out/fan-in.
- Move budget aggregation after research and calculate only evidence-backed costs.
- Add structured verifier output and stable SSE event contracts.

### Phase 2 — Complete travel dashboard
- Build dashboard sections for all result categories.
- Improve streaming agent timeline and partial-result states.
- Render evidence-linked cards, map/list alternatives, itinerary timeline and budget visualization.
- Add edit/regenerate interactions.

### Phase 3 — SaaS persistence
- Add authentication and account-scoped trip ownership.
- Persist trips, versions, evidence and execution history.
- Add saved trips, deletion/export and privacy controls.

### Phase 4 — Production operations
- Add rate limiting, readiness checks, secure deployment configuration, structured telemetry and provider resilience.
- Add Docker build and CI security checks.
- Run staging smoke tests and load tests with mocked or approved provider quotas.
- Review provider commercial terms before public monetization.

## 12. Explicit non-goals until separately implemented

- Booking flights, trains, buses, hotels, restaurants or activities.
- Taking payment or storing payment-card details.
- Guaranteeing prices, seats, rooms, opening hours, or weather.
- Presenting cached/test provider data as live inventory.
- Claiming production readiness based only on offline unit tests.
- Replacing the Python backend or LangGraph with a JavaScript server.


## 13. Current implementation status (2026-12-18)

This status describes the repository branch, not a production deployment.

| Area | Implemented now | Still required |
|---|---|---|
| LangGraph orchestration | Parallel specialist fan-out; explicit research fan-in; budget → writer → verifier dependency; topology regression tests | Live integration test with all provider/model credentials; stronger retry/backoff and cancellation semantics |
| Budget | Deterministic group/per-person math; cheapest explicit BusPlease fare per direction; explicit total-stay hotel amount; currency normalization; missing-category safeguards | Normalize additional flight/train/hotel/food/local transport/activity quote schemas and test real provider payload fixtures |
| Dashboard | SSE status, budget cards, cost evidence links, agent statuses, hotel/place cards, map and saved-trip UI | Dedicated transport comparison, itinerary day tabs/edit/regenerate, map list alternative, accessibility and browser interaction tests |
| Accounts and saved trips | PostgreSQL user/trip tables; scrypt password hashes; expiring HMAC bearer sessions; user-scoped create/list/read/delete APIs | Staging DB integration test, rate limiting, password reset, email verification, account deletion/export, session revocation and retention policy |
| API security | Request validation, security headers, CSP, separate liveness/readiness checks | Distributed rate limiter, DB connection pooling, stronger log redaction, security scanning and abuse testing |
| Delivery | Non-root Docker image; Docker Compose PostgreSQL stack; CI compile, pytest, JS syntax, Compose validation and image build | Cloud hosting, managed DB/backups, deployment secrets, HTTPS, staging smoke/load tests and provider commercial approval |

The current CI pipeline has passed 91 automated tests and a Docker image build on the implementation branch. CI does not establish live provider correctness, successful staging database integration, external booking, or production readiness.
