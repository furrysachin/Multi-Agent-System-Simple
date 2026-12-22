import numpy as np
import pandas as pd
import pytest

from travel_planner.model_training import (
    _split_indices,
    regression_metrics,
    train_price_model,
)


def test_regression_metrics_include_r2_median_absolute_error_and_safe_wape():
    metrics = regression_metrics([0, 0, 0], [1, 2, 3])
    assert metrics["mae"] == 2
    assert metrics["rmse"] == pytest.approx((14 / 3) ** 0.5)
    assert metrics["median_absolute_error"] == 2
    assert metrics["wape"] is None
    assert metrics["wape_percent"] is None
    assert metrics["r2"] is not None


def test_grouped_split_keeps_entity_groups_disjoint():
    frame = pd.DataFrame({
        "name": [f"Hotel {i}" for i in range(60)],
        "city": ["Pune"] * 60,
        "location": ["Central"] * 60,
        "price": np.arange(60, dtype=float) + 100,
    })
    train, validation, test, info = _split_indices(frame, "hotels")
    groups = frame["name"]
    train_groups = set(groups.iloc[train])
    validation_groups = set(groups.iloc[validation])
    test_groups = set(groups.iloc[test])

    assert info["method"] == "grouped_entity"
    assert train_groups.isdisjoint(validation_groups)
    assert train_groups.isdisjoint(test_groups)
    assert validation_groups.isdisjoint(test_groups)


def test_flight_split_is_chronological_not_random():
    frame = pd.DataFrame({
        "flight_number": ["6E101"] * 100,
        "origin": ["Pune"] * 100,
        "destination": ["Delhi"] * 100,
        "departure_date": pd.date_range("2026-01-01", periods=100).astype(str),
        "price": np.arange(100, dtype=float) + 1000,
    })
    train, validation, test, info = _split_indices(frame, "flights")
    dates = pd.to_datetime(frame["departure_date"])

    assert info["method"] == "chronological"
    assert dates.iloc[train].max() < dates.iloc[validation].min()
    assert dates.iloc[validation].max() < dates.iloc[test].min()


def test_model_selection_fits_encoder_without_test_only_categories():
    frame = pd.DataFrame({
        "name": [f"Restaurant {i}" for i in range(120)],
        "city": ["Pune"] * 120,
        "location": ["Central"] * 120,
        "category_detail": ["restaurant"] * 120,
        "cuisines": ["Indian"] * 120,
        "restaurant_type": ["casual"] * 120,
        "price_range": [2] * 120,
        "rating": [4.0] * 120,
        "review_count": np.arange(120),
        "votes": np.arange(120),
        "price": np.arange(120, dtype=float) * 10 + 100,
        "price_outlier_flag": [False] * 120,
    })
    _, _, test_idx, _ = _split_indices(frame, "food")
    frame.loc[frame.index[test_idx], "cuisines"] = "test-only-cuisine"

    result = train_price_model(frame, "food", "a" * 64)

    assert result["status"] == "TRAINED"
    assert result["price_model"] is not None
    assert result["price_model"]["model_name"] in {
        "dummy_median", "ridge", "ridge_log_target", "random_forest",
        "extra_trees", "extra_trees_log_target"
    }
    assert result["price_model_evaluation"]["test_rows"] == len(test_idx)
    assert result["price_model_evaluation"]["r2"] is not None
    assert result["price_model_evaluation"]["median_absolute_error"] is not None
    assert result["training_metadata"]["preprocessing"]["test_used_for_model_selection"] is False
    details = result["evaluation_details"]
    assert "residual_summary" in details
    assert "price_band_metrics" in details
    assert "group_metrics" in details
    assert len(details["actual_vs_predicted_sample"]) <= 200
    encoded_names = result["price_model"]["encoder"].get_feature_names_out().tolist()
    assert not any("test-only-cuisine" in name for name in encoded_names)
    assert "rating" in result["price_model"]["numeric_feature_columns"]
    assert "review_count" in result["price_model"]["numeric_feature_columns"]
    assert "cuisines" in result["price_model"]["categorical_feature_columns"]


def test_small_price_target_set_is_explicitly_not_trainable():
    frame = pd.DataFrame({
        "name": [f"Place {i}" for i in range(20)],
        "city": ["Pune"] * 20,
        "location": ["Central"] * 20,
        "price": np.arange(20, dtype=float) + 100,
        "price_outlier_flag": [False] * 20,
    })
    result = train_price_model(frame, "hotels", "b" * 64)
    assert result["status"] == "NOT_TRAINABLE"
    assert result["price_model"] is None
    assert "valid positive price targets" in result["reason"]



def test_flagged_price_outliers_remain_in_test_evaluation():
    frame = pd.DataFrame({
        "name": [f"Restaurant {i}" for i in range(120)],
        "city": ["Pune"] * 120,
        "location": ["Central"] * 120,
        "category_detail": ["restaurant"] * 120,
        "cuisines": ["Indian"] * 120,
        "restaurant_type": ["casual"] * 120,
        "price_range": [2] * 120,
        "rating": [4.0] * 120,
        "review_count": np.arange(120),
        "votes": np.arange(120),
        "price": np.arange(120, dtype=float) * 10 + 100,
        "price_outlier_flag": [False] * 120,
    })
    _, _, test_idx, _ = _split_indices(frame, "food")
    frame.loc[frame.index[test_idx[0]], "price_outlier_flag"] = True

    result = train_price_model(frame, "food", "c" * 64)

    assert result["status"] == "TRAINED"
    assert result["price_model_evaluation"]["test_rows"] == len(test_idx)
    assert result["price_model_evaluation"]["test_outliers_evaluated"] == 1
    assert result["training_metadata"]["outlier_policy"]["validation_and_test"].startswith(
        "Flagged but otherwise valid"
    )



def test_chronological_split_balances_rows_without_splitting_same_date():
    dates = (
        ["2026-01-01"] * 90
        + [
            date
            for day in range(2, 11)
            for date in [f"2026-01-{day:02d}"] * 5
        ]
    )
    frame = pd.DataFrame({
        "name": [f"Service {index}" for index in range(len(dates))],
        "city": ["Pune"] * len(dates),
        "origin": ["Pune"] * len(dates),
        "destination": ["Goa"] * len(dates),
        "departure_date": dates,
        "price": np.arange(len(dates), dtype=float) + 100,
    })

    train_idx, validation_idx, test_idx, split = _split_indices(frame, "buses")

    assert split["method"] == "chronological"
    assert split["split_strategy"] == "chronological_date_groups_balanced_by_cumulative_row_count"
    assert 0.65 <= len(train_idx) / len(frame) <= 0.75
    assert 0.10 <= len(validation_idx) / len(frame) <= 0.20
    assert 0.10 <= len(test_idx) / len(frame) <= 0.20
    train_dates = set(frame.iloc[train_idx]["departure_date"])
    validation_dates = set(frame.iloc[validation_idx]["departure_date"])
    test_dates = set(frame.iloc[test_idx]["departure_date"])
    assert train_dates.isdisjoint(validation_dates)
    assert train_dates.isdisjoint(test_dates)
    assert validation_dates.isdisjoint(test_dates)



def test_train_fare_snapshot_split_uses_timestamp_not_calendar_day():
    timestamps = (
        ["2026-01-01T00:00:00Z"] * 90
        + [
            timestamp
            for hour in range(1, 10)
            for timestamp in [f"2026-01-01T{hour:02d}:00:00Z"] * 5
        ]
    )
    frame = pd.DataFrame({
        "name": [f"Train {index}" for index in range(len(timestamps))],
        "origin": ["PUNE"] * len(timestamps),
        "destination": ["MAO"] * len(timestamps),
        "train_number": [f"{10000 + index}" for index in range(len(timestamps))],
        "fare_snapshot_at": timestamps,
        "price": np.arange(len(timestamps), dtype=float) + 100,
    })

    train_idx, validation_idx, test_idx, split = _split_indices(frame, "trains")

    assert split["method"] == "chronological"
    assert split["split_granularity"] == "timestamp"
    assert 0.65 <= len(train_idx) / len(frame) <= 0.75
    assert 0.10 <= len(validation_idx) / len(frame) <= 0.20
    assert 0.10 <= len(test_idx) / len(frame) <= 0.20
    train_times = set(frame.iloc[train_idx]["fare_snapshot_at"])
    validation_times = set(frame.iloc[validation_idx]["fare_snapshot_at"])
    test_times = set(frame.iloc[test_idx]["fare_snapshot_at"])
    assert train_times.isdisjoint(validation_times)
    assert train_times.isdisjoint(test_times)
    assert validation_times.isdisjoint(test_times)

def test_flight_grouped_split_keeps_directional_routes_disjoint():
    routes = [
        (f"City {index}", f"Destination {index}")
        for index in range(12)
    ]
    rows = [
        {
            "origin": origin,
            "destination": destination,
            "flight_number": f"FL{flight_index:03d}",
            "operator": f"Carrier {flight_index % 3}",
            "price": float(1000 + route_index * 100 + flight_index),
        }
        for route_index, (origin, destination) in enumerate(routes)
        for flight_index in range(10)
    ]
    frame = pd.DataFrame(rows)

    train_idx, validation_idx, test_idx, info = _split_indices(frame, "flights")

    def route_set(indices):
        return set(
            zip(
                frame.iloc[indices]["origin"],
                frame.iloc[indices]["destination"],
            )
        )

    train_routes = route_set(train_idx)
    validation_routes = route_set(validation_idx)
    test_routes = route_set(test_idx)

    assert info["method"] == "grouped_entity"
    assert info["group_columns"] == ["origin", "destination"]
    assert train_routes.isdisjoint(validation_routes)
    assert train_routes.isdisjoint(test_routes)
    assert validation_routes.isdisjoint(test_routes)




def test_numeric_features_remain_continuous_and_unknown_categories_are_safe():
    from travel_planner.model_training import prepare_price_features, _build_preprocessor

    train = pd.DataFrame({
        "rating": [3.1, 3.5, 4.0, 4.5],
        "review_count": [10, 50, 120, 300],
        "city": ["Pune", "Pune", "Mumbai", "Mumbai"],
    })
    numeric = ["rating", "review_count"]
    categorical = ["city"]
    preprocessor = _build_preprocessor(numeric, categorical, n_samples=len(train))
    encoded = preprocessor.fit_transform(
        prepare_price_features(train, numeric, categorical)
    )

    inference = pd.DataFrame({
        "rating": ["4.25"],
        "review_count": ["180"],
        "city": ["Nashik"],
    })
    transformed = preprocessor.transform(
        prepare_price_features(inference, numeric, categorical)
    )

    assert transformed.shape[1] == encoded.shape[1]
    names = preprocessor.get_feature_names_out().tolist()
    assert any(name.startswith("numeric__") for name in names)
    assert not any("Nashik" in name for name in names)
    assert np.isfinite(transformed.toarray() if hasattr(transformed, "toarray") else transformed).all()



def test_regression_metrics_report_explicit_tolerance_accuracy():
    metrics = regression_metrics([100.0, 200.0, 300.0, 400.0], [95.0, 240.0, 330.0, 520.0])

    assert metrics["within_10pct_percent"] == pytest.approx(50.0)
    assert metrics["within_20pct_percent"] == pytest.approx(75.0)
    assert metrics["within_30pct_percent"] == pytest.approx(100.0)
    assert metrics["smape_percent"] > 0
