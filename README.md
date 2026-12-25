# Evidence-first Hotel Agent

Single-purpose hotel research agent using LangGraph, parallel source adapters, Tavily discovery, and the FreeModel-compatible endpoint (DeepSeek V4.1 Flash).

## End-to-end workflow

1. Validate destination, check-in/check-out, guests, rooms, currency, and optional total-stay budget.
2. Run every configured search adapter concurrently. Tavily is the default discovery source; approved supplier/API adapters can be added as local Python plugins.
3. Fetch discovered property pages concurrently. Search snippets are discovery hints only.
4. Extract hotel facts from each fetched page with FreeModel.
5. Verify every displayed fact against the exact fetched source page and preserve its source URL, evidence quote, provider name, and retrieval timestamp.
6. Calculate a stay estimate only when dates and a supported per-room/per-person nightly price basis are available.
7. When dates and a budget are supplied, exclude hotels whose verified estimate exceeds the budget and exclude offers whose total cannot be calculated. Sort matching hotels by estimated total, then rating.
8. Return structured hotel cards with photo, map link, source link, price basis, evidence, and missing fields.

## Provider integration contract

Set HOTEL_PROVIDER_MODULES to a comma-separated list of module:factory entries. Each factory must return an object with a unique name and a search(query) method. The method returns a list of dictionaries containing at least a canonical http(s) URL and optionally a title/provider. Example:

    HOTEL_PROVIDER_MODULES=my_agoda_adapter:build_provider,my_booking_adapter:build_provider

Keep adapters in local Python modules and credentials in .env. An adapter must use an official partner API or another access method explicitly authorized by the source. Do not reverse-engineer private endpoints, scrape prohibited pages, bypass login/CAPTCHA/bot controls, or use unlicensed data. Agoda and Booking.com partner access is gated; their APIs cannot be safely guessed. Until a provider is approved and configured, it is reported as unavailable rather than simulated.

Provider plugins currently follow the search-document contract. A provider that returns live structured room offers should normalize those offers into source documents/pages with explicit source evidence before adding them to cards. Do not treat a listing-page starting price as date-specific availability.

## Price and budget semantics

- budget is a maximum total-stay amount, not a nightly budget.
- per-room-per-night estimate = nightly rate × nights × rooms.
- per-person-per-night estimate = nightly rate × nights × guests.
- Unknown price basis or missing dates means the total cannot be calculated; the agent will not claim the hotel is within budget.
- The current estimate is not a guaranteed checkout price. Taxes, fees, occupancy restrictions, and final availability must be rechecked on the provider before booking.
- No booking or payment is performed.

## Windows setup

    py -3.11 -m venv .venv
    .\.venv\Scripts\Activate.ps1
    python -m pip install --upgrade pip
    pip install -r requirements.txt
    Copy-Item .env.example .env

Set FREEMODEL_API_KEY and TAVILY_API_KEY in local .env. Keep base URL https://freemodel.in/v1 and model deepseek-v4.1-flash-1017. Keep all partner credentials local. Never commit .env.

## Run

    python -m hotel_agent.cli --destination "Goa" --check-in 2027-01-05 --check-out 2027-01-10 --guests 2 --rooms 1 --budget 25000

## Test

    python -m pytest -q
    python -m compileall -q hotel_agent tests
    python -m evals.run_hotel_eval

Offline tests use fake providers and require no keys or network. Fifteen scenario definitions are in evals/hotel_golden.jsonl.

## Current source status

Tavily discovery is the default configured source. Agoda, Booking.com, MakeMyTrip, EaseMyTrip, and other supplier adapters are not active until their approved API access, documentation, and credentials are available. The plugin registry is the integration point; it does not fabricate or silently substitute data.
