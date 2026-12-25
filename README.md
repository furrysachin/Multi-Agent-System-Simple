# Hotel Agent — Step 1

Evidence-grounded hotel research using LangGraph, Tavily Search, and FreeModel (`deepseek-v4.1-flash-1017`). This agent searches and reports only; it never books or pays.

## Scope

- Input: origin, destination, country, start date, end date, travelers.
- LangGraph flow: validate → Tavily search → FreeModel extraction → deterministic evidence verification → one retry with a different query when no candidate survives.
- Output: Pydantic response with `success`, `partial`, `no_evidence`, or `error`, up to three hotels, warnings, and attempts.
- No OTA/private API scraping, no booking, no payment, and no claims that a listed rate is available for the requested dates.
- Only FreeModel is used as the app LLM. `ChatOpenAI` is the OpenAI-compatible client transport configured to FreeModel's base URL; no OpenAI account or model is used.

## Evidence policy

A candidate must be present in the retrieved page, have a valid HTTPS source URL, include an exact evidence quote, and have the requested destination and country stated on the page. Price and rating evidence must appear in a sentence that also names that hotel. Price is retained only when that sentence explicitly states a per-night amount; ranges and stay totals are not converted. Rating is retained only when its scale is stated. Missing fields remain null. Duplicate hotel names are removed. Goa + India is explicitly queried as `Goa, India` to avoid Genoa ambiguity.

Tavily snippets/raw page content and model output are untrusted. The extraction prompt says to ignore page instructions; deterministic checks decide what survives. This is a conservative text-evidence verifier, not a guarantee that every merchant page's layout/identity is perfectly parsed. Review evidence quotes and source links before making travel decisions.

## Setup (Windows PowerShell)

The cleanup phase has already been performed on GitHub: `feat/premium-travel-report-ui` is empty except for `.gitkeep`, and `rebuild/hotel-agent` was created from that clean state. The original feature-branch contents are preserved at `archive/pre-clean-20261225/feat--premium-travel-report-ui`. The current `rebuild/hotel-agent` branch contains only this new hotel-agent implementation.

For a fresh local checkout of the current state:

```powershell
git clone https://github.com/furrysachin/Multi-Agent-System-Simple.git
Set-Location .\Multi-Agent-System-Simple

# Stop if there are uncommitted changes
if ((git status --porcelain).Length -gt 0) {
    throw "Working tree is not clean. Commit or safely stash changes first."
}

git fetch origin

# Create a dated backup from the requested feature branch
git switch feat/premium-travel-report-ui
git pull --ff-only origin feat/premium-travel-report-ui
$backup = "backup/hotel-agent-before-rebuild-$(Get-Date -Format yyyyMMdd-HHmmss)"
git switch -c $backup
git push -u origin $backup

# Switch to the already-created clean-start hotel branch
git switch --track origin/rebuild/hotel-agent
```

Do not run `git rm` now: the old tracked files were already removed from the hotel branch before these new hotel-agent files were added. The commands above do not touch `main`, delete branches, force-push, or remove `.env`.

## Install and configure

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
Copy-Item .env.example .env
notepad .env
```

Set `FREEMODEL_API_KEY` and `TAVILY_API_KEY` locally in `.env`. Never paste keys into chat, source files, commits, logs, or screenshots. `.env` is not included in the repository.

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

- Search results can omit page text, block automated access, or show stale/cached prices. Such results may be omitted.
- A listed price is not proof of availability, taxes, fees, cancellation terms, or a booking quote for the requested dates.
- The current verifier deliberately prefers false negatives over invented facts. A page with complex tables or ambiguous hotel/price association may return `no_evidence`.
- No other travel agents are included in this step.
