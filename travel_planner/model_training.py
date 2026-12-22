"""Leakage-aware price model selection and holdout evaluation."""
from __future__ import annotations

from datetime import datetime, timezone
import time
from typing import Any

import numpy as np
import pandas as pd
from sklearn.dummy import DummyRegressor
from sklearn.ensemble import ExtraTreesRegressor, RandomForestRegressor
from sklearn.linear_model import Ridge
from sklearn.metrics import (
    mean_absolute_error,
    mean_squared_error,
    median_absolute_error,
    r2_score,
)
from sklearn.model_selection import GroupShuffleSplit
from sklearn.compose import ColumnTransformer, TransformedTargetRegressor
from sklearn.impute import SimpleImputer
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder, QuantileTransformer
from travel_planner.date_utils import parse_travel_dates

RANDOM_STATE = 42
MAX_TRAIN_ROWS = 50_000
MIN_TARGET_ROWS = 60
MIN_GROUPS = 10

# Continuous/ordinal inputs must stay numeric. Treating every number as a
# one-hot category prevents interpolation to unseen values (e.g. a new rating
# or room area) and creates unnecessarily wide sparse matrices.
NUMERIC_FEATURE_COLUMNS = frozenset({
    "hotel_star_rating", "rating", "review_count", "room_area",
    "guest_capacity", "max_guests", "room_count", "image_count",
    "guest_recommendation", "latitude", "longitude", "stops",
    "days_left", "distance", "is_ac", "is_sleeper", "is_govt",
    "days_to_departure", "day_of_week", "is_weekend_dep", "is_festival",
    "duration_hrs", "num_reviews", "travel_month", "travel_day_of_week",
    "travel_day_of_year", "travel_is_weekend", "price_range", "votes",
})


def prepare_price_features(
    frame: pd.DataFrame,
    numeric_columns: list[str],
    categorical_columns: list[str],
) -> pd.DataFrame:
    """Build inference features with the same numeric/categorical dtypes as training."""
    result = pd.DataFrame(index=frame.index)
    for column in numeric_columns:
        result[column] = pd.to_numeric(frame[column], errors="coerce").replace(
            [np.inf, -np.inf], np.nan
        )
    for column in categorical_columns:
        result[column] = frame[column].fillna("").astype(str)
    return result


def _build_preprocessor(
    numeric_columns: list[str],
    categorical_columns: list[str],
    n_samples: int = 100,
) -> ColumnTransformer:
    transformers = []
    if numeric_columns:
        transformers.append((
            "numeric",
            Pipeline([
                ("imputer", SimpleImputer(strategy="median", keep_empty_features=True)),
                ("scaler", QuantileTransformer(
                    n_quantiles=max(1, min(100, int(n_samples))),
                    output_distribution="normal",
                    subsample=100_000, random_state=RANDOM_STATE,
                )),
            ]),
            numeric_columns,
        ))
    if categorical_columns:
        transformers.append((
            "categorical",
            Pipeline([
                ("imputer", SimpleImputer(strategy="constant", fill_value="unknown")),
                ("onehot", OneHotEncoder(
                    handle_unknown="ignore", sparse_output=True, min_frequency=2
                )),
            ]),
            categorical_columns,
        ))
    return ColumnTransformer(
        transformers, remainder="drop", sparse_threshold=0.3,
        verbose_feature_names_out=True,
    )


def regression_metrics(actual: Any, predicted: Any) -> dict[str, float | None]:
    """Return scale-aware regression metrics and tolerance-based accuracy rates."""
    y_true = np.asarray(actual, dtype=float)
    y_pred = np.asarray(predicted, dtype=float)
    if y_true.ndim != 1 or y_pred.ndim != 1 or len(y_true) != len(y_pred):
        raise ValueError("Actual and predicted values must be equally sized 1-D arrays.")
    if not len(y_true):
        raise ValueError("Evaluation requires at least one row.")
    if not np.isfinite(y_true).all() or not np.isfinite(y_pred).all():
        raise ValueError("Evaluation values must be finite.")

    absolute_error = np.abs(y_true - y_pred)
    denominator = float(np.abs(y_true).sum())
    percentage_denominator = np.maximum(np.abs(y_true), 1e-9)
    relative_error = absolute_error / percentage_denominator
    smape_denominator = np.abs(y_true) + np.abs(y_pred)
    smape = np.divide(
        2.0 * absolute_error, smape_denominator,
        out=np.zeros_like(absolute_error), where=smape_denominator > 0,
    )
    return {
        "mae": float(mean_absolute_error(y_true, y_pred)),
        "rmse": float(mean_squared_error(y_true, y_pred) ** 0.5),
        "r2": float(r2_score(y_true, y_pred)) if len(y_true) >= 2 else None,
        "median_absolute_error": float(median_absolute_error(y_true, y_pred)),
        "wape": float(absolute_error.sum() / denominator) if denominator else None,
        "wape_percent": float(absolute_error.sum() / denominator * 100) if denominator else None,
        "smape_percent": float(np.mean(smape) * 100),
        "within_10pct_percent": float(np.mean(relative_error <= 0.10) * 100),
        "within_20pct_percent": float(np.mean(relative_error <= 0.20) * 100),
        "within_30pct_percent": float(np.mean(relative_error <= 0.30) * 100),
    }


def engineer_category_features(frame: pd.DataFrame, category: str) -> pd.DataFrame:
    """Derive calendar features only from a real source travel date."""
    result = frame.copy()
    date_columns = {
        "hotels": ("check_in_date", "checkin_date", "travel_date", "date"),
        "flights": ("departure_date",),
        "trains": ("journey_date", "departure_date"),
        "buses": ("departure_date",),
    }.get(category, ())
    date_column = next((column for column in date_columns if column in result.columns), None)
    if not date_column:
        return result

    parsed = parse_travel_dates(result[date_column])
    result["travel_month"] = parsed.dt.month
    result["travel_day_of_week"] = parsed.dt.dayofweek
    result["travel_day_of_year"] = parsed.dt.dayofyear
    result["travel_is_weekend"] = parsed.dt.dayofweek.isin([5, 6]).astype("int8")
    result["travel_season"] = parsed.dt.month.map(
        lambda month: (
            "winter" if month in (12, 1, 2) else
            "summer" if month in (3, 4, 5) else
            "monsoon" if month in (6, 7, 8, 9) else
            "post_monsoon" if pd.notna(month) else "unknown"
        )
    )
    return result


def _group_fields(frame: pd.DataFrame, category: str) -> list[str]:
    """Return the identity fields that must remain disjoint across grouped splits."""
    fields_by_category = {
        "hotels": ("property_id", "name", "city", "location"),
        # Flight numbers/operators on the same directional route are not independent
        # observations for a route-level generalization test.
        "flights": ("origin", "destination"),
        "trains": ("train_number", "origin", "destination"),
        "buses": ("service_id", "operator", "origin", "destination", "bus_type"),
        "food": ("name", "city", "location"),
    }
    fields = fields_by_category.get(category, ("name", "city", "location"))
    return [field for field in fields if field in frame.columns]


def _group_keys(frame: pd.DataFrame, category: str) -> pd.Series:
    fields = _group_fields(frame, category)
    if not fields:
        return pd.Series(np.arange(len(frame)).astype(str), index=frame.index)
    return (
        frame[fields].fillna("").astype(str)
        .apply(lambda col: col.str.casefold().str.strip())
        .agg("|".join, axis=1)
    )


def _split_indices(
    frame: pd.DataFrame, category: str
) -> tuple[np.ndarray, np.ndarray, np.ndarray, dict[str, Any]]:
    """Use chronological holdouts for dated fares and entity-group holdouts otherwise."""
    time_columns = {
        "hotels": ("check_in_date", "checkin_date", "travel_date", "date", "scrape_date"),
        "flights": ("departure_date",),
        "trains": ("journey_date", "departure_date", "fare_snapshot_at"),
        "buses": ("departure_date", "scrape_date"),
    }.get(category, ())

    for date_column in time_columns:
        if date_column not in frame.columns:
            continue
        parsed = parse_travel_dates(frame[date_column])
        valid = parsed.notna()
        timestamp_column = date_column in {"fare_snapshot_at", "scrape_date", "schedule_snapshot_at"}
        split_values = parsed if timestamp_column else parsed.dt.normalize()
        date_counts = split_values.loc[valid].value_counts().sort_index()
        unique_dates = date_counts.index.to_numpy()
        if valid.mean() < 0.80 or len(unique_dates) < 8:
            continue

        cumulative_rows = date_counts.cumsum().to_numpy()
        train_target = max(1, int(valid.sum() * 0.70))
        validation_target = max(train_target + 1, int(valid.sum() * 0.85))
        train_position = int(np.searchsorted(cumulative_rows, train_target, side="left"))
        validation_position = int(np.searchsorted(cumulative_rows, validation_target, side="left"))
        if train_position >= validation_position or validation_position >= len(unique_dates) - 1:
            continue

        train_cut = unique_dates[train_position]
        validation_cut = unique_dates[validation_position]
        train_mask = valid & (split_values <= train_cut)
        validation_mask = valid & (split_values > train_cut) & (split_values <= validation_cut)
        test_mask = valid & (split_values > validation_cut)
        train_idx = np.flatnonzero(train_mask.to_numpy())
        validation_idx = np.flatnonzero(validation_mask.to_numpy())
        test_idx = np.flatnonzero(test_mask.to_numpy())
        if min(len(train_idx), len(validation_idx), len(test_idx)) >= 10:
            return train_idx, validation_idx, test_idx, {
                "method": "chronological",
                "date_column": date_column,
                "train_end": (
                    pd.Timestamp(train_cut).isoformat() if timestamp_column
                    else str(pd.Timestamp(train_cut).date())
                ),
                "validation_end": (
                    pd.Timestamp(validation_cut).isoformat() if timestamp_column
                    else str(pd.Timestamp(validation_cut).date())
                ),
                "unique_date_count": int(len(unique_dates)),
                "split_granularity": "timestamp" if timestamp_column else "calendar_day",
                "train_date_count": int(split_values.loc[train_mask].nunique()),
                "validation_date_count": int(split_values.loc[validation_mask].nunique()),
                "test_date_count": int(split_values.loc[test_mask].nunique()),
                "train_rows": int(len(train_idx)),
                "validation_rows": int(len(validation_idx)),
                "test_rows": int(len(test_idx)),
                "invalid_date_rows_excluded": int((~valid).sum()),
                "split_strategy": "chronological_date_groups_balanced_by_cumulative_row_count",
                "random_state": RANDOM_STATE,
            }

    groups = _group_keys(frame, category)
    if groups.nunique() < MIN_GROUPS:
        raise ValueError(
            f"NOT_TRAINABLE: only {groups.nunique()} independent groups; "
            f"at least {MIN_GROUPS} are required for a grouped holdout."
        )

    first = GroupShuffleSplit(n_splits=1, test_size=0.30, random_state=RANDOM_STATE)
    train_idx, remainder_idx = next(
        first.split(np.zeros(len(frame)), frame["price"], groups=groups)
    )
    remainder_groups = groups.iloc[remainder_idx]
    second = GroupShuffleSplit(n_splits=1, test_size=0.50, random_state=RANDOM_STATE + 1)
    validation_relative, test_relative = next(
        second.split(
            np.zeros(len(remainder_idx)),
            frame["price"].iloc[remainder_idx],
            groups=remainder_groups,
        )
    )
    validation_idx = remainder_idx[validation_relative]
    test_idx = remainder_idx[test_relative]

    train_groups = set(groups.iloc[train_idx])
    validation_groups = set(groups.iloc[validation_idx])
    test_groups = set(groups.iloc[test_idx])
    if train_groups & validation_groups or train_groups & test_groups or validation_groups & test_groups:
        raise RuntimeError("Grouped split contamination detected.")
    return train_idx, validation_idx, test_idx, {
        "method": "grouped_entity",
        "time_split_fallback_reason": (
            "No available source date column met the minimum 80% valid-date coverage "
            "and eight-unique-date requirements."
            if time_columns else "No category-specific travel/snapshot date field is available."
        ),
        "group_columns": _group_fields(frame, category),
        "group_counts": {
            "train": len(train_groups),
            "validation": len(validation_groups),
            "test": len(test_groups),
        },
        "random_state": RANDOM_STATE,
    }


def _candidate_models() -> dict[str, Any]:
    """Diverse baselines plus raw/log-target models for skewed INR distributions."""
    return {
        "dummy_median": DummyRegressor(strategy="median"),
        "ridge": Ridge(alpha=10.0),
        "ridge_log_target": TransformedTargetRegressor(
            regressor=Ridge(alpha=10.0), func=np.log1p, inverse_func=np.expm1,
            check_inverse=False,
        ),
        "random_forest": RandomForestRegressor(
            n_estimators=80, max_depth=20, min_samples_leaf=2,
            max_features=0.8, n_jobs=1, random_state=RANDOM_STATE,
        ),
        "extra_trees": ExtraTreesRegressor(
            n_estimators=100, max_depth=20, min_samples_leaf=2,
            max_features=0.8, n_jobs=1, random_state=RANDOM_STATE,
        ),
        "extra_trees_log_target": TransformedTargetRegressor(
            regressor=ExtraTreesRegressor(
                n_estimators=80, max_depth=20, min_samples_leaf=2,
                max_features=0.8, n_jobs=1, random_state=RANDOM_STATE,
            ),
            func=np.log1p, inverse_func=np.expm1, check_inverse=False,
        ),
    }


def train_price_model(
    frame: pd.DataFrame,
    category: str,
    dataset_fingerprint: str,
) -> dict[str, Any]:
    """Select on validation data and report final metrics on an untouched test set."""
    if category == "sightseeing":
        return {
            "status": "NOT_TRAINABLE",
            "reason": "Sightseeing entry fees are sparse and zero is a valid free-entry value; no regression target is justified.",
            "price_model": None,
            "price_model_evaluation": None,
            "model_comparison": [],
            "training_metadata": {"schema_version": 1, "category": category},
        }

    eligible = frame.dropna(subset=["price"]).copy()
    eligible["price"] = pd.to_numeric(eligible["price"], errors="coerce")
    eligible = eligible.loc[np.isfinite(eligible["price"]) & (eligible["price"] > 0)].copy()
    if len(eligible) < MIN_TARGET_ROWS:
        return {
            "status": "NOT_TRAINABLE",
            "reason": f"Only {len(eligible)} valid positive price targets; at least {MIN_TARGET_ROWS} are required.",
            "price_model": None,
            "price_model_evaluation": None,
            "model_comparison": [],
            "training_metadata": {"schema_version": 1, "category": category},
        }

    eligible = engineer_category_features(eligible, category)
    feature_map = {
        "hotels": [
            "city", "state", "location", "latitude", "longitude",
            "hotel_brand", "hotel_category", "property_type", "room_type",
            "hotel_star_rating", "rating", "review_count", "room_area",
            "room_count", "image_count", "guest_recommendation",
            "guest_capacity", "max_guests", "amenities", "hotel_facilities",
            "room_facilities", "additional_info", "point_of_interest",
            "travel_month", "travel_day_of_week", "travel_is_weekend",
            "travel_season",
        ],
        "flights": ["origin", "destination", "operator", "flight_number", "class", "category_detail", "stops", "departure_time", "arrival_time", "duration", "days_left", "travel_month", "travel_day_of_week", "travel_is_weekend", "travel_season"],
        "trains": ["origin", "destination", "train_number", "category_detail", "distance", "train_type", "travel_month", "travel_day_of_week", "travel_is_weekend", "travel_season"],
        "buses": [
            "origin", "destination", "operator", "operator_grp", "service_key",
            "category_detail", "bus_class", "dep_slot", "departure_time",
            "arrival_time", "duration", "duration_hrs", "days_to_departure",
            "day_of_week", "is_weekend_dep", "is_festival", "is_govt",
            "is_ac", "is_sleeper", "rating", "num_reviews",
            "travel_month", "travel_day_of_week", "travel_is_weekend",
            "travel_season",
        ],
        "food": ["city", "location", "category_detail", "cuisines", "cuisine", "restaurant_type", "meal_type", "price_range", "rating", "review_count", "votes"],
    }
    feature_columns = [column for column in feature_map.get(category, []) if column in eligible.columns]
    if not feature_columns:
        return {
            "status": "NOT_TRAINABLE",
            "reason": "No supported non-target feature columns are available.",
            "price_model": None,
            "price_model_evaluation": None,
            "model_comparison": [],
            "training_metadata": {"schema_version": 1, "category": category},
        }

    try:
        train_idx, validation_idx, test_idx, split_info = _split_indices(eligible, category)
    except ValueError as exc:
        return {
            "status": "NOT_TRAINABLE",
            "reason": str(exc),
            "price_model": None,
            "price_model_evaluation": None,
            "model_comparison": [],
            "training_metadata": {"schema_version": 1, "category": category},
        }

    train_frame = eligible.iloc[train_idx]
    validation_frame = eligible.iloc[validation_idx]
    test_frame = eligible.iloc[test_idx]
    train_inliers = (
        train_frame.loc[~train_frame["price_outlier_flag"].astype(bool)]
        if "price_outlier_flag" in train_frame else train_frame
    )
    if len(train_inliers) < MIN_TARGET_ROWS:
        return {
            "status": "NOT_TRAINABLE",
            "reason": (
                f"Only {len(train_inliers)} non-outlier training targets remain "
                f"after the training-only outlier filter; at least {MIN_TARGET_ROWS} are required."
            ),
            "price_model": None,
            "price_model_evaluation": None,
            "evaluation_details": {},
            "model_comparison": [],
            "training_metadata": {"schema_version": 1, "category": category},
        }
    train_fit = (
        train_inliers.sample(n=MAX_TRAIN_ROWS, random_state=RANDOM_STATE)
        if len(train_inliers) > MAX_TRAIN_ROWS else train_inliers
    )

    numeric_columns = [
        column for column in feature_columns
        if column in NUMERIC_FEATURE_COLUMNS
    ]
    categorical_columns = [
        column for column in feature_columns if column not in numeric_columns
    ]

    def as_features(part: pd.DataFrame) -> pd.DataFrame:
        return prepare_price_features(part, numeric_columns, categorical_columns)

    # Imputation, scaling and category vocabulary are learned from training only.
    validation_encoder = _build_preprocessor(
        numeric_columns, categorical_columns, n_samples=len(train_fit)
    )
    x_train = validation_encoder.fit_transform(as_features(train_fit))
    x_validation = validation_encoder.transform(as_features(validation_frame))
    y_train = train_fit["price"].astype(float)
    y_validation = validation_frame["price"].astype(float)

    comparisons: list[dict[str, Any]] = []
    candidate_objects = _candidate_models()
    candidate_results: dict[str, Any] = {}
    for model_name, model in candidate_objects.items():
        started = time.perf_counter()
        model.fit(x_train, y_train)
        fit_seconds = time.perf_counter() - started
        started = time.perf_counter()
        prediction = model.predict(x_validation)
        predict_seconds = time.perf_counter() - started
        metrics = regression_metrics(y_validation, prediction)
        comparisons.append({
            "model": model_name,
            **{key: round(value, 6) if value is not None else None for key, value in metrics.items()},
            "validation_rows": int(len(validation_frame)),
            "training_rows": int(len(train_fit)),
            "fit_seconds": round(fit_seconds, 4),
            "prediction_ms_per_row": round(predict_seconds * 1000 / max(len(validation_frame), 1), 6),
        })
        candidate_results[model_name] = (model, metrics)

    selected_name = min(
        candidate_results,
        key=lambda name: (
            candidate_results[name][1]["mae"],
            candidate_results[name][1]["wape"] if candidate_results[name][1]["wape"] is not None else float("inf"),
        ),
    )

    # Refit the chosen model on train + validation; the final test rows remain untouched.
    final_fit = pd.concat([train_frame, validation_frame], axis=0)
    if "price_outlier_flag" in final_fit:
        final_fit = final_fit.loc[~final_fit["price_outlier_flag"].astype(bool)]
    if len(final_fit) > MAX_TRAIN_ROWS:
        final_fit = final_fit.sample(n=MAX_TRAIN_ROWS, random_state=RANDOM_STATE)
    final_encoder = _build_preprocessor(
        numeric_columns, categorical_columns, n_samples=len(final_fit)
    )
    x_final = final_encoder.fit_transform(as_features(final_fit))
    x_test = final_encoder.transform(as_features(test_frame))
    final_model = _candidate_models()[selected_name]
    started = time.perf_counter()
    final_model.fit(x_final, final_fit["price"].astype(float))
    fit_seconds = time.perf_counter() - started
    started = time.perf_counter()
    test_prediction = final_model.predict(x_test)
    prediction_seconds = time.perf_counter() - started

    test_metrics = regression_metrics(test_frame["price"].astype(float), test_prediction)
    median_baseline = float(final_fit["price"].median())
    baseline_prediction = np.full(len(test_frame), median_baseline, dtype=float)
    baseline_metrics = regression_metrics(test_frame["price"].astype(float), baseline_prediction)
    actual_values = test_frame["price"].to_numpy(dtype=float)
    predicted_values = np.asarray(test_prediction, dtype=float)
    residuals = actual_values - predicted_values
    absolute_errors = np.abs(residuals)
    residual_summary = {
        "residual_mean": float(np.mean(residuals)),
        "residual_median": float(np.median(residuals)),
        "residual_std": float(np.std(residuals)),
        "absolute_error_p50": float(np.quantile(absolute_errors, 0.50)),
        "absolute_error_p90": float(np.quantile(absolute_errors, 0.90)),
        "absolute_error_p95": float(np.quantile(absolute_errors, 0.95)),
        "absolute_error_p99": float(np.quantile(absolute_errors, 0.99)),
        "underprediction_rate": float(np.mean(predicted_values < actual_values)),
        "overprediction_rate": float(np.mean(predicted_values > actual_values)),
    }

    q33, q66 = np.quantile(actual_values, [1 / 3, 2 / 3])
    price_band_metrics = {}
    for band, mask in (
        ("low", actual_values <= q33),
        ("mid", (actual_values > q33) & (actual_values <= q66)),
        ("high", actual_values > q66),
    ):
        if mask.any():
            price_band_metrics[band] = {
                **regression_metrics(actual_values[mask], predicted_values[mask]),
                "rows": int(mask.sum()),
            }

    if category in {"flights", "trains", "buses"} and {"origin", "destination"}.issubset(test_frame.columns):
        group_labels = (
            test_frame["origin"].fillna("").astype(str).str.strip()
            + " → "
            + test_frame["destination"].fillna("").astype(str).str.strip()
        )
        group_label_name = "route"
    else:
        group_column = "city" if "city" in test_frame.columns else None
        group_labels = (
            test_frame[group_column].fillna("").astype(str).str.strip()
            if group_column else pd.Series("all", index=test_frame.index)
        )
        group_label_name = "city" if group_column else "group"
    group_metrics = {}
    group_frame = pd.DataFrame({
        "group": group_labels.to_numpy(),
        "actual": actual_values,
        "predicted": predicted_values,
    })
    for group_name, group in group_frame.groupby("group"):
        if not group_name or len(group) < 30:
            continue
        group_metrics[str(group_name)] = {
            **regression_metrics(group["actual"], group["predicted"]),
            "rows": int(len(group)),
        }
    evaluation_details = {
        "residual_summary": residual_summary,
        "price_band_metrics": price_band_metrics,
        "group_metric_name": group_label_name,
        "group_metrics_min_rows": 30,
        "group_metrics": group_metrics,
        "actual_vs_predicted_sample": [
            {
                "row_index": str(index),
                "group": str(group),
                "actual": round(float(actual), 4),
                "predicted": round(float(predicted), 4),
                "residual": round(float(actual - predicted), 4),
                "absolute_error": round(float(abs(actual - predicted)), 4),
            }
            for index, group, actual, predicted in zip(
                test_frame.index[:200], group_labels.iloc[:200],
                actual_values[:200], predicted_values[:200],
            )
        ],
    }

    test_metrics.update({
        "baseline_median_mae": round(baseline_metrics["mae"], 2),
        "beats_median_baseline": bool(test_metrics["mae"] < baseline_metrics["mae"]),
        "train_rows": int(len(train_fit)),
        "validation_rows": int(len(validation_frame)),
        "test_rows": int(len(test_frame)),
        "train_outliers_excluded": int(len(train_frame) - len(train_inliers)),
        "validation_outliers_evaluated": int(
            validation_frame["price_outlier_flag"].astype(bool).sum()
            if "price_outlier_flag" in validation_frame else 0
        ),
        "test_outliers_evaluated": int(
            test_frame["price_outlier_flag"].astype(bool).sum()
            if "price_outlier_flag" in test_frame else 0
        ),
        "training_rows_after_refit": int(len(final_fit)),
        "training_sample_rows": int(len(final_fit)),
        "mae_pct_of_median": round(
            float(test_metrics["mae"]) / max(float(test_frame["price"].median()), 1.0), 4
        ),
        "training_time_seconds": round(fit_seconds, 4),
        "prediction_ms_per_row": round(
            prediction_seconds * 1000 / max(len(test_frame), 1), 6
        ),
    })

    metadata = {
        "schema_version": 2,
        "model_version": "1.2.0",
        "category": category,
        "dataset_fingerprint_sha256": dataset_fingerprint,
        "target_column": "price",
        "feature_columns": feature_columns,
        "numeric_feature_columns": numeric_columns,
        "categorical_feature_columns": categorical_columns,
        "encoded_feature_names": final_encoder.get_feature_names_out().tolist(),
        "training_timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "split": split_info,
        "split_rows": {
            "train_inlier_rows": int(len(train_fit)),
            "train_rows_before_outlier_filter": int(len(train_frame)),
            "validation_rows": int(len(validation_frame)),
            "test_rows": int(len(test_frame)),
        },
        "outlier_policy": {
            "training": "Flagged price outliers excluded from model fitting only.",
            "validation_and_test": "Flagged but otherwise valid positive prices remain in evaluation.",
        },
        "preprocessing": {
            "encoder": "ColumnTransformer(numeric median imputation + scaling; categorical imputation + OneHotEncoder(min_frequency=2))",
            "validation_encoder_fit_scope": "train_only",
            "final_encoder_fit_scope": "train_plus_validation",
            "test_used_for_model_selection": False,
        },
        "random_state": RANDOM_STATE,
    }
    price_model = {
        "encoder": final_encoder,
        "model": final_model,
        "model_name": selected_name,
        "evaluation": test_metrics,
        "feature_columns": feature_columns,
        "numeric_feature_columns": numeric_columns,
        "categorical_feature_columns": categorical_columns,
        "metadata": metadata,
    }
    return {
        "status": "TRAINED",
        "reason": None,
        "price_model": price_model,
        "price_model_evaluation": test_metrics,
        "evaluation_details": evaluation_details,
        "model_comparison": comparisons,
        "training_metadata": metadata,
    }
