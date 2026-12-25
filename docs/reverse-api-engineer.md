# Agoda integration: authorization-first approach

## Important platform restriction

Agoda's Terms of Use prohibit automated scraping, extraction, monitoring, and automated-assistant access to Agoda content without Agoda's prior express written permission. They also prohibit reverse-engineering its platform software. Therefore, do **not** run Reverse API Engineer, Playwright, browser automation, HAR capture, or a scraper against Agoda unless Agoda has explicitly authorized that activity in writing. Do not attempt to bypass bot checks, CAPTCHA, login controls, rate limits, or other access restrictions.

Official terms: https://www.agoda.com/info/termsofuse.html

## Supported route for real Agoda inventory

Use Agoda's official Agoda Demand API partner program. Agoda's developer onboarding documentation describes the process:

1. Choose the appropriate partner model (for a hotel-comparison/search product, review the Online Affiliates / MSE model).
2. Contact Agoda's partner/account team and complete onboarding.
3. Receive partner credentials and the current API specification for the approved environment.
4. Complete Agoda's certification process before production access.
5. Use the official Search API for available room rates and availability; use the official Content API for property content. Rates and availability are dynamic and must be treated as retrieved-time quotes, not guaranteed booking prices.

Official developer onboarding: https://developer.pps.agoda.com/docs/getting-started

## Hotel Agent integration contract

The Hotel Agent currently accepts a Python search function through `HotelAgent(search_fn=...)`. Once Agoda has supplied approved API access and its current endpoint/schema documentation, implement a dedicated Python adapter that:

- sends destination/property identifiers, check-in, check-out, guest and room counts, and requested currency using Agoda's documented schema;
- uses credentials from environment variables only (never hard-code or commit credentials);
- maps only fields actually returned by the approved API into hotel name, property URL, location, images, displayed price, currency, rating/review data, and retrieval timestamp;
- preserves the API response/source metadata needed for auditing and price verification;
- handles pagination, timeouts, rate limits, unavailable inventory, and API errors without fabricating results;
- has offline fixture tests and an opt-in live smoke test.

Do not guess Agoda endpoints, headers, request signatures, city IDs, or response fields. Do not substitute third-party scraper APIs for Agoda's approved API without checking their licensing and data rights.

## Current integration status

The app still uses Tavily for generic public-web discovery. **No Agoda live API client is connected yet.** A real integration cannot be completed or truthfully tested until Agoda approves the partnership and supplies the API credentials and current specification. Keep credentials in the local `.env` or a secret manager; never paste them into chat or commit them to Git.

## Reverse API Engineer

Reverse API Engineer is a browser-traffic capture and typed-client generator. It may be used only on a site and workflow for which the user has explicit authorization. Do not use it to reverse-engineer Agoda's consumer platform without Agoda's prior express written permission.
