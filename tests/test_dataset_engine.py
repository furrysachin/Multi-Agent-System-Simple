import pandas as pd

from travel_planner import dataset_engine


def test_clean_frame_removes_missing_names_and_duplicates():
    source = pd.DataFrame([
        {"hotel_name": "Sea View", "city": "Goa", "address": "Baga", "price": "2500", "rating": "4.2"},
        {"hotel_name": "Sea View", "city": "Goa", "address": "Baga", "price": "2500", "rating": "4.2"},
        {"hotel_name": None, "city": "Goa", "address": "Calangute", "price": "1200", "rating": "4.0"},
        {"hotel_name": "Bad Rating", "city": "Goa", "address": "Candolim", "price": "-10", "rating": "8.0"},
    ])
    cleaned, report = dataset_engine.clean_frame(source, "hotels")
    assert len(cleaned) == 2
    assert report["missing_names_removed"] == 1
    assert report["duplicates_removed"] == 1
    assert cleaned.loc[cleaned["name"] == "Bad Rating", "price"].isna().all()
    assert cleaned.loc[cleaned["name"] == "Bad Rating", "rating"].isna().all()


def test_category_model_trains_and_returns_only_dataset_rows(tmp_path, monkeypatch):
    raw = tmp_path / "raw"
    processed = tmp_path / "processed"
    models = tmp_path / "models"
    (raw / "hotels").mkdir(parents=True)
    pd.DataFrame([
        {"hotel_name": "Baga Beach Stay", "city": "Goa", "address": "Baga", "price": 1800, "rating": 4.1},
        {"hotel_name": "Calangute Inn", "city": "Goa", "address": "Calangute", "price": 2100, "rating": 4.0},
        {"hotel_name": "Candolim Rooms", "city": "Goa", "address": "Candolim", "price": 2300, "rating": 4.3},
    ]).to_csv(raw / "hotels" / "sample.csv", index=False)
    monkeypatch.setattr(dataset_engine, "RAW", raw)
    monkeypatch.setattr(dataset_engine, "PROCESSED", processed)
    monkeypatch.setattr(dataset_engine, "MODELS", models)

    report = dataset_engine.train_category("hotels")
    result = dataset_engine.recommend("hotels", "beach hotel", city="Goa", limit=3)

    assert report["status"] == "trained"
    assert result["status"] == "dataset_results"
    assert len(result["items"]) == 3
    assert all(row["source"] == "local_dataset" for row in result["items"])
    assert all(row["price_type"] == "historical_dataset_value" for row in result["items"])
