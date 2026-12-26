# Hotel Agent — Step 1

Evidence-grounded hotel research using LangGraph, Keenable Search + Fetch, and FreeModel (`glm-5.3-flash`). Keenable is the only supported hotel search provider. SerpApi Google Hotels was reviewed but is not integrated; no optional date-price provider is active. This agent searches and reports only; it never books or pays.

## Scope

- Input: origin, destination, country, start date, end date, travelers.
- LangGraph flow: validate → plan 2–3 short queries → search → parallel fetch (max 6) → filter → per-page FreeModel extraction → code-only verification → merge/rank → one retry only when no hotel or no price survives.
- Search provider: Keenable Search + Fetch only.
- Output: Pydantic response with `success`, `partial`, `no_evidence`, or `error`, up to three hotels, warnings, and attempts.
- No booking or payment. Do not bypass CAPTCHA, login, rate limits, or access controls.
- FreeModel is the LLM provider. `ChatOpenAI` is only the OpenAI-compatible client transport pointed at FreeModel; no OpenAI account or model is used.

## Evidence policy

A candidate must appear in retrieved page text, have a valid HTTPS source URL, and be supported by exact page evidence. A known locality in the requested destination can establish the location even when the country word is absent; explicit evidence for another country is rejected. Price and rating evidence must be tied to the property in the same sentence, unless a single-property page heading identifies it. Single amounts explicitly per night become `nightly_price`; ranges and stay totals are rejected. `from`/`starting` amounts are retained separately as `starting_price`, never as nightly rates. Rating values are parsed together with their scale. Currency is derived from page evidence (`₹`, `Rs`, `INR` → `INR`). Missing fields remain null, and duplicate hotel names are removed.

## Setup (Windows PowerShell)

```powershell
python -m venv .venv
.\.venv\Scripts\\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
Copy-Item .env.example .env
notepad .env
```

Set `FREEMODEL_API_KEY` in `.env`. Keenable public endpoints may work without a key subject to IP limits; set `KEENABLE_API_KEY` locally for authenticated use. Never commit `.env` or paste credentials into chat.

## Run

```powershell
python -m hotel_agent.cli `
  --origin "Pune" `
  --destination "Goa" `
  --country "India" `
  --start-date 2027-01-05 `
  --end-date 2027-01-10 `
  --travelers 2
```

Estimated stay total = nightly price × nights × rooms, where rooms = ceil(travelers / 2). This is an explicit two-guests-per-room assumption, not a live quote or date-specific confirmation. Starting prices are displayed separately and are not used in the stay-total calculation.

## Offline tests

```powershell
python -m compileall -q hotel_agent tests evals
python -m pytest -q
```

Tests use fake search and LLM clients and do not require API keys or network access. `evals/hotel_golden.jsonl` contains executable page/model/expected-result cases (25+). Run `python -m pytest -q` to execute every case through the deterministic verifier. `python -m evals.live_check` runs live smoke checks for Goa, Jaipur, and Manali and reports counts, elapsed time, and safe error messages.

## Live smoke check

```powershell
python -m evals.live_check
```

The optional `KEENABLE_API_KEY` enables authenticated Keenable access. Without it, the SDK may use the shared public tier and its lower rate limits. The agent does not print API keys.

## Limitations

Keenable search results and listed prices do not prove availability, taxes, fees, cancellation terms, or a booking quote for the requested dates. Pages may be blocked, stale, or incomplete. The verifier prefers false negatives over invented facts. Review evidence quotes and source links before making travel decisions.
