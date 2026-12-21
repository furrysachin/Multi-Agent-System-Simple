# Phase 1 reproducibility

The training workflow writes the following to the configured travel data directory:

- processed/*.parquet — cleaned category datasets.
- models/travel/*.joblib — retrieval index plus optional price model and metadata.
- training_report.json — per-category cleaner, model comparison, split, evaluation and error-analysis details.
- reports/phase1/*.md — human-readable Phase 1 reports.
- reports/phase1/*.json and *.csv — machine-readable metrics and samples.

## Windows PowerShell

Run from the repository root:

    $env:TRAVEL_DATA_DIR = "D:\TravelData"
    $env:PYTHONPATH = (Get-Location).Path
    python .\scripts\download_datasets.py
    python .\scripts\train_datasets.py
    python -m pytest -q

Use the same Python environment for training and inference. The repository pins scikit-learn to 1.9.1 because joblib model artifacts are not guaranteed to be compatible across scikit-learn versions.

## Evaluation semantics

- Flights, trains and buses use chronological splits when source dates meet the configured coverage and uniqueness requirements; otherwise the pipeline uses entity-grouped splits.
- Hotels and food use entity-grouped splits.
- Candidate models are compared on validation data. Final metrics are computed on a held-out test split that is not used for model selection.
- WAPE is stored as a fraction in JSON; multiply by 100 for a percentage.
- A price model is not created when the category lacks enough valid positive price targets or independent split groups.
- Historical dataset prices and model estimates are not live fares or quotes.
- Model artifacts validate category, metadata schema, feature schema and the processed-dataset SHA-256 fingerprint before use.

The committed baseline_report.md and baseline_report.json describe the pre-Phase-1 baseline; they are not overwritten by a later training run. Current-run reports are generated under TRAVEL_DATA_DIR/reports/phase1 and uploaded as a GitHub Actions artifact.
