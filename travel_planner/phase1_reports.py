"""Build reproducible Phase 1 Markdown/JSON/CSV reports from training results."""
from __future__ import annotations

import csv
import json
from pathlib import Path
from typing import Any


def _fmt(value: Any, digits: int = 2) -> str:
    if value is None:
        return "—"
    if isinstance(value, float):
        return f"{value:.{digits}f}"
    return str(value)


def write_phase1_reports(results: list[dict], output_dir: Path) -> dict[str, str]:
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    categories = {row.get("category"): row for row in results}

    quality_lines = [
        "# Dataset quality report", "",
        "Counts are from the current raw-loader/cleaner report. Missing-value percentages use cleaned rows.", "",
        "| Category | Input rows | Cleaned rows | Missing prices | Missing ratings | Missing coordinates | Missing images | Missing booking links |",
        "|---|---:|---:|---:|---:|---:|---:|---:|",
    ]
    cleaning_lines = [
        "# Data cleaning report", "",
        "| Category | Input rows | Output rows | Missing names removed | Country-filtered rows | Duplicate rows removed | Price outliers flagged | Price model status |",
        "|---|---:|---:|---:|---:|---:|---:|---|",
    ]
    baseline_lines = [
        "# Phase 1 baseline snapshot",
        "",
        "This is the reproducible baseline snapshot for the current downloaded India-only source datasets and current pipeline revision. It is not a historical pre-change benchmark: the older pipeline did not use the same cleaner and split definitions, so cross-version metric deltas are not directly comparable.",
        "",
        "| Category | Loader rows | Cleaned rows | Valid positive price targets | Selected model | Test MAE | Test RMSE | Test R² | Test WAPE % | Status |",
        "|---|---:|---:|---:|---|---:|---:|---:|---:|---|",
    ]
    comparison_lines = ["# Model comparison", ""]
    evaluation_lines = [
        "# Untouched test evaluation", "",
        "WAPE is stored as a fraction in JSON; multiply by 100 for percent. Lower MAE/RMSE/WAPE are better; higher R² is better.", "",
        "The committed pre-change baseline used a different split design and earlier cleaner output. Do not claim a model improvement by directly subtracting its metrics from this run. Compare candidate models and the median baseline within the same current split; a strict before/after comparison requires rerunning the old model on the exact same frozen train/validation/test partitions.", "",
        "| Category | Selected model | Train rows | Validation rows | Test rows | Test outliers | MAE | RMSE | R² | Median AE | WAPE | Baseline MAE |",
        "|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]

    for category in ("flights", "trains", "buses", "hotels", "food", "sightseeing"):
        row = categories.get(category, {})
        clean = row.get("cleaning") or {}
        n = int(clean.get("output_rows") or row.get("rows") or 0)

        def missing(key: str) -> str:
            count = clean.get(key)
            if count is None:
                return "—"
            pct = (100 * count / n) if n else 0
            return f"{count} ({pct:.2f}%)"

        quality_lines.append(
            f"| {category} | {clean.get('input_rows', '—')} | {n} | "
            f"{missing('missing_prices')} | {missing('missing_ratings')} | "
            f"{missing('missing_coordinates')} | {missing('missing_images')} | "
            f"{missing('missing_booking_links')} |"
        )
        cleaning_lines.append(
            f"| {category} | {clean.get('input_rows', '—')} | {n} | "
            f"{clean.get('missing_names_removed', 0)} | {clean.get('country_filter_removed', 0)} | "
            f"{clean.get('duplicates_removed', 0)} | {clean.get('price_outliers_flagged', 0)} | "
            f"{row.get('price_model_status', 'NOT_REPORTED')} |"
        )

        metrics = row.get("price_model_evaluation") or {}
        distribution = clean.get("price_distribution") or {}
        baseline_lines.append(
            f"| {category} | {clean.get('input_rows', '—')} | {n} | "
            f"{distribution.get('positive_count', '—')} | "
            f"{row.get('selected_model') or '—'} | "
            f"{_fmt(metrics.get('mae'))} | {_fmt(metrics.get('rmse'))} | "
            f"{_fmt(metrics.get('r2'), 4)} | {_fmt(metrics.get('wape_percent'))} | "
            f"{row.get('price_model_status', 'NOT_REPORTED')} |"
        )

        comparison = row.get("model_comparison") or []
        comparison_lines.extend([f"## {category}", ""])
        if not comparison:
            reason = row.get("price_model_reason") or "No eligible price model was trained."
            comparison_lines.extend([f"**NOT TRAINABLE** — {reason}", ""])
        else:
            comparison_lines.extend([
                "| Candidate | Validation MAE | RMSE | R² | Median AE | WAPE | Within ±10% | Within ±20% | Fit seconds |",
                "|---|---:|---:|---:|---:|---:|---:|---:|---:|",
            ])
            for candidate in comparison:
                comparison_lines.append(
                    f"| {candidate.get('model')} | {_fmt(candidate.get('mae'))} | "
                    f"{_fmt(candidate.get('rmse'))} | {_fmt(candidate.get('r2'), 4)} | "
                    f"{_fmt(candidate.get('median_absolute_error'))} | "
                    f"{_fmt(candidate.get('wape'), 4)} | "
                    f"{_fmt(candidate.get('within_10pct_percent'))}% | "
                    f"{_fmt(candidate.get('within_20pct_percent'))}% | "
                    f"{_fmt(candidate.get('fit_seconds'), 4)} |"
                )
            comparison_lines.append("")

        metrics = row.get("price_model_evaluation") or {}
        if metrics:
            evaluation_lines.append(
                f"| {category} | {row.get('selected_model', 'see JSON')} | "
                f"{metrics.get('train_rows', '—')} | {metrics.get('validation_rows', '—')} | "
                f"{metrics.get('test_rows', '—')} | {metrics.get('test_outliers_evaluated', 0)} | "
                f"{_fmt(metrics.get('mae'))} | "
                f"{_fmt(metrics.get('rmse'))} | {_fmt(metrics.get('r2'), 4)} | "
                f"{_fmt(metrics.get('median_absolute_error'))} | "
                f"{_fmt(metrics.get('wape'), 4)} | {_fmt(metrics.get('baseline_median_mae'))} |"
            )
        else:
            evaluation_lines.append(
                f"| {category} | NOT TRAINABLE | — | — | — | — | — | — | — | — | — | — |"
            )

    evaluation_lines.extend(["", "## Residual and price-band analysis", ""])
    actual_prediction_rows = []
    for category in ("flights", "trains", "buses", "hotels", "food", "sightseeing"):
        row = categories.get(category, {})
        details = row.get("evaluation_details") or {}
        residual = details.get("residual_summary")
        if not residual:
            continue
        evaluation_lines.extend([
            f"### {category}",
            "",
            f"- Residual mean: {_fmt(residual.get('residual_mean'))}",
            f"- Residual median: {_fmt(residual.get('residual_median'))}",
            f"- Residual standard deviation: {_fmt(residual.get('residual_std'))}",
            f"- Absolute error P50/P90/P95/P99: {_fmt(residual.get('absolute_error_p50'))} / {_fmt(residual.get('absolute_error_p90'))} / {_fmt(residual.get('absolute_error_p95'))} / {_fmt(residual.get('absolute_error_p99'))}",
            f"- Underprediction / overprediction rate: {_fmt(residual.get('underprediction_rate'), 4)} / {_fmt(residual.get('overprediction_rate'), 4)}",
            "",
            "| Price band | Rows | MAE | RMSE | R² | WAPE |",
            "|---|---:|---:|---:|---:|---:|",
        ])
        for band, metrics in (details.get("price_band_metrics") or {}).items():
            evaluation_lines.append(
                f"| {band} | {metrics.get('rows')} | {_fmt(metrics.get('mae'))} | "
                f"{_fmt(metrics.get('rmse'))} | {_fmt(metrics.get('r2'), 4)} | "
                f"{_fmt(metrics.get('wape'), 4)} |"
            )
        group_name = details.get("group_metric_name", "group")
        evaluation_lines.extend([
            "",
            f"Error by {group_name} (groups with at least 30 test rows):",
            "",
            "| Group | Rows | MAE | RMSE | WAPE |",
            "|---|---:|---:|---:|---:|",
        ])
        for group, metrics in (details.get("group_metrics") or {}).items():
            evaluation_lines.append(
                f"| {group} | {metrics.get('rows')} | {_fmt(metrics.get('mae'))} | "
                f"{_fmt(metrics.get('rmse'))} | {_fmt(metrics.get('wape'), 4)} |"
            )
        evaluation_lines.append("")
        for sample in details.get("actual_vs_predicted_sample", []):
            actual_prediction_rows.append({"category": category, **sample})

    quality_lines.extend([
        "",
        "## Raw source file audit",
        "",
        "| Category | Source files | Total source rows | Primary fare rows | Loader fare rows removed |",
        "|---|---:|---:|---:|---:|",
    ])
    for category in ("flights", "trains", "buses", "hotels", "food", "sightseeing"):
        audit = ((categories.get(category) or {}).get("cleaning") or {}).get("source_audit") or {}
        quality_lines.append(
            f"| {category} | {audit.get('source_file_count', 0)} | "
            f"{audit.get('raw_source_file_rows_total', 0)} | "
            f"{audit.get('primary_fare_source_rows') or '—'} | "
            f"{audit.get('loader_level_fare_rows_removed', '—')} |"
        )
    quality_lines.extend([
        "",
        "Raw source rows are reported per downloaded file; a category with multiple source files may include overlapping entities or auxiliary review/schedule files.",
        "",
        "## Raw file-level missingness (top 10 columns per file)",
        "",
        "| Category | File | Column | Missing rows | Missing % |",
        "|---|---|---|---:|---:|",
    ])
    for category in ("flights", "trains", "buses", "hotels", "food", "sightseeing"):
        audit = ((categories.get(category) or {}).get("cleaning") or {}).get("source_audit") or {}
        for file_audit in audit.get("files", []):
            if file_audit.get("status") != "audited":
                continue
            missing_counts = file_audit.get("missing_counts") or {}
            total_rows = int(file_audit.get("rows") or 0)
            top_columns = sorted(
                missing_counts.items(), key=lambda item: item[1], reverse=True
            )[:10]
            for column, count in top_columns:
                pct = 100 * count / total_rows if total_rows else 0
                quality_lines.append(
                    f"| {category} | {file_audit.get('file')} | {column} | {count} | {pct:.2f}% |"
                )
    quality_lines.extend([
        "",
        "## Per-column missingness (cleaned data)",

        "",
        "| Category | Column | Missing rows | Missing % |",
        "|---|---|---:|---:|",
    ])
    for category in ("flights", "trains", "buses", "hotels", "food", "sightseeing"):
        clean = (categories.get(category) or {}).get("cleaning") or {}
        row_count = int(clean.get("output_rows") or 0)
        for column, count in sorted((clean.get("missing_by_column") or {}).items()):
            pct = 100 * count / row_count if row_count else 0
            quality_lines.append(f"| {category} | {column} | {count} | {pct:.2f}% |")

    cleaning_lines.extend([
        "",
        "## Invalid and incomplete values",
        "",
        "| Category | Invalid price parse | Negative prices | Invalid ratings | Invalid coordinates | Invalid dates | Valid but incomplete rows |",
        "|---|---:|---:|---:|---:|---:|---:|",
    ])
    for category in ("flights", "trains", "buses", "hotels", "food", "sightseeing"):
        clean = (categories.get(category) or {}).get("cleaning") or {}
        invalid_dates = sum((clean.get("invalid_dates_by_column") or {}).values())
        cleaning_lines.append(
            f"| {category} | {clean.get('invalid_price_parse_count', 0)} | "
            f"{clean.get('invalid_negative_price_count', 0)} | "
            f"{clean.get('invalid_rating_count', 0)} | "
            f"{clean.get('invalid_coordinate_count', 0)} | {invalid_dates} | "
            f"{clean.get('valid_but_incomplete_rows', 0)} |"
        )

    cleaning_lines.extend([
        "",
        "## Target price distributions (cleaned values)",
        "",
        "| Category | Valid target rows | Zero values | Min | P25 | Median | P75 | P95 | Max |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|",
    ])
    for category in ("flights", "trains", "buses", "hotels", "food", "sightseeing"):
        distribution = ((categories.get(category) or {}).get("cleaning") or {}).get("price_distribution") or {}
        cleaning_lines.append(
            f"| {category} | {distribution.get('count', 0)} | {distribution.get('zero_count', 0)} | "
            f"{_fmt(distribution.get('min'))} | {_fmt(distribution.get('p25'))} | "
            f"{_fmt(distribution.get('median'))} | {_fmt(distribution.get('p75'))} | "
            f"{_fmt(distribution.get('p95'))} | {_fmt(distribution.get('max'))} |"
        )

    cleaning_lines.extend([
        "",
        "## Normalized spelling collision candidates (reported, not auto-merged)",
        "",
        "| Category | Name collision groups | Name rows involved | City collision groups | City rows involved |",
        "|---|---:|---:|---:|---:|",
    ])
    for category in ("flights", "trains", "buses", "hotels", "food", "sightseeing"):
        clean = (categories.get(category) or {}).get("cleaning") or {}
        cleaning_lines.append(
            f"| {category} | {clean.get('name_normalization_collision_groups', 0)} | "
            f"{clean.get('name_normalization_collision_rows', 0)} | "
            f"{clean.get('city_normalization_collision_groups', 0)} | "
            f"{clean.get('city_normalization_collision_rows', 0)} |"
        )

    cleaning_lines.extend([
        "",
        "## Raw source duplicate rows (hash-based exact-row audit)",
        "",
        "| Category | File | Exact duplicate rows | Audit status |",
        "|---|---|---:|---|",
    ])
    for category in ("flights", "trains", "buses", "hotels", "food", "sightseeing"):
        audit = ((categories.get(category) or {}).get("cleaning") or {}).get("source_audit") or {}
        for file_audit in audit.get("files", []):
            cleaning_lines.append(
                f"| {category} | {file_audit.get('file')} | "
                f"{file_audit.get('exact_duplicate_hash_rows', '—')} | "
                f"{file_audit.get('status', 'unknown')} |"
            )

    cleaning_lines.extend([
        "",
        "## Critical field completeness",
        "",
        "| Category | Critical field | Missing rows |",
        "|---|---|---:|",
    ])
    for category in ("flights", "trains", "buses", "hotels", "food", "sightseeing"):
        clean = (categories.get(category) or {}).get("cleaning") or {}
        for field, count in (clean.get("missing_critical_by_field") or {}).items():
            cleaning_lines.append(f"| {category} | {field} | {count} |")

    leakage_lines = [
        "# Leakage audit", "",
        "The current training implementation uses a three-way split. The encoder used for candidate evaluation is fitted on training rows only. Model selection uses validation metrics. The selected model is refit on train + validation, and final metrics are calculated on the held-out test rows.", "",
        "Time-dependent flight, train and bus categories use a chronological split when at least 80% of eligible target rows have valid dates and at least eight unique dates exist. Other cases use a group-disjoint entity split. Split method, cutoffs/group counts, random seed and split sizes are stored in each category's training_metadata.", "",
        "Train fare snapshots are retained by timestamp rather than collapsed to the latest route/class row. This enables time-aware evaluation when the source has enough distinct timestamps.",
        "Flagged price outliers are excluded from fitting, but valid positive outlier rows remain in validation and test evaluation; their counts are included in category metrics.", "",
        "Limitations: chronological split quality depends on source date semantics and coverage. Categories without reliable dates fall back to entity-group splits. No external station-name crosswalk is assumed; strict route filtering fails closed rather than returning a lexical route mismatch.", "",
    ]
    for category, row in categories.items():
        metadata = row.get("training_metadata") or {}
        if metadata.get("split"):
            leakage_lines.append(
                f"- **{category}:** {metadata['split'].get('method')} split; "
                f"{json.dumps(metadata.get('split_rows', {}), sort_keys=True)}; "
                f"{metadata['split'].get('time_split_fallback_reason', '')}"
            )
        elif row.get("price_model_status") == "NOT_TRAINABLE":
            leakage_lines.append(f"- **{category}:** no price model; {row.get('price_model_reason') or 'not enough valid target data'}")

    route_lines = [
        "# Route validation report", "",
        "- Airport resolution is restricted to airports whose IATA reference record has country IN.",
        "- Explicit IATA codes are validated against the same India-only airport set; a non-Indian code such as GOA is rejected instead of being accepted as Genoa.",
        "- Flight, train and bus dataset recommendations receive explicit origin/destination constraints. Dataset route fields must match both requested endpoints after conservative normalization.",
        "- A route mismatch returns no results; it does not fall back to a semantically similar unrelated route.",
        "- Train datasets use station codes. Without a verified city-to-station crosswalk, a city-name request may return no train rows; this is safer than inventing a match.",
        "- City/state spelling variants are audited and reported, but no authoritative all-India city/state alias crosswalk is claimed. Unknown aliases are not silently rewritten.", "",
        "The route tests verify Pune → Goa resolves to PNQ → GOI and that non-Indian airport codes are rejected.",
    ]

    final_lines = [
        "# Phase 1 final summary", "",
        "This report is generated from the actual training run. A successful pipeline run is not a claim of high predictive accuracy.", "",
        "| Category | Rows | Price model |",
        "|---|---:|---|",
    ]
    for category in ("flights", "trains", "buses", "hotels", "food", "sightseeing"):
        row = categories.get(category, {})
        final_lines.append(
            f"| {category} | {row.get('rows', 0)} | {row.get('price_model_status', 'NOT_REPORTED')} |"
        )
    final_lines.extend([
        "",
        "## Confirmed root causes and fixes",
        "",
        "- The old hotel country filter discarded source rows with blank country metadata after concatenating several India-only hotel datasets. This removed the Google and OYO price-bearing rows and made the hotel target appear 100% missing. The cleaner now filters explicit foreign metadata and preserves rows whose country metadata is absent in manifest-approved India sources.",
        "- OYO's source column named Rating is review-count-like, not a 1–5 guest rating. It is kept as review_count; it is not used as a star rating.",
        "- ISO dates were parsed with dayfirst=True, which invalidated some year-first dates and could force an unsuitable group split. The shared parser now tries ISO/year-first formats before Indian day-first formats.",
        "- The previous pipeline fitted categorical preprocessing before splitting and had no validation partition. Preprocessing now fits on training rows, candidate selection uses validation rows, and final test rows remain untouched.",
        "- The old fare loader collapsed train route/class history to the latest snapshot. Distinct fare timestamps are now retained through cleaning and used for chronological evaluation when date coverage permits.",
        "- Transport recommendations previously relied on lexical similarity without strict endpoints. Agents now pass route constraints and return no result for mismatched or missing routes.",
        "- Artifacts now carry version, category, dataset fingerprint, feature schema, split and preprocessing metadata; runtime validates fingerprint and schema before using them.",
        "",
        "Review model_comparison.md for validation-only candidate selection and evaluation_report.md for untouched test metrics. Historical dataset prices are not live quotes. A lower WAPE versus the historical baseline is not claimed unless both are evaluated on identical frozen partitions.",
    ])

    baseline_lines.extend([
        "",
        "## Interpretation",
        "",
        "- Candidate selection is performed on validation data only; final metrics are calculated on the untouched test partition.",
        "- WAPE is reported as a percentage in this Markdown report.",
        "- NOT TRAINABLE means the target is missing, sparse, or not a suitable regression target. No synthetic target values are created.",
        "- The baseline median MAE in evaluation_report.md is the in-split naive comparator.",
        "- All source prices are historical dataset observations, not live quotes or current availability.",
    ])

    documents = {
        "baseline_report.md": "\\n".join(baseline_lines) + "\\n",
        "dataset_quality_report.md": "\n".join(quality_lines) + "\n",
        "data_cleaning_report.md": "\n".join(cleaning_lines) + "\n",
        "leakage_audit.md": "\n".join(leakage_lines) + "\n",
        "model_comparison.md": "\n".join(comparison_lines) + "\n",
        "evaluation_report.md": "\n".join(evaluation_lines) + "\n",
        "route_validation_report.md": "\n".join(route_lines) + "\n",
        "final_summary.md": "\n".join(final_lines) + "\n",
    }
    for filename, text in documents.items():
        (output_dir / filename).write_text(text, encoding="utf-8")

    payload = {
        "report_schema_version": 1,
        "categories": results,
        "notes": {
            "wape": "Fraction in JSON; multiply by 100 for percentage.",
            "test_set": "Final test split is not used for candidate selection.",
            "price_semantics": "Historical dataset prices and model estimates are not live quotes.",
        },
    }
    (output_dir / "phase1_report.json").write_text(
        json.dumps(payload, indent=2, ensure_ascii=False, default=str),
        encoding="utf-8",
    )

    csv_path = output_dir / "category_metrics.csv"
    with csv_path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=[
            "category", "rows", "price_model_status", "selected_model",
            "train_rows", "validation_rows", "test_rows", "test_outliers_evaluated", "mae", "rmse",
            "r2", "median_absolute_error", "wape", "wape_percent",
            "smape_percent", "within_10pct_percent", "within_20pct_percent",
            "within_30pct_percent", "baseline_median_mae",
        ])
        writer.writeheader()
        for category in ("flights", "trains", "buses", "hotels", "food", "sightseeing"):
            row = categories.get(category, {})
            metrics = row.get("price_model_evaluation") or {}
            writer.writerow({
                "category": category,
                "rows": row.get("rows"),
                "price_model_status": row.get("price_model_status"),
                "selected_model": row.get("selected_model"),
                **{key: metrics.get(key) for key in (
                    "train_rows", "validation_rows", "test_rows", "test_outliers_evaluated", "mae", "rmse",
                    "r2", "median_absolute_error", "wape", "wape_percent",
                    "smape_percent", "within_10pct_percent", "within_20pct_percent",
                    "within_30pct_percent", "baseline_median_mae",
                )},
            })
    prediction_csv = output_dir / "actual_vs_predicted_sample.csv"
    prediction_fields = [
        "category", "row_index", "group", "actual", "predicted",
        "residual", "absolute_error",
    ]
    with prediction_csv.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=prediction_fields)
        writer.writeheader()
        writer.writerows(actual_prediction_rows)

    residual_csv = output_dir / "residuals.csv"
    with residual_csv.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=prediction_fields)
        writer.writeheader()
        writer.writerows(actual_prediction_rows)

    return {name: str(output_dir / name) for name in [
        *documents, "phase1_report.json", "category_metrics.csv",
        "actual_vs_predicted_sample.csv", "residuals.csv",
    ]}
