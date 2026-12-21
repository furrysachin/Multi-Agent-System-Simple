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
        "dummy_median", "ridge", "random_forest", "extra_trees"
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
    cuisine_categories = set(
        result["price_model"]["encoder"].categories_[
            result["price_model"]["feature_columns"].index("cuisines")
        ]
    )
    assert "test-only-cuisine" not in cuisine_categories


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
