"""Raw-source quality audit used before category cleaning and model fitting."""
from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
from travel_planner.date_utils import parse_travel_dates

SUPPORTED_SUFFIXES = {".csv", ".xlsx", ".parquet", ".json"}
CHUNK_SIZE = 50_000


def _audit_chunk(frame: pd.DataFrame, state: dict[str, Any]) -> None:
    if not state["columns"]:
        state["columns"] = [str(column) for column in frame.columns]
        state["dtypes"] = {str(column): str(dtype) for column, dtype in frame.dtypes.items()}
        state["missing_counts"] = {str(column): 0 for column in frame.columns}
        state["seen_hashes"] = set()

    state["rows"] += len(frame)
    for column in frame.columns:
        name = str(column)
        values = frame[column]
        missing = values.isna()
        if pd.api.types.is_object_dtype(values) or pd.api.types.is_string_dtype(values):
            missing = missing | values.astype(str).str.strip().eq("")
        state["missing_counts"][name] += int(missing.sum())

    hashes = pd.util.hash_pandas_object(frame.astype(str), index=False).to_numpy(dtype="uint64")
    seen = state["seen_hashes"]
    for value in hashes:
        key = int(value)
        if key in seen:
            state["duplicate_hash_rows"] += 1
        else:
            seen.add(key)

    for column in frame.columns:
        name = str(column)
        normalized = re.sub(r"[^a-z0-9]+", "_", name.casefold()).strip("_")
        values = frame[column]
        present = values.notna() & values.astype(str).str.strip().ne("")
        if any(token in normalized for token in ("price", "fare", "cost", "fee", "amount")):
            parsed = pd.to_numeric(
                values.astype(str).str.replace(r"[^0-9.-]", "", regex=True),
                errors="coerce",
            )
            state["numeric_parse_failures"][name] = (
                state["numeric_parse_failures"].get(name, 0)
                + int((present & parsed.isna()).sum())
            )
            state["negative_numeric_values"][name] = (
                state["negative_numeric_values"].get(name, 0)
                + int((parsed < 0).sum())
            )
        if "rating" in normalized:
            parsed = pd.to_numeric(values, errors="coerce")
            state["out_of_range_rating_candidates"][name] = (
                state["out_of_range_rating_candidates"].get(name, 0)
                + int((parsed.notna() & ~parsed.between(0, 5)).sum())
            )
        if normalized in {"latitude", "lat", "longitude", "lon", "lng"}:
            parsed = pd.to_numeric(values, errors="coerce")
            low, high = (6, 38) if normalized in {"latitude", "lat"} else (68, 98)
            state["out_of_india_coordinate_candidates"][name] = (
                state["out_of_india_coordinate_candidates"].get(name, 0)
                + int((parsed.notna() & ~parsed.between(low, high)).sum())
            )
        if any(token in normalized for token in ("date", "timestamp", "scraped_at")):
            parsed = parse_travel_dates(values)
            state["invalid_date_candidates"][name] = (
                state["invalid_date_candidates"].get(name, 0)
                + int((present & parsed.isna()).sum())
            )
        if "currency" in normalized:
            unique = set(values.dropna().astype(str).str.strip().tolist())
            state["currency_values"].setdefault(name, set()).update(
                value for value in unique if value
            )


def _empty_audit_state() -> dict[str, Any]:
    return {
        "rows": 0,
        "columns": [],
        "dtypes": {},
        "missing_counts": {},
        "duplicate_hash_rows": 0,
        "seen_hashes": set(),
        "numeric_parse_failures": {},
        "negative_numeric_values": {},
        "out_of_range_rating_candidates": {},
        "out_of_india_coordinate_candidates": {},
        "invalid_date_candidates": {},
        "currency_values": {},
    }


def audit_source_file(path: Path) -> dict[str, Any]:
    path = Path(path)
    state = _empty_audit_state()
    try:
        suffix = path.suffix.casefold()
        if suffix == ".csv":
            last_decode_error = None
            for encoding in ("utf-8", "cp1252", "latin1"):
                state = _empty_audit_state()
                try:
                    for chunk in pd.read_csv(
                        path, low_memory=False, chunksize=CHUNK_SIZE, encoding=encoding
                    ):
                        _audit_chunk(chunk, state)
                    last_decode_error = None
                    break
                except UnicodeDecodeError as exc:
                    last_decode_error = exc
                    state["seen_hashes"].clear()
            if last_decode_error is not None:
                raise last_decode_error
        elif suffix == ".xlsx":
            _audit_chunk(pd.read_excel(path), state)
        elif suffix == ".parquet":
            _audit_chunk(pd.read_parquet(path), state)
        elif suffix == ".json":
            _audit_chunk(pd.read_json(path), state)
        else:
            return {"file": path.name, "status": "unsupported_format"}
        rows = state["rows"]
        missing_pct = {
            column: round(count / rows, 6) if rows else None
            for column, count in state["missing_counts"].items()
        }
        return {
            "file": path.name,
            "status": "audited",
            "rows": rows,
            "columns": state["columns"],
            "dtypes": state["dtypes"],
            "missing_counts": state["missing_counts"],
            "missing_pct": missing_pct,
            "exact_duplicate_hash_rows": state["duplicate_hash_rows"],
            "numeric_parse_failures": state["numeric_parse_failures"],
            "negative_numeric_values": state["negative_numeric_values"],
            "out_of_range_rating_candidates": state["out_of_range_rating_candidates"],
            "out_of_india_coordinate_candidates": state["out_of_india_coordinate_candidates"],
            "invalid_date_candidates": state["invalid_date_candidates"],
            "currency_values": {
                column: sorted(values)[:50]
                for column, values in state["currency_values"].items()
            },
        }
    except Exception as exc:
        return {
            "file": path.name,
            "status": "audit_error",
            "error_type": type(exc).__name__,
        }
    finally:
        state["seen_hashes"].clear()

def audit_category_sources(category: str, raw_root: Path) -> dict[str, Any]:
    folder = Path(raw_root) / category
    if not folder.exists():
        return {"category": category, "files": [], "status": "no_raw_folder"}
    files = sorted(
        path for path in folder.rglob("*")
        if path.is_file() and path.suffix.casefold() in SUPPORTED_SUFFIXES
    )
    audits = [audit_source_file(path) for path in files]
    raw_file_rows = sum(
        int(item.get("rows") or 0)
        for item in audits if item.get("status") == "audited"
    )
    primary_fare_rows = sum(
        int(item.get("rows") or 0)
        for item in audits
        if item.get("status") == "audited"
        and ("price_data" in item.get("file", "").casefold() or "fare" in item.get("file", "").casefold())
    )
    return {
        "category": category,
        "status": "audited",
        "source_file_count": len(files),
        "raw_source_file_rows_total": raw_file_rows,
        "primary_fare_source_rows": primary_fare_rows or None,
        "files": audits,
    }
