# Hotel agent evaluation quick start

1. Pull this branch and add at least one web-search key to your local `.env`.
2. Start the app and submit a hotel-search request.
3. Capture the actual hotel agent output and its source snippets in the results JSON format documented in `HOTEL_WEB_SEARCH_EVALUATION.md`.
4. Run `python -m evals.evaluate_hotel_agent --results evals/hotel_agent_results.json`.
5. Run `python -m pytest -q` and inspect each provider status.

Never commit API keys or generated result files containing private data. Do not report a DeepEval score unless the evaluator completed against actual outputs. Search snippets are not live room availability.
