# Agent evaluation

## Offline CI checks

Run:

\`\`\`powershell
python -m evals.run_evaluation
pytest -q
\`\`\`

The default evaluation validates the general travel golden set and the 34-case specialist golden set, then smoke-tests the retrieval metric functions. It does not call providers or the LLM.

## Live end-to-end evaluation

With the same .env and PostgreSQL configuration as the app:

\`\`\`powershell
python -m evals.run_evaluation --live --limit 5
python -m evals.run_evaluation --live --limit 30
\`\`\`

This runs actual planner calls and reports answer, evidence, status and latency per golden case. It consumes provider credits and FreeModel tokens. Start with a small limit.

To focus the selected cases on a domain label:

\`\`\`powershell
python -m evals.run_evaluation --live --agent transport_agent --limit 5
\`\`\`

The full planner graph still executes for each selected case; the label filters the golden examples, it does not isolate one graph node.

## Metrics

- precision_at_k, recall_at_k, f1_score, reciprocal_rank: retriever ranking metrics.
- context_precision_proxy: lexical evidence overlap at answer-sentence level.
- context_recall: expected evidence-fact coverage.
- answer_correctness_proxy: required-fact recall penalized by forbidden-claim matches.
- toxicity_heuristic: a small high-risk phrase screen.

The generator metrics are deterministic proxies. They are useful for regressions and CI, but they are **not** semantic RAGAS/DeepEval scores and the toxicity screen is **not** a trained toxicity classifier. Do not use them as a substitute for human review or a semantic LLM judge. The live mode records real planner outputs; the current lexical metrics still need a stronger semantic judge before quality thresholds are treated as production gates.

## Agent boundaries

Each graph specialist owns one domain: flights/fares, accommodation, rail/bus transport, food, sightseeing, weather, or route estimates. They return only their domain result plus a disjoint provider-context fragment. LangGraph merges those fragments before budget aggregation. The budget, final writer and verification stages are downstream-only and do not run as parallel research workers.
