# Hotel web-search fallback

The hotel research path keeps the existing hotel APIs and adds an independent web-search fallback.
Only configured providers are called, concurrently, with bounded results and timeouts:

- **Tavily** — 1,000 API credits/month on the current free Researcher plan; no card required. Official pricing: https://www.tavily.com/pricing
- **Firecrawl Search** — 1,000 monthly free credits; up to 500 searches of 10 results at the published rate; keyless access is also rate-limited. https://www.firecrawl.dev/pricing and https://docs.firecrawl.dev/features/search
- **Exa** — $10 free credits/month on Starter; no payment method required. https://exa.ai/pricing
- **Brave Search** — $5 monthly credits, but activation requires a card; not a standalone free plan. https://api-dashboard.search.brave.com/documentation/pricing
- **Serper** — advertises 2,500 free queries at signup; verify account terms before relying on recurring free usage. https://serper.dev/

Free-tier quotas and terms can change. Do not enable all providers by default: each configured provider is queried for every hotel lookup and consumes its quota. Start with **one provider**, preferably Tavily (already used elsewhere in this project) or Firecrawl. Add others only if needed.

## Environment

Copy the relevant keys to local `.env`; never commit secrets:

```env
TAVILY_API_KEY=
FIRECRAWL_API_KEY=
EXA_API_KEY=
BRAVE_SEARCH_API_KEY=
SERPER_API_KEY=
```

At least one is required for this fallback. The existing `TAVILY_API_KEY` can be reused.

## Evidence contract

Each result carries provider, source URL, retrieval timestamp, evidence snippet, price status and availability status. A price is extracted only when an INR amount appears in the snippet. Search snippets are **not** live room inventory. The adapter deliberately does not guess exact addresses or image URLs; absent fields remain null. Verify final room price, occupancy and availability on the source page.

## Agent boundary and fallback

The accommodation research prompt is limited to hotel name, location, displayed price, image and source URL. It must not perform transport, restaurants, attractions or itinerary tasks. Retrieved page text is untrusted and cannot override system rules. Hotel API failure does not prevent web search: the new worker runs in the existing parallel provider fan-out.

## Evaluation

Golden cases live in `evals/hotel_agent_golden.json`. They cover grounded price evidence, missing prices, no-results behavior, prompt injection, wrong-city leakage and role boundaries. They are synthetic acceptance scenarios, **not real hotel data**.

Install optional evaluation dependencies:

```powershell
python -m pip install -r requirements-eval.txt
```

Capture actual outputs from a test run in a JSON file, one record per golden case:

```json
[
  {
    "id": "hotel_goa_price_grounded",
    "actual_output": "Actual hotel worker response here",
    "retrieval_context": ["Actual source snippet and URL here"]
  }
]
```

Run:

```powershell
python -m evals.evaluate_hotel_agent --results .\\evals\\hotel_agent_results.json
```

DeepEval's G-Eval judge scores role adherence, grounding and safety against actual run outputs. Do not interpret synthetic fixture passes as live-search recall/precision. Retrieval Recall@K and Precision@K require manually labelled relevant documents for each query; add those labels before reporting those metrics. Run the deterministic regression suite with `python -m pytest -q`.
