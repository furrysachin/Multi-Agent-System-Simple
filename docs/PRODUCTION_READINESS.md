# Production readiness: travel multi-agent

## Current booking capability — important limitation

The current application is a travel discovery assistant, not yet a transactional booking platform. Web search cannot confirm live hotel inventory, room rates, cancellation rules, or a reservation. The existing flight integration provides flight/status data, not bookable fare inventory. The app must never claim that a hotel or flight is booked without a confirmed provider transaction.

## Added in this branch

- Fresh offline evaluation package in evals/.
- Ten golden cases covering itinerary, flight, hotel, missing information, invalid route, fare honesty, prompt injection, out-of-domain requests, and booking intent.
- Precision@K, Recall@K, F1, reciprocal rank, and lexical context coverage.
- Pytest checks and a GitHub Actions workflow.

## Metric example

If a retriever returns [A, B, C] and human labels say [A, C, D] are relevant:
- Precision@3 = 2/3 = 0.667 (two returned results are relevant).
- Recall@3 = 2/3 = 0.667 (two of three relevant results were found).
- F1 = 2PR/(P+R) = 0.667.
- Reciprocal rank rewards relevant results near the top.

These metrics require human-labelled relevant IDs. Lexical context coverage is only a text-overlap proxy, not semantic faithfulness or hallucination detection.

## P0 — Real hotel booking

1. Select a supplier with approved hotel inventory and booking API access for the target market.
2. Implement search, availability recheck, room/rate selection, guest details, booking, retrieval, and cancellation adapters.
3. Revalidate inventory and total price immediately before checkout.
4. Display property, room, dates, guests, taxes, total price, and cancellation policy; require explicit user confirmation before payment.
5. Use hosted checkout or tokenized payment. Never store raw card numbers or CVVs.
6. Persist provider booking IDs and idempotency keys; handle duplicate requests, timeouts, refunds, cancellations, and reconciliation.
7. Show “confirmed” only after a durable provider confirmation and successful read-after-write verification.
8. Keep web search for discovery only, never as the booking engine.

## P0 — Security and identity

- Add OIDC/OAuth2 and validate signature, issuer, audience, expiry, and scopes.
- Bind threads and bookings to authenticated users server-side; never trust a client-supplied thread ID as authorization.
- Add cross-user denial tests, schema/request-size limits, abuse controls, and shared rate limiting.
- Store secrets in a managed secret store, rotate them, and redact tokens, PII, and credential-bearing URLs from logs.
- Treat retrieved pages as untrusted input; prompt injection must not override agent instructions or authorize tool calls.

## P1 — Quality and observability

- Add intent routing and slot filling; ask for origin, exact dates, and guest count rather than silently guessing.
- Validate LangGraph reducers before parallelizing agents.
- Add source URLs, retrieval timestamps, confidence/coverage, and explicit unavailable states.
- Expand reviewed golden data; evaluate intent accuracy, slot completeness, retrieval precision/recall, answer correctness, citation correctness, groundedness, and security behavior.
- Add OpenTelemetry traces for API, graph nodes, LLM, tools, and database checkpoint spans.
- Export p50/p95/p99 latency, throughput, errors, provider timeouts/retries, token usage, and cost.
- Add bounded timeouts, safe retries, circuit breakers, DB pooling, migrations, backups, and restore drills.
- Load-test at 1/5/10/20 concurrent users and report measured results only.

## P2 — Release controls

- Pin/audit dependencies, generate an SBOM, and scan vulnerabilities.
- Run containers as non-root; add health/readiness checks and resource limits.
- Add staging, rollback/migration plans, privacy/retention policy, alerts, and incident runbooks.
- Complete threat modelling, penetration testing, privacy review, and supplier terms review.

## Definition of done

- [ ] CI green on target commit.
- [ ] Unit, API, graph, security, and provider contract tests pass.
- [ ] Golden outputs reviewed with release thresholds.
- [ ] Cross-user thread isolation verified.
- [ ] Provider sandbox search → availability → booking → retrieval → cancellation succeeds.
- [ ] Payment/confirmation flow verified without card data exposure.
- [ ] Load test meets agreed SLO with measured p95/p99 and error rate.
- [ ] Tracing, dashboards, alerts, backup/restore, and runbooks verified.
- [ ] Security, privacy, dependency, and deployment reviews signed off.

## Run offline checks (PowerShell)

    python -m venv .venv
    .\.venv\Scripts\Activate.ps1
    pip install -r requirements-dev.txt
    pytest -q evals/tests --cov=evals --cov-report=term-missing
    python -m evals.run_evaluation

The included suite does not call live LLM, search, flight, database, or hotel-booking services. Green offline tests are not proof of production readiness.
