# Hotel Agent — Step 1

Evidence-grounded hotel research using LangGraph, Keenable Search + Fetch, and FreeModel (`glm-5.3-flash`). Keenable is the only supported hotel search provider. This agent searches and reports only; it never books or pays.

## Scope

- Input: origin, destination, country, start date, end date, travelers.
- LangGraph flow: validate → plan 2–3 short queries → search → parallel fetch (max 6) → filter → per-page FreeModel extraction → code-only verification → merge/rank → one retry only when no hotel or no price survives.
- Search provider: Keenable Search + Fetch only.
- Output: Pydantic response with `success`, `partial`, `no_evidence`, or `error`, up to three hotels, warnings, and attempts.
- No booking or payment. Do not bypass CAPTCHA, login, rate limits, or access controls.
- FreeModel is the LLM provider. `ChatOpenAI` is only the OpenAI-compatible client transport pointed at FreeModel; no OpenAI account or model is used.

## Evidence policy

A candidate must appear in retrieved page text, have a valid HTTPS source URL, include an exact evidence quote, and have the requested destination and country stated on the page. Price and rating evidence must appear in a sentence that also names that hotel. Price is retained only when the sentence explicitly states a per-night amount; ranges and stay totals are not converted. Rating is retained only when its scale is stated. Missing fields remain null. Duplicate hotel names are removed. Goa + India is queried as `Goa, India` to avoid Genoa ambiguity.

## Setup (Windows PowerShell)

```powershell
python -m venv .venv
.\\.venv\\Scripts\\Activate.ps1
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

Estimated stay total = nightly price × nights × rooms, where rooms = ceil(travelers / 2). This is an explicit two-guests-per-room assumption, not a live quote or date-specific confirmation.

## Offline tests

```powershell
python -m compileall -q hotel_agent tests evals
python -m pytest -q
```

Tests use fake search and LLM clients and do not require API keys or network access. `evals/hotel_golden.jsonl` contains executable page/model/expected-result cases (25+). Run `python -m pytest -q` to execute every case through the deterministic verifier. `python -m evals.live_check` runs live smoke checks for Goa, Jaipur, and Manali and reports counts, elapsed time, and safe error messages.

## Live smoke check\n\n```powershell\npython -m evals.live_check\n```\n\nThe optional `KEENABLE_API_KEY` enables authenticated Keenable access. Without it, the SDK may use the shared public tier and its lower rate limits. The agent does not print API keys.\n\n## Limitations

Keenable search results and listed prices do not prove availability, taxes, fees, cancellation terms, or a booking quote for the requested dates. Pages may be blocked, stale, or incomplete. The verifier prefers false negatives over invented facts. Review evidence quotes and source links before making travel decisions.
