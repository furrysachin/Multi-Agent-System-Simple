# Booking.com Demand API provider setup

## Recommended supplier path for this project

The provider-neutral booking contract in this repository is designed to be implemented against Booking.com Demand API v3.3, subject to partner approval. Official documentation lists accommodation search, availability, supported booking creation, and post-booking capabilities. The fully in-app "search, look and book" flow is not automatically enabled for every account.

Official docs:
- Overview: https://developers.booking.com/demand/docs/getting-started/overview
- Prerequisites: https://developers.booking.com/demand/docs/getting-started/prerequisites
- Authentication: https://developers.booking.com/demand/docs/development-guide/authentication
- Accommodation booking tutorial: https://developers.booking.com/demand/docs/accommodations/v3.3/accommodation-tutorial
- Sandbox: https://developers.booking.com/demand/docs/getting-started/sandbox

## Access requirements

Before implementing live calls, the project owner must:
1. Become a Booking.com Managed Affiliate Partner and complete the required partner agreement.
2. Obtain Partner Centre access from the Booking.com account manager.
3. Generate an API token and obtain the `X-Affiliate-Id`.
4. Confirm that the account is approved for the accommodation "search, look and book" integration, not only redirect.
5. Use the sandbox first and complete supplier certification before any production credentials are enabled.

The official prerequisites explicitly require Managed Affiliate Partner registration, Partner Centre access after contract, API token, and affiliate ID. The booking tutorial also says in-app booking requires Booking.com approval and an appropriate partner agreement.

## Secret configuration

When credentials are issued, configure them in the deployment secret manager (or local untracked .env for development):
- `BOOKING_COM_API_TOKEN`
- `BOOKING_COM_AFFILIATE_ID`
- `BOOKING_COM_BASE_URL=https://demandapi-sandbox.booking.com/3.3`

Never paste tokens into chat, commit them, put them in frontend JavaScript, or log request headers. The production base URL must only be enabled after supplier approval and sandbox certification.

## Implementation status

This repository currently contains a provider contract and safe orchestration layer, not a Booking.com API adapter. The adapter is intentionally blocked until the owner has credentials and the account's allowed API capabilities are known. The sandbox can validate sample flows without real orders or charges; sandbox test data is not live inventory.

## Required adapter acceptance tests

- Authentication headers are sent only server-side over HTTPS.
- Accommodation search and availability return normalized offers.
- Offer price and availability are rechecked before creating an order.
- Order creation uses the exact documented preview/create workflow and supplier idempotency semantics.
- Order retrieval verifies a durable confirmed state.
- Cancellation uses the provider-supported cancellation flow and records the result.
- 401/403, rate limit, timeout, stale offer, duplicate request, and provider outage cases are handled safely.
