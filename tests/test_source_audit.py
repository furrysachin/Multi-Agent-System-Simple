import pandas as pd

from travel_planner.source_audit import audit_source_file, audit_category_sources


def test_raw_source_audit_reports_duplicates_missing_invalid_values_and_dates(tmp_path):
    path = tmp_path / "sample.csv"
    pd.DataFrame([
        {"name": "A", "price": 100, "rating": 4.2, "latitude": 18.5,
         "longitude": 73.8, "departure_date": "2026-01-01", "currency": "INR",
         "image_url": "https://example.test/a.jpg"},
        {"name": "A", "price": 100, "rating": 4.2, "latitude": 18.5,
         "longitude": 73.8, "departure_date": "2026-01-01", "currency": "INR",
         "image_url": "https://example.test/a.jpg"},
        {"name": "B", "price": -10, "rating": 8, "latitude": 50,
         "longitude": 120, "departure_date": "not-a-date", "currency": None,
         "image_url": ""},
    ]).to_csv(path, index=False)

    result = audit_source_file(path)

    assert result["status"] == "audited"
    assert result["rows"] == 3
    assert result["exact_duplicate_hash_rows"] == 1
    assert result["negative_numeric_values"]["price"] == 1
    assert result["out_of_range_rating_candidates"]["rating"] == 1
    assert result["out_of_india_coordinate_candidates"]["latitude"] == 1
    assert result["out_of_india_coordinate_candidates"]["longitude"] == 1
    assert result["invalid_date_candidates"]["departure_date"] == 1
    assert result["missing_counts"]["image_url"] == 1
    assert result["currency_values"]["currency"] == ["INR"]


def test_category_source_audit_reports_each_raw_file(tmp_path):
    folder = tmp_path / "raw" / "buses"
    folder.mkdir(parents=True)
    pd.DataFrame([
        {"source": "Pune", "destination": "Goa", "fare_min": 900},
        {"source": "Pune", "destination": "Goa", "fare_min": 900},
    ]).to_csv(folder / "bus_fares.csv", index=False)

    result = audit_category_sources("buses", tmp_path / "raw")

    assert result["status"] == "audited"
    assert result["source_file_count"] == 1
    assert result["raw_source_file_rows_total"] == 2
    assert result["primary_fare_source_rows"] == 2
    assert result["files"][0]["exact_duplicate_hash_rows"] == 1



def test_source_audit_handles_nested_json_and_non_utf8_csv(tmp_path):
    json_path = tmp_path / "nested.json"
    json_path.write_text(
        '[{"name":"Place A","tags":["museum","heritage"]},'
        '{"name":"Place B","tags":["beach"]}]',
        encoding="utf-8",
    )
    csv_path = tmp_path / "legacy.csv"
    pd.DataFrame([{"name": "Café", "fare": 100}]).to_csv(
        csv_path, index=False, encoding="latin1"
    )

    json_result = audit_source_file(json_path)
    csv_result = audit_source_file(csv_path)

    assert json_result["status"] == "audited"
    assert json_result["rows"] == 2
    assert csv_result["status"] == "audited"
    assert csv_result["rows"] == 1
