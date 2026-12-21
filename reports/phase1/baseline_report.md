# Phase 1 baseline audit (pre-change)

- Repository: `furrysachin/Multi-Agent-System-Simple`
- Branch: `feat/india-only-travel-ai-v2`
- Audited commit: `74df729eb51e8867bb618800f0d220e078257bd5`
- Source of baseline metrics: GitHub Actions artifact `india-travel-trained-artifacts` (artifact ID `17482139537`), generated 2026-12-21.
- Scope: source inspection of `travel_planner/dataset_engine.py`, `backend.py`, `travel_planner/date_parser.py`, `scripts/download_datasets.py`, `scripts/train_datasets.py`, manifest, workflow and existing dataset tests; inspection of all six model bundles and `training_report.json`.

## Baseline category counts and metrics

Counts below are the values emitted by the current cleaner. For trains, `input_rows` is already after the loader's fare de-duplication, so it is **not** the original raw CSV row count.

| Category | Cleaner input rows | Cleaned rows | Removed by cleaner | Missing price | Missing rating | Missing coordinates | Missing image | Missing booking link | Test rows | MAE (₹) | RMSE (₹) | WAPE |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Hotels | 6,683 | 4,000 | 0 | 4,000 (100%) | 1,584 (39.60%) | 3 (0.08%) | 4,000 (100%) | 0 (0%) | — | — | — | NOT TRAINABLE |
| Flights | 300,153 | 175,295 | 124,858 | 0 | 175,295 (100%) | 175,295 (100%) | 175,295 (100%) | 175,295 (100%) | 9,517 | 8,397.18 | 10,665.23 | 36.27% |
| Trains | 297,780* | 297,780 | 0 reported | 0 | 297,780 (100%) | 297,780 (100%) | 297,780 (100%) | 297,780 (100%) | 7,714 | 511.31 | 696.50 | 58.69% |
| Buses | 31,838 | 29,223 | 2,615 | 0 | 0 | 29,223 (100%) | 29,223 (100%) | 29,223 (100%) | 5,152 | 697.86 | 923.34 | 48.95% |
| Food | 11,924 | 8,560 | 3,364 | 9 (0.11%) | 0 | 496 (5.79%) | 8,560 (100%) | 8,560 (100%) | 1,645 | 243.98 | 335.30 | 45.20% |
| Sightseeing | 2,003 | 1,827 | 176 | 1,504 (82.32%) | 167 (9.14%) | 323 (17.68%) | 336 (18.39%) | 1,827 (100%) | — | — | — | NOT TRAINABLE |

* Manifest documents 326,643 train fare observations, but the loader de-duplicates by train number + station pair + class before `clean_frame`; the reported 297,780 is therefore not a true raw-input count. The current report does not quantify those loader-level removals.

Baseline training sample sizes were 50,000 flights, 38,364 trains, 29,099 buses and 8,222 food rows. Hotels have no valid price targets in the cleaned artifact. Sightseeing is deliberately excluded from price regression; zero entry fees are valid values and missing entry fees are not imputable.

## Baseline model results and interpretation

The current implementation trains one `RandomForestRegressor` per eligible category. It reports MAE, RMSE, WAPE, a median-target MAE ratio and comparison with a training-median predictor. It does not report R² or Median Absolute Error.

| Category | Median-baseline MAE (₹) | Model MAE (₹) | MAE win vs baseline | MAE / test median |
|---|---:|---:|---|---:|
| Flights | 18,766.66 | 8,397.18 | Yes | 112.11% |
| Trains | 610.28 | 511.31 | Yes | 92.13% |
| Buses | 710.64 | 697.86 | Yes, marginal | 60.74% |
| Food | 257.98 | 243.98 | Yes, marginal | 54.22% |

These results are **not evidence of production-grade accuracy**. All four WAPEs are high; train and bus models are particularly weak. The runtime only exposes an imputed/model estimate when WAPE and MAE/median are both <= 35% and the model beats the median baseline. None of the current trainable categories meets that gate, so their existence in the joblib artifact does not mean their estimates are eligible for display.

## Verified implementation findings before changes

1. **Evaluation design is incomplete.** There is one fixed 80/20 grouped split, no validation set, no model comparison, no hyperparameter selection protocol, no R², no Median Absolute Error, no residual/segment analysis, and no per-category train/validation/test accounting.
2. **Preprocessing leakage risk.** The `OneHotEncoder` is fitted on the entire sampled feature frame before the train/test split. It must be fitted only on training data (or inside a Pipeline).
3. **No temporal holdout.** Flight, train and bus fare observations are time-dependent, but the current evaluation uses a random group split rather than a date-ordered holdout. The flight group key includes departure date, but that does not prevent future dates from appearing in training while earlier dates are tested.
4. **Sampling before split changes the evaluation population.** Flight/train classes are balanced by undersampling before splitting; reported metrics therefore describe a balanced subset, not the natural production distribution.
5. **Train history is discarded.** Train fares are sorted by `timeStamp` and deduplicated by train + station pair + class, keeping only the latest record. This collapses repeated snapshots and prevents meaningful temporal fare evaluation.
6. **Route filtering is not strict.** Flight, train and bus agents call the lexical recommender without strict origin/destination arguments. The recommender only optionally filters a generic `city` column; train rows explicitly have an empty city. Similarity ranking can therefore return unrelated routes.
7. **City/state alias collision.** The generic city alias list includes `state`; a state-only source can be treated as a city. It also chooses `destination_city` before `source_city` for the generic city field.
8. **Artifact metadata is insufficient.** Joblib bundles contain category, vectorizer, ranker, row count and optional price model. They do not carry a dataset fingerprint, version, training timestamp, full feature schema, split definition or sklearn compatibility metadata. Runtime loading does not validate schemas.
9. **Dependency reproducibility is weak.** `requirements.txt` allows any future scikit-learn version >=1.5. The downloaded model bundle was serialized with scikit-learn 1.9.1; inspection under scikit-learn 1.8.0 emitted `InconsistentVersionWarning`. Pin the supported training/runtime version and rebuild artifacts consistently.
10. **Cleaning audit is too shallow.** Current report only includes selected aggregate counts. It does not report per-column missing percentages, invalid dates, invalid data types, currency checks, city/station/airport validation, duplicate-key strategy, or valid-but-incomplete record counts.
11. **Country validation is source-dependent.** Explicit country metadata is filtered, but sources without country fields are trusted based on manifest description; there is no unified city/state/airport/station reference validation.
12. **Runtime integration exists but is not schema-safe.** `backend.py` imports `recommend_dataset` and invokes it from the flight and offline category agents. However, artifact compatibility and route correctness are not checked at load/inference time.

## CI baseline

The previous verified Tests workflow passed 173 tests and the India dataset download/train workflow completed and uploaded the artifact. This establishes execution success only; it does not validate the model methodology or production accuracy.

## Data access limitations in this baseline

The workflow artifact contains cleaned Parquet files, model bundles and the JSON training report, but not raw source files. The training report provides cleaner input counts for five categories; for trains the loader has already de-duplicated fare snapshots before reporting. This baseline therefore cannot truthfully claim source-level raw duplicate counts or detailed raw-column quality for every dataset. The next audit step must add a reproducible raw-file audit before cleaning, and the next training run must emit column-level quality and evaluation evidence.

## Files inspected

- `travel_planner/dataset_engine.py`
- `backend.py`
- `travel_planner/date_parser.py`
- `travel_planner/quality.py`
- `scripts/download_datasets.py`
- `scripts/train_datasets.py`
- `data/dataset_manifest.json`
- `.github/workflows/tests.yml`
- `.github/workflows/india-dataset-train.yml`
- `tests/test_dataset_engine.py`
- `requirements.txt`
- `requirements-dev.txt`
- `requirements-dataset.txt`
