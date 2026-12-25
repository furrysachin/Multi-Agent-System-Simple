# Hotel-source integration and Reverse API Engineer policy

## Goal

The Hotel Agent compares only sources whose data access and display rights permit the intended use. Reverse API Engineer (RAE) is not a universal OTA API. It captures browser network traffic and can generate a client, but it does not grant permission to use a website's private endpoints or content.

## Source-by-source access status

### Agoda

- Use the official Agoda Demand developer program for approved demand/search use.
- The Agoda Demand developer hub documents rate and availability search for an itinerary, occupancy, language, and user country.
- Partner credentials, environment configuration, current API documentation, and production approval must come from Agoda.
- Do not run RAE, browser automation, HAR capture, or scraping against Agoda unless Agoda has expressly authorized that activity in writing.
- Official docs: https://developer.agoda.com/demand/ and https://developer.agoda.com/demand/docs/environment-setup

### Booking.com

- The official Affiliate/Demand API is designed for partners to show and reserve Booking.com properties.
- Booking.com's published Demand API usage rules prohibit using Booking.com content for price comparison against two or more online booking platforms. Therefore, do not feed Booking.com API content into this cross-OTA price-comparison workflow unless Booking.com gives explicit written permission that changes that restriction.
- Booking.com Connectivity APIs are a different product for property/channel-manager management, not a general hotel-shopping search API. The connectivity portal currently says it is pausing onboarding of new connectivity providers.
- Official docs: https://legacy.developers.booking.com/landing/ and https://legacy.developers.booking.com/api/commercial/index.html?page_url=permitted-use
- Connectivity portal: https://connect.booking.com/

### EaseMyTrip

- EaseMyTrip's official agent page advertises partner APIs and white-label solutions; access is through its business/agent partnership route, not an anonymous public hotel-search endpoint.
- Request written approval for hotel search, price display, and cross-OTA comparison before implementing an adapter.
- Official partner page: https://www.easemytrip.com/agents/

### MakeMyTrip

- No public consumer hotel-search API specification has been verified for this project.
- Use only a documented partner agreement/API that explicitly grants hotel search and display rights. Do not infer a hotel-search endpoint from corporate myBiz or property/channel-manager integrations.
- Do not use RAE against private, authenticated, or access-controlled endpoints without written authorization.

### Other sources

A source can be added when it supplies a documented API or explicitly permits automated access and the intended display/comparison use. A third-party data API must also document its upstream data rights, permitted use, attribution, rate limits, and pricing. Do not assume that a scraper marketplace has rights to redistribute an OTA's data.

## RAE workflow for an approved source

1. Obtain written permission and the permitted-use scope from the source.
2. Use a test account and only the approved user journey.
3. Capture network traffic only for that authorized workflow.
4. Remove cookies, bearer tokens, CSRF values, personal data, and session identifiers from any exported artifact.
5. Review the generated Python client; document endpoints, parameters, pagination, rate limits, error codes, and data fields.
6. Implement a provider module with a build_provider() factory and the contract below.
7. Normalize source offers without changing the source's currency, room occupancy, dates, cancellation terms, taxes, or total-price meaning.
8. Add offline fixtures and tests. Run live smoke tests only against the approved environment.
9. Recheck current availability and total price at the supplier immediately before the user leaves to book.
10. Store credentials only in local .env or a secret manager. Never commit them or paste them into chat.

## Python adapter contract

Set HOTEL_PROVIDER_MODULES to a comma-separated list of module:factory entries. Each factory returns an object with a unique name and a search(query) method that returns source documents with canonical http(s) URLs. Example:

    HOTEL_PROVIDER_MODULES=my_approved_agoda:build_provider,my_approved_partner:build_provider

The provider registry runs all configured adapters concurrently, records per-provider diagnostics, de-duplicates URLs, and fetches the returned pages concurrently. Search snippets are discovery hints only; facts displayed on a hotel card must be verified against the fetched source page.

A supplier API that returns structured offers rather than page URLs needs a dedicated normalized-offer adapter and source-evidence tests. Do not fake a page URL or route structured offers through an unrelated hotel's page.

## Budget and ranking rules

- Budget means the maximum total stay cost, not a nightly price.
- For a per-room nightly rate: nightly price × nights × rooms.
- For a per-person nightly rate: nightly price × nights × guests.
- Unknown pricing basis, mismatched currency, missing dates, or unavailable total means budget fit is unverified. Such a result must not be marked within budget.
- Rank verified in-budget offers by total estimate, then rating. Display price basis and retrieval time.
- Clearly label estimates where taxes/fees are not confirmed. Never claim final checkout price or availability from a stale listing.

## Current implementation status

The branch contains a parallel provider registry, Tavily discovery adapter, local Python provider-plugin contract, concurrent page fetching, source attribution, evidence verification, total-stay budget filtering, and ranking.

No live Agoda, Booking.com, MakeMyTrip, or EaseMyTrip partner adapter is connected yet. The live provider list depends on approved access, the source's current API schema, and local credentials. The default Tavily adapter is a discovery source, not a booking inventory API. No hotel price is fabricated when a supplier adapter is unavailable.
