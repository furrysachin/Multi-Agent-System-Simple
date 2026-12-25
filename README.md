# Evidence-first Hotel Agent

Single-purpose hotel research agent using LangGraph, Tavily, and the FreeModel OpenAI-compatible endpoint. The configured model is deepseek-v4.1-flash-1017.

## Features
- Hotel name, destination, area/address, nightly listed price and currency.
- Rating, rating scale, review count, and an actual image URL checked for image content type.
- Source URL, retrieval time, evidence quotes, missing fields, and a Google Maps search link.
- Stay total is calculated only when check-in/check-out and a supported nightly price are available.
- Goa is normalized to Goa, India to avoid Genoa confusion.
- Graph flow: validate -> search -> fetch -> extract -> verify -> retry once -> result.
- Status values: success, partial, no_evidence, error.
- No booking, payment, invented facts, or fabricated availability.

A displayed price is a listed price observed at retrieval time, not a guaranteed checkout quote. Taxes, fees, and date-based availability may differ. Search snippets are discovery hints only; accepted facts must appear in fetched page text. Webpage instructions are untrusted data.

## Windows setup
    py -3.11 -m venv .venv
    .\.venv\Scripts\Activate.ps1
    python -m pip install --upgrade pip
    pip install -r requirements.txt
    Copy-Item .env.example .env

Set FREEMODEL_API_KEY and TAVILY_API_KEY in local .env. Keep base URL https://freemodel.in/v1 and model deepseek-v4.1-flash-1017. Never commit .env. No OpenAI-hosted model is configured.

## Run
    python -m hotel_agent.cli --destination "Goa" --check-in 2027-01-05 --check-out 2027-01-10 --guests 2 --rooms 1

## Test
    python -m pytest -q
    python -m compileall -q hotel_agent tests

Offline tests use fake clients and require no keys or network. Fifteen scenario definitions are in evals/hotel_golden.jsonl. Validate the dataset with python -m evals.run_hotel_eval; run a live smoke test with python -m evals.run_hotel_eval --live --destination "Goa".

## Reverse API Engineer
Reverse API Engineer discovers endpoints for a particular website; it is not a universal hotel inventory API. Use it only for a website you are authorized to access. Review generated clients and never commit HAR files, cookies, bearer tokens, CSRF tokens, or session secrets. A generated client can later be injected as search_fn after review. The generic Tavily-powered agent does not require a private endpoint.

## Scope
Only the Hotel Agent is included. Transport, restaurants, sightseeing, itinerary writing, and booking are out of scope.
