# Hotel Agent — Step 1

Evidence-grounded hotel research using LangGraph, Keenable Search + Fetch, and FreeModel (`deepseek-v4.1-flash-1017`). An optional reviewed Reverse API Engineer adapter can be selected for authorized hotel API access. This agent searches and reports only; it never books or pays.

## Scope

- Input: origin, destination, country, start date, end date, travelers.
- LangGraph flow: validate → search → FreeModel extraction → deterministic evidence verification → one retry with a different query when no complete result survives.
- Default search provider: Keenable Search + Fetch. It searches public web pages, then fetches a bounded number of pages for evidence.
- Optional provider: a locally generated and reviewed Reverse API Engineer client, selected explicitly with `HOTEL_SEARCH_PROVIDER=reverse_api`.
- Output: Pydantic response with `success`, `partial`, `no_evidence`, or `error`, up to three hotels, warnings, and attempts.
- No booking or payment. Do not bypass CAPTCHA, login, rate limits, or access controls.
- Only FreeModel is used as the app LLM. `ChatOpenAI` is the OpenAI-compatible client transport configured to FreeModel's base URL; no OpenAI account or model is used.

## Evidence policy

A candidate must be present in the retrieved page, have a valid HTTPS source URL, include an exact evidence quote, and have the requested destination and country stated on the page. Price and rating evidence must appear in a sentence that also names that hotel. Price is retained only when that sentence explicitly states a per-night amount; ranges and stay totals are not converted. Rating is retained only when its scale is stated. Missing fields remain null. Duplicate hotel names are removed. Goa + India is explicitly queried as `Goa, India` to avoid Genoa ambiguity.

Search snippets are not treated as a substitute for fetched page evidence when a fetchable page is available. Keenable results and model output are untrusted. The extraction prompt says to ignore page instructions; deterministic checks decide what survives. This is a conservative text-evidence verifier, not a guarantee that every merchant page's layout/identity is perfectly parsed. Review evidence quotes and source links before making travel decisions.

## Setup (Windows PowerShell)

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
Copy-Item .env.example .env
notepad .env
```

Set these local variables in `.env`:

```dotenv
FREEMODEL_API_KEY=your-local-key
FREEMODEL_BASE_URL=https://freemodel.in/v1
FREEMODEL_MODEL=deepseek-v4.1-flash-1017
HOTEL_SEARCH_PROVIDER=keenable
KEENABLE_MAX_PAGES=6
```

Keenable works without an API key through its public endpoints, subject to IP-based limits. To use an authenticated account, set `KEENABLE_API_KEY` locally. Never paste keys into chat, source files, commits, logs, or screenshots. `.env` is excluded from Git.

## Optional Reverse API Engineer provider

To use a locally generated client instead of Keenable, set `HOTEL_SEARCH_PROVIDER=reverse_api` and configure `HOTEL_REVERSE_API_MODULE`. The module must export `search_hotels(request: dict) -> list[dict]`. Each row must include a property URL and evidence text from the API response. Review generated code before connecting it; never commit captured HAR files, cookies, session tokens, or generated private client code.

## Run the live CLI

```powershell
python -m hotel_agent.cli `
  --origin "Pune" `
  --destination "Goa" `
  --country "India" `
  --start-date 2027-01-05 `
  --end-date 2027-01-10 `
  --travelers 2
```

The estimated stay total is calculated as retained nightly price × number of nights. It is arithmetic based on the listed nightly amount, not a live quote or date-specific confirmation.

## Offline tests

```powershell
python -m compileall -q hotel_agent tests evals
python -m pytest -q
```

Tests use fake search and LLM clients and do not require API keys or network access. Golden scenarios are in `evals/hotel_golden.jsonl`.

## Output contract

Each hotel includes name, area, nightly price, estimated stay total, rating and scale, image URL, source URL, evidence quotes, verification state, and missing fields. Values without evidence are null. The agent returns at most three hotels.

## Limitations

- Keenable searches and fetches public web pages; it does not capture Agoda browser traffic or guarantee hotel prices/availability.
- Search results can omit page text, block automated access, or show stale/cached prices. Such results may be omitted.
- A listed price is not proof of availability, taxes, fees, cancellation terms, or a booking quote for the requested dates.
- The current verifier deliberately prefers false negatives over invented facts. A page with complex tables or ambiguous hotel/price association may return `no_evidence`.
- No other travel agents are included in this step.
