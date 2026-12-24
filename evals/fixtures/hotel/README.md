# Hotel / Stay Agent evaluation fixtures

This directory stores **live, recorded Tavily-backed** accommodation search/page
cassettes. Do not hand-write or fabricate source-page content and label it live.

## Record a real cassette

Configure `TAVILY_API_KEY` and `FREEMODEL_API_KEY` in the local environment, then run:

```powershell
python -m evals.run_hotel_eval --record-live --case goa_2p_5n
```

The recorder only writes a cassette when at least one successful Tavily search result
is present in the provider diagnostics. Each JSON file stores the golden request,
retrieved source-page text, accepted/rejected StayOption records, provider diagnostics,
and the agent counters. Public page text is preserved for reproducible offline review.

Record additional golden cases by changing `--case` to a case id in
`evals/golden/hotel_cases.jsonl`. Do not run all 25 against live providers in CI;
live searches are intentionally opt-in.

## Evaluate

```powershell
python -m evals.run_hotel_eval
python -m evals.run_hotel_eval --require-live-fixtures
```

The default evaluation always checks the 25 deterministic date/night golden cases and
reports fixture metrics when cassettes exist. The second command fails if no live
Tavily cassette has been recorded. Metrics are never fabricated when the fixture
directory is empty.
