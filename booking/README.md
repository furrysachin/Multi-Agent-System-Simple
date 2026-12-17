# Hotel booking integration boundary

This module is an integration contract, not a live supplier adapter. The current app's Tavily hotel search remains discovery-only.

## Required provider work

Implement `HotelBookingProvider` using a supplier account that explicitly permits API hotel search and transactional bookings in the target market. The adapter must implement search, offer recheck, booking, booking retrieval, and cancellation using the supplier's official API and documented authentication.

## Safety guarantees in the orchestration layer

- Booking is rejected unless `user_confirmed=True`.
- An idempotency key is mandatory to protect against duplicate submissions.
- The offer is rechecked immediately before booking.
- A booking is returned as successful only after a follow-up provider retrieval reports a confirmed/booked status.
- No provider configured means a clear `ProviderNotConfigured` error; no fake booking is generated.

## Still required before production

1. Choose and obtain access to a hotel supplier with booking API rights and sandbox credentials.
2. Implement provider-specific authentication, request/response mapping, timeout/retry policy, and contract tests.
3. Persist idempotency keys and provider booking references in a database with unique constraints.
4. Add authenticated ownership checks for offers/bookings and never trust a client-supplied user or thread ID.
5. Use hosted/tokenized checkout; never accept or store raw card details in this app.
6. Verify cancellation eligibility, fees, refund state, and provider reconciliation.
7. Complete security review, load tests, monitoring, and operational runbooks.

Do not connect this layer to public web-search snippets or scrape booking sites as a substitute for a contracted API.
