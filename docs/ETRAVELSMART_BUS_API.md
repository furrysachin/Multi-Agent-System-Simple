# eTravelSmart Bus API Setup

This integration uses the confidential eTravelSmart API documentation supplied for this project. Do not publish the full provider document or credentials in this repository.

## Access required from eTravelSmart

Request these details from `customersupport@etravelsmart.com`:

- API username/email and password.
- Production API base URL (the `localhost:8080` URLs in the document are examples, not public endpoints).
- Confirmation that the account is enabled for Stations, AvailableBuses and BusLayout.
- The public outbound IP address of the deployed backend to allowlist.
- HTTPS endpoint and any rate limits / refresh guidance.

Authentication is HTTP Digest Authentication. It is not an API key and must not be sent to the browser.

## Environment variables

Set these on the backend deployment:

```dotenv
ETRAVELSMART_API_BASE_URL=https://provider-host/etsAPI/api
ETRAVELSMART_USERNAME=your-api-username
ETRAVELSMART_PASSWORD=your-api-password
ETRAVELSMART_ALLOW_HTTP=false
```

Use the exact base URL supplied by ETS; the example host above is a placeholder. Never commit actual credentials.

## Implemented read-only endpoints

- `GET /api/bus/stations` — station list, cached for under 24 hours.
- `POST /api/bus/search` — available buses by source city, destination city and `YYYY-MM-DD` date.
- `POST /api/bus/layout` — seat layout and boarding/dropping points for a selected route.

Example search body:

```json
{
  "source_city": "Pune",
  "destination_city": "Mumbai",
  "journey_date": "2027-01-10"
}
```

Example seat-layout body:

```json
{
  "source_city": "Pune",
  "destination_city": "Mumbai",
  "journey_date": "2027-01-10",
  "inventory_type": 1,
  "route_schedule_id": "provider-returned-route-id"
}
```

The adapter uses city names for bus search, as stated in the ETS FAQ; station IDs are not sent. It URL-encodes query parameters through the HTTP client. Station results are cached to avoid repeatedly loading the complete list. ETS recommends refreshing station data daily around 03:00; schedule a backend refresh job at that time when a persistent scheduler is available.

## Deployment networking requirement

ETS only accepts requests from allowlisted IP addresses. A deployment platform with changing serverless egress IPs may not satisfy this requirement. Use a backend host with a static outbound IP, or a provider-approved networking arrangement, and give that IP to ETS before testing. A frontend deployment's inbound domain/IP is not the backend's outbound IP.

## Booking operations deliberately disabled

The supplied docs also describe block-ticket, seat-booking, ticket lookup and cancellation endpoints. They are not exposed by this application. Booking and cancellation are irreversible financial actions and require a separate secure workflow, user confirmation, passenger-data handling, payment integration and production approval. This integration currently performs search and seat-layout reads only.

## Test

```bash
pytest -q tests/test_etravelsmart.py
```

These are offline tests; successful tests do not prove the ETS account, credentials, API host or IP allowlist are live.
