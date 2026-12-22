from pathlib import Path

from travel_planner.phase1_reports import write_phase1_reports


def test_phase1_report_writer_creates_required_markdown_json_and_csv(tmp_path):
    results = [{
        "category": "flights",
        "status": "trained",
        "rows": 100,
        "selected_model": "ridge",
        "price_model_status": "TRAINED",
        "cleaning": {
            "input_rows": 120,
            "output_rows": 100,
            "missing_prices": 0,
            "missing_ratings": 100,
            "missing_coordinates": 100,
            "missing_images": 100,
            "missing_booking_links": 100,
            "missing_by_column": {"origin": 0, "rating": 100},
            "source_audit": {
                "source_file_count": 1,
                "raw_source_file_rows_total": 120,
                "primary_fare_source_rows": 120,
                "files": [{
                    "file": "flights.csv",
                    "status": "audited",
                    "rows": 120,
                    "missing_counts": {"rating": 120},
                }],
            },
        },
        "price_model_evaluation": {
            "train_rows": 60, "validation_rows": 20, "test_rows": 20,
            "mae": 100, "rmse": 120, "r2": 0.8,
            "median_absolute_error": 80, "wape": 0.1,
            "wape_percent": 10, "baseline_median_mae": 200,
        },
        "evaluation_details": {
            "residual_summary": {
                "residual_mean": 1, "residual_median": 0,
                "residual_std": 20, "absolute_error_p50": 10,
                "absolute_error_p90": 40, "absolute_error_p95": 60,
                "absolute_error_p99": 90, "underprediction_rate": 0.4,
                "overprediction_rate": 0.6,
            },
            "price_band_metrics": {"low": {"rows": 7, "mae": 80, "rmse": 90, "r2": 0.7, "wape": 0.1}},
            "group_metric_name": "route",
            "group_metrics": {"Pune → Goa": {"rows": 20, "mae": 100, "rmse": 120, "wape": 0.1}},
            "actual_vs_predicted_sample": [{
                "row_index": "1", "group": "Pune → Goa", "actual": 1000,
                "predicted": 900, "residual": 100, "absolute_error": 100,
            }],
        },
        "model_comparison": [{
            "model": "ridge", "mae": 100, "rmse": 120, "r2": 0.8,
            "median_absolute_error": 80, "wape": 0.1, "fit_seconds": 0.1,
        }],
        "training_metadata": {"split": {"method": "chronological"}, "split_rows": {"train": 60, "validation": 20, "test": 20}},
    }]

    paths = write_phase1_reports(results, tmp_path)

    expected = {
        "baseline_report.md",
        "dataset_quality_report.md",
        "data_cleaning_report.md",
        "leakage_audit.md",
        "model_comparison.md",
        "evaluation_report.md",
        "route_validation_report.md",
        "final_summary.md",
        "phase1_report.json",
        "category_metrics.csv",
        "actual_vs_predicted_sample.csv",
        "residuals.csv",
    }
    assert expected.issubset(set(paths))
    assert all(Path(path).exists() for path in paths.values())
    baseline = (tmp_path / "baseline_report.md").read_text(encoding="utf-8")
    assert "Phase 1 baseline snapshot" in baseline
    assert "not a historical pre-change benchmark" in baseline
    evaluation = (tmp_path / "evaluation_report.md").read_text(encoding="utf-8")
    assert "Residual and price-band analysis" in evaluation
    assert "Pune → Goa" in evaluation
