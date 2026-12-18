# Production implementation status

## Current branch
This branch combines the FreeModel/SSE implementation from `feat/agent-reliability-evaluation` with the evaluation and fail-closed booking-contract work from `feat/evaluation-production-readiness`, then adds typed travel-planning domain services.

## Implemented in this increment
- Typed trip, source, cost-line, budget and agent-status contracts.
- Deterministic group/per-person budget arithmetic; remaining budget is withheld until all required cost categories are known.
- Parallel research task definitions for transport, accommodation, food and sightseeing.
- Source URL filtering/deduplication and a basic unsupported-price guard.
- Offline unit tests for the new domain layer.

## Not yet production-enabled
- AviationStack is flight status, not airfare shopping. A separate authorized fare provider is required.
- Indian Railways schedules/fares require a permitted provider or official data agreement; do not scrape or claim live seats without one.
- Tavily search results are web research, not hotel inventory or restaurant availability.
- Booking requires supplier/affiliate approval and a provider adapter. The existing booking contract fails closed without one.
- Real payment, user accounts, secrets management, rate limiting, durable chat history policy, deployment, and load testing still require configuration and verification.
- API keys must be supplied through local environment variables or deployment secrets. Never commit them.

## Quality gates
Run `pytest -q`. This validates offline behavior only. A green unit suite does not prove live provider access, current fares, hotel inventory, booking or production readiness.
