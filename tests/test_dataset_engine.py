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

    import joblib
    bundle = joblib.load(models / "hotels.joblib")
    assert bundle["schema_version"] == 2
    assert bundle["metadata"]["schema_version"] == 2
    assert bundle["metadata"]["model_version"] == "1.1.0"
    assert bundle["metadata"]["training_timestamp_utc"]
    assert bundle["metadata"]["dataset_fingerprint_sha256"]
    assert bundle["metadata"]["retrieval_schema"]["text_column"] == "search_text"


def test_food_dataset_keeps_india_only_and_drops_reviewer_personal_fields():
    source = pd.DataFrame([
        {"restaurant_name": "Pune Cafe", "city": "Pune", "country_code": 1, "rating": 4.1, "average_cost_for_two": 600, "reviewer_name": "Private Person", "review": "Nice food"},
        {"restaurant_name": "Dubai Cafe", "city": "Dubai", "country_code": 214, "rating": 4.5, "average_cost_for_two": 900, "reviewer_name": "Another Person", "review": "Good"},
    ])
    cleaned, report = dataset_engine.clean_frame(source, "food")
    assert len(cleaned) == 1
    assert cleaned.iloc[0]["city"] == "Pune"
    assert "reviewer_name" not in cleaned.columns
    assert "review" not in cleaned.columns
    assert report["output_rows"] == 1


def test_bus_fares_and_seat_counts_are_explicitly_historical():
    source = pd.DataFrame([
        {"source": "Pune", "destination": "Mumbai", "operator": "Sample Travels", "bus_type": "AC Sleeper", "departure_time": "22:00", "arrival_time": "05:00", "duration_min": 420, "fare_min": 850, "fare_max": 1200, "rating": 4.2, "seats_available": 12, "total_seats": 36, "scrape_date": "2026-09-25", "service_id": "SVC-1"}
    ])
    cleaned, _ = dataset_engine.clean_frame(source, "buses")
    row = cleaned.iloc[0]
    assert row["origin"] == "Pune"
    assert row["destination"] == "Mumbai"
    assert row["price"] == 850
    assert row["fare_max"] == 1200
    assert row["seats_available_at_scrape"] == 12
    assert "seats_available" not in cleaned.columns
    assert "Historical dataset value" in row["price_label"]


def test_train_fares_keep_class_and_mark_availability_as_historical():
    source = pd.DataFrame([
        {"train_name": "Deccan Express", "train_number": "11007", "from_station_name": "Pune", "to_station_name": "Mumbai", "train_class": "CC", "fare": 450, "availability": "AVAILABLE 42", "distance": 192},
        {"train_name": "Deccan Express", "train_number": "11007", "from_station_name": "Pune", "to_station_name": "Mumbai", "train_class": "2S", "fare": 120, "availability": "AVAILABLE 120", "distance": 192},
    ])
    cleaned, _ = dataset_engine.clean_frame(source, "trains")
    assert len(cleaned) == 2
    assert set(cleaned["category_detail"]) == {"CC", "2S"}
    assert set(cleaned["price"]) == {450, 120}
    assert "availability_at_scrape" in cleaned.columns
    assert "availability" not in cleaned.columns


def test_sightseeing_featured_images_and_map_urls_are_kept_only_when_http():
    source = pd.DataFrame([
        {"Place": "Shaniwar Wada", "City": "Pune", "Address": "Pune, Maharashtra", "Featured Image": "https://images.example.test/shaniwar.jpg", "Bing Maps URL": "https://bing.com/maps?where=shaniwar", "Latitude": 18.5196, "Longitude": 73.8553},
        {"Place": "Unsafe Link Place", "City": "Pune", "Address": "Pune", "Featured Image": "javascript:alert(1)", "Bing Maps URL": "not-a-url", "Latitude": 18.5, "Longitude": 73.8},
    ])
    cleaned, _ = dataset_engine.clean_frame(source, "sightseeing")
    first = cleaned.loc[cleaned["name"] == "Shaniwar Wada"].iloc[0]
    second = cleaned.loc[cleaned["name"] == "Unsafe Link Place"].iloc[0]
    assert first["image_url"].startswith("https://")
    assert first["map_url"].startswith("https://")
    assert second["image_url"] == ""
    assert second["map_url"] == ""

def test_price_parser_handles_currency_ranges_without_concatenating_digits():
    assert dataset_engine._parse_price_value("₹1,200 - ₹2,000") == 1200
    assert dataset_engine._parse_price_value("₹2.5k") == 2500
    assert pd.isna(dataset_engine._parse_price_value("Price on request"))


def test_flight_deduplication_preserves_distinct_departure_dates():
    source = pd.DataFrame([
        {"airline": "IndiGo", "source_city": "Pune", "destination_city": "Goa",
         "flight": "6E123", "departure_date": "2027-01-05", "price": "₹4,500"},
        {"airline": "IndiGo", "source_city": "Pune", "destination_city": "Goa",
         "flight": "6E123", "departure_date": "2027-01-06", "price": "₹4,700"},
    ])
    cleaned, report = dataset_engine.clean_frame(source, "flights")
    assert len(cleaned) == 2
    assert set(cleaned["departure_date"]) == {"2027-01-05", "2027-01-06"}
    assert set(cleaned["price"]) == {4500, 4700}
    assert report["input_rows"] == 2

def test_price_model_is_used_only_as_a_labelled_estimate_when_holdout_error_is_low(tmp_path, monkeypatch):
    raw = tmp_path / "raw"
    processed = tmp_path / "processed"
    models = tmp_path / "models"
    (raw / "hotels").mkdir(parents=True)
    property_types = ["budget", "midscale", "luxury"]
    rows = [
        {
            "hotel_name": f"Central Hotel {index}",
            "city": "Pune",
            "address": "Central",
            "property_type": property_types[index % 3],
            "price": {"budget": 1000, "midscale": 2000, "luxury": 3000}[property_types[index % 3]] + (index % 4) * 5,
            "rating": 4.0,
        }
        for index in range(90)
    ]
    rows.append({
        "hotel_name": "Unpriced Central Hotel",
        "city": "Pune",
        "address": "Central",
        "property_type": "luxury",
        "price": None,
        "rating": 4.0,
    })
    pd.DataFrame(rows).to_csv(raw / "hotels" / "sample.csv", index=False)
    monkeypatch.setattr(dataset_engine, "RAW", raw)
    monkeypatch.setattr(dataset_engine, "PROCESSED", processed)
    monkeypatch.setattr(dataset_engine, "MODELS", models)

    report = dataset_engine.train_category("hotels")
    result = dataset_engine.recommend("hotels", "Central Hotel", city="Pune", limit=100)
    unpriced = next(row for row in result["items"] if row["name"] == "Unpriced Central Hotel")

    assert report["price_model_evaluation"]["mae_pct_of_median"] <= 0.35
    assert unpriced["price"] is None
    assert unpriced["estimated_price"] > 0
    assert unpriced["estimated_price_label"] == "Model estimate; not a live quote"

def test_train_all_isolates_category_failures(monkeypatch):
    def fake_train(category):
        if category == "hotels":
            raise ValueError("bad hotel source")
        return {"category": category, "status": "trained"}

    monkeypatch.setattr(dataset_engine, "train_category", fake_train)
    report = dataset_engine.train_all()

    assert [row["category"] for row in report] == list(dataset_engine.CATEGORIES)
    assert report[0]["status"] == "error"
    assert report[0]["error_type"] == "ValueError"
    assert all(row["status"] == "trained" for row in report[1:])

def test_sightseeing_entrance_fee_and_google_rating_columns_are_mapped():
    source = pd.DataFrame([
        {"Name": "India Gate", "City": "Delhi", "Type": "Memorial",
         "Entrance Fee in INR": 0, "Google review rating": 4.6,
         "Best Time to visit": "Evening", "Weekly Off": "None",
         "time needed to visit in hrs": 0.5},
        {"Name": "Humayun's Tomb", "City": "Delhi", "Type": "Tomb",
         "Entrance Fee in INR": 30, "Google review rating": 4.5,
         "Best Time to visit": "Afternoon", "Weekly Off": "Monday",
         "time needed to visit in hrs": 2.0},
    ])
    cleaned, report = dataset_engine.clean_frame(source, "sightseeing")

    assert set(cleaned["price"]) == {0, 30}
    assert set(cleaned["rating"]) == {4.5, 4.6}
    assert "best_time_to_visit" in cleaned.columns
    assert "weekly_off" in cleaned.columns
    assert set(cleaned["duration"]) == {0.5, 2.0}
    assert report["missing_prices"] == 0
    assert report["missing_ratings"] == 0


def test_train_loader_keeps_all_station_pairs_and_each_class(tmp_path, monkeypatch):
    raw = tmp_path / "raw"
    trains = raw / "trains"
    trains.mkdir(parents=True)
    pd.DataFrame([
        {"trainNumber": "11007", "trainName": "Deccan Express",
         "stationFrom": "PUNE", "stationTo": "MUMBAI", "distance": 192,
         "duration": 210, "timeStamp": "2026-01-01"},
    ]).to_csv(trains / "sample_schedules.csv", index=False)
    pd.DataFrame([
        {"trainNumber": "11007", "fromStnCode": "PUNE", "toStnCode": "LNL",
         "classCode": "2A", "totalFare": 500, "timeStamp": "2026-01-02"},
        {"trainNumber": "11007", "fromStnCode": "PUNE", "toStnCode": "LNL",
         "classCode": "SL", "totalFare": 145, "timeStamp": "2026-01-02"},
        {"trainNumber": "11007", "fromStnCode": "LNL", "toStnCode": "CSMT",
         "classCode": "2A", "totalFare": 400, "timeStamp": "2026-01-02"},
    ]).to_csv(trains / "sample_price_data.csv", index=False)
    monkeypatch.setattr(dataset_engine, "RAW", raw)

    loaded = dataset_engine.load_raw("trains")

    assert len(loaded) == 3
    assert set(zip(loaded["origin"], loaded["destination"])) == {
        ("PUNE", "LNL"), ("LNL", "CSMT")
    }
    assert set(loaded["category"]) == {"2A", "SL"}
    assert loaded["name"].eq("Deccan Express").all()


def test_flight_cabin_class_is_preserved_for_model_features():
    source = pd.DataFrame([
        {"airline": "IndiGo", "source_city": "Pune",
         "destination_city": "Delhi", "flight": "6E101",
         "class": "Economy", "price": 5200},
        {"airline": "Air India", "source_city": "Pune",
         "destination_city": "Delhi", "flight": "AI101",
         "class": "Business", "price": 42000},
    ])
    cleaned, _ = dataset_engine.clean_frame(source, "flights")

    assert set(cleaned["class"]) == {"Economy", "Business"}
    assert set(cleaned["category_detail"]) == {"Economy", "Business"}


def test_food_uses_average_cost_not_price_range_category():
    source = pd.DataFrame([
        {"Restaurant Name": "Pune Thali", "City": "Pune",
         "Country Code": 1, "Average Cost for two": 700,
         "Price range": 2, "Aggregate rating": 4.1},
        {"Restaurant Name": "Dubai Cafe", "City": "Dubai",
         "Country Code": 214, "Average Cost for two": 900,
         "Price range": 3, "Aggregate rating": 4.5},
    ])
    cleaned, _ = dataset_engine.clean_frame(source, "food")

    assert len(cleaned) == 1
    assert cleaned.iloc[0]["price"] == 700
    assert cleaned.iloc[0]["price_range"] == 2


def test_oyo_review_count_is_not_misused_as_hotel_rating(tmp_path, monkeypatch):
    raw = tmp_path / "raw"
    hotels = raw / "hotels"
    hotels.mkdir(parents=True)
    pd.DataFrame([
        {"Hotel_name": "OYO Central", "Price": 1599, "Rating": 624,
         "Discount": "20%"},
    ]).to_csv(hotels / "oyo_hotel_rooms.csv", index=False)
    monkeypatch.setattr(dataset_engine, "RAW", raw)

    loaded = dataset_engine.load_raw("hotels")
    cleaned, _ = dataset_engine.clean_frame(loaded, "hotels")

    assert pd.isna(cleaned.iloc[0]["rating"])
    assert cleaned.iloc[0]["oyo_review_count_source"] == 624


def test_sightseeing_popularity_requires_rating_and_review_evidence():
    source = pd.DataFrame([
        {"Name": "High Review Landmark", "City": "Delhi",
         "Google review rating": 4.8, "Number of google review in lakhs": 1.2,
         "Entrance Fee in INR": 0},
        {"Name": "High Rating Few Reviews", "City": "Delhi",
         "Google review rating": 4.9, "Number of google review in lakhs": 0.001,
         "Entrance Fee in INR": 50},
    ])
    cleaned, _ = dataset_engine.clean_frame(source, "sightseeing")

    popular = cleaned.set_index("name")
    assert bool(popular.loc["High Review Landmark", "is_popular"])
    assert not bool(popular.loc["High Rating Few Reviews", "is_popular"])
    assert popular.loc["High Review Landmark", "price"] == 0



def test_train_loader_preserves_distinct_fare_snapshots(tmp_path, monkeypatch):
    raw = tmp_path / "raw"
    trains = raw / "trains"
    trains.mkdir(parents=True)
    pd.DataFrame([
        {"trainNumber": "11007", "trainName": "Deccan Express",
         "stationFrom": "PUNE", "stationTo": "MUMBAI", "distance": 192,
         "duration": 210, "timeStamp": "2026-01-01"},
    ]).to_csv(trains / "sample_schedules.csv", index=False)
    pd.DataFrame([
        {"trainNumber": "11007", "fromStnCode": "PUNE", "toStnCode": "LNL",
         "classCode": "2A", "totalFare": 500, "timeStamp": "2026-01-02"},
        {"trainNumber": "11007", "fromStnCode": "PUNE", "toStnCode": "LNL",
         "classCode": "2A", "totalFare": 550, "timeStamp": "2026-02-02"},
    ]).to_csv(trains / "sample_price_data.csv", index=False)
    monkeypatch.setattr(dataset_engine, "RAW", raw)

    loaded = dataset_engine.load_raw("trains")

    assert len(loaded) == 2
    assert set(loaded["price"]) == {500, 550}
    assert loaded["fare_snapshot_at"].nunique() == 2
    cleaned, report = dataset_engine.clean_frame(loaded, "trains")
    assert len(cleaned) == 2
    assert report["duplicates_removed"] == 0


def test_route_filter_never_returns_unrelated_bus_routes(tmp_path, monkeypatch):
    raw = tmp_path / "raw"
    processed = tmp_path / "processed"
    models = tmp_path / "models"
    (raw / "buses").mkdir(parents=True)
    pd.DataFrame([
        {"name": "Pune Goa Express", "source": "Pune", "destination": "Goa",
         "operator": "Operator A", "bus_type": "AC Sleeper", "fare_min": 900,
         "fare_max": 1200, "service_id": "SVC-1"},
        {"name": "Pune Mumbai Express", "source": "Pune", "destination": "Mumbai",
         "operator": "Operator B", "bus_type": "AC Sleeper", "fare_min": 700,
         "fare_max": 900, "service_id": "SVC-2"},
    ]).to_csv(raw / "buses" / "sample.csv", index=False)
    monkeypatch.setattr(dataset_engine, "RAW", raw)
    monkeypatch.setattr(dataset_engine, "PROCESSED", processed)
    monkeypatch.setattr(dataset_engine, "MODELS", models)

    dataset_engine.train_category("buses")
    correct = dataset_engine.recommend(
        "buses", "Pune Goa", origin="Pune", destination="Goa", limit=10
    )
    wrong = dataset_engine.recommend(
        "buses", "Pune Goa", origin="Mumbai", destination="Goa", limit=10
    )
    reversed_route = dataset_engine.recommend(
        "buses", "Pune Goa", origin="Goa", destination="Pune", limit=10
    )

    assert [row["name"] for row in correct["items"]] == ["Pune Goa Express"]
    assert wrong["items"] == []
    assert reversed_route["items"] == []


def test_state_name_is_not_misclassified_as_city():
    source = pd.DataFrame([
        {"Name": "State-only Place", "State": "Maharashtra",
         "Entrance Fee in INR": 20}
    ])
    cleaned, _ = dataset_engine.clean_frame(source, "sightseeing")
    assert cleaned.iloc[0]["city"] == ""
    assert cleaned.iloc[0]["state"] == "Maharashtra"



def test_recommend_rejects_artifact_with_wrong_dataset_fingerprint(tmp_path, monkeypatch):
    import joblib

    raw = tmp_path / "raw"
    processed = tmp_path / "processed"
    models = tmp_path / "models"
    (raw / "hotels").mkdir(parents=True)
    pd.DataFrame([
        {"hotel_name": f"Hotel {index}", "city": "Pune",
         "address": f"Area {index}", "price": 1000 + index * 10,
         "property_type": "budget"}
        for index in range(12)
    ]).to_csv(raw / "hotels" / "sample.csv", index=False)
    monkeypatch.setattr(dataset_engine, "RAW", raw)
    monkeypatch.setattr(dataset_engine, "PROCESSED", processed)
    monkeypatch.setattr(dataset_engine, "MODELS", models)

    dataset_engine.train_category("hotels")
    artifact = models / "hotels.joblib"
    bundle = joblib.load(artifact)
    bundle["metadata"]["dataset_fingerprint_sha256"] = "0" * 64
    joblib.dump(bundle, artifact)
    dataset_engine._load_model.cache_clear()

    result = dataset_engine.recommend("hotels", "hotel", city="Pune")

    assert result["status"] == "artifact_incompatible"
    assert result["reason"] == "ValueError"



def test_transport_origin_destination_are_not_copied_into_generic_city():
    source = pd.DataFrame([
        {"airline": "IndiGo", "source_city": "Pune",
         "destination_city": "Goa", "flight": "6E101", "price": 4200}
    ])
    cleaned, _ = dataset_engine.clean_frame(source, "flights")
    assert cleaned.iloc[0]["origin"] == "Pune"
    assert cleaned.iloc[0]["destination"] == "Goa"
    assert cleaned.iloc[0]["city"] == ""


def test_attraction_name_is_not_used_as_city_when_city_is_missing():
    source = pd.DataFrame([
        {"Place": "Gateway of India", "State": "Maharashtra",
         "Entrance Fee in INR": 0}
    ])
    cleaned, _ = dataset_engine.clean_frame(source, "sightseeing")
    assert cleaned.iloc[0]["name"] == "Gateway of India"
    assert cleaned.iloc[0]["city"] == ""
    assert cleaned.iloc[0]["state"] == "Maharashtra"



def test_iso_numeric_country_code_356_is_india_outside_zomato_food_source():
    source = pd.DataFrame([
        {"hotel_name": "Indian Hotel", "city": "Pune", "country_code": 356, "price": 1500},
        {"hotel_name": "Foreign Hotel", "city": "Dubai", "country_code": 784, "price": 2000},
    ])
    cleaned, _ = dataset_engine.clean_frame(source, "hotels")
    assert len(cleaned) == 1
    assert cleaned.iloc[0]["name"] == "Indian Hotel"


def test_blank_country_text_falls_back_to_explicit_country_code():
    source = pd.DataFrame([
        {"hotel_name": "Indian Hotel", "city": "Pune",
         "country": "", "country_code": 356, "price": 1500},
        {"hotel_name": "Foreign Hotel", "city": "Dubai",
         "country": "United Arab Emirates", "country_code": 356, "price": 2000},
    ])
    cleaned, _ = dataset_engine.clean_frame(source, "hotels")
    assert len(cleaned) == 1
    assert cleaned.iloc[0]["name"] == "Indian Hotel"



def test_india_manifest_source_rows_without_country_metadata_are_preserved():
    source = pd.DataFrame([
        {"hotel_name": "Goa Hotel", "city": "Goa", "price": 2500},
        {"hotel_name": "Pune Hotel", "city": "Pune", "price": 1800},
    ])
    cleaned, report = dataset_engine.clean_frame(source, "hotels")
    assert len(cleaned) == 2
    assert report["country_filter_removed"] == 0



def test_oyo_rating_field_is_preserved_as_review_count_not_guest_rating(tmp_path, monkeypatch):
    raw = tmp_path / "raw"
    hotels = raw / "hotels"
    hotels.mkdir(parents=True)
    pd.DataFrame([
        {"Hotel_name": "OYO Pune Stay", "Location": "Pune",
         "Price": 1800, "Rating": 624}
    ]).to_csv(hotels / "OYO_HOTEL_ROOMS.csv", index=False)
    monkeypatch.setattr(dataset_engine, "RAW", raw)

    loaded = dataset_engine.load_raw("hotels")
    cleaned, _ = dataset_engine.clean_frame(loaded, "hotels")

    assert len(cleaned) == 1
    assert pd.isna(cleaned.iloc[0]["rating"])
    assert cleaned.iloc[0]["review_count"] == 624
    assert cleaned.iloc[0]["price"] == 1800



def test_engineered_calendar_features_are_persisted_for_runtime_price_inference(tmp_path, monkeypatch):
    raw = tmp_path / "raw"
    processed = tmp_path / "processed"
    models = tmp_path / "models"
    (raw / "flights").mkdir(parents=True)
    pd.DataFrame([
        {
            "flight_number": f"6E{100 + index}",
            "airline": "IndiGo",
            "origin": "Pune",
            "destination": "Goa",
            "departure_date": date.isoformat(),
            "price": 3000 + index * 20,
            "stops": 0,
            "duration": "1h 10m",
        }
        for index, date in enumerate(pd.date_range("2026-01-01", periods=120))
    ]).to_csv(raw / "flights" / "sample.csv", index=False)
    monkeypatch.setattr(dataset_engine, "RAW", raw)
    monkeypatch.setattr(dataset_engine, "PROCESSED", processed)
    monkeypatch.setattr(dataset_engine, "MODELS", models)

    trained = dataset_engine.train_category("flights")
    persisted = pd.read_parquet(processed / "flights.parquet")
    dataset_engine._load_model.cache_clear()
    dataset_engine._load_processed.cache_clear()
    result = dataset_engine.recommend(
        "flights", "IndiGo Pune Goa", origin="Pune", destination="Goa", limit=5
    )

    assert trained["price_model_status"] == "TRAINED"
    assert {"travel_month", "travel_day_of_week", "travel_season"}.issubset(persisted.columns)
    assert result["status"] != "artifact_incompatible"



def test_food_india_source_code_float_one_is_normalized_correctly():
    source = pd.DataFrame([
        {"name": "Indian Cafe", "city": "Pune", "country_code": 1.0, "price": 500},
        {"name": "Foreign Cafe", "city": "London", "country_code": 826.0, "price": 700},
    ])
    cleaned, report = dataset_engine.clean_frame(source, "food")
    assert len(cleaned) == 1
    assert cleaned.iloc[0]["name"] == "Indian Cafe"
    assert report["country_filter_removed"] == 1


def test_load_raw_discovers_supported_files_in_nested_category_directories(tmp_path, monkeypatch):
    nested = tmp_path / "raw" / "hotels" / "download" / "nested"
    nested.mkdir(parents=True)
    pd.DataFrame([
        {"hotel_name": "Nested Hotel", "city": "Pune", "price": 1500}
    ]).to_csv(nested / "HOTELS.CSV", index=False)
    monkeypatch.setattr(dataset_engine, "RAW", tmp_path / "raw")

    loaded = dataset_engine.load_raw("hotels")

    assert len(loaded) == 1
    assert loaded.iloc[0]["name"] == "Nested Hotel"



def test_parquet_persistence_preserves_mixed_optional_discount_metadata(tmp_path):
    source = pd.DataFrame({
        "name": ["Hotel A", "Hotel B", "Hotel C"],
        "price": [1800, 2200, 2500],
        "discount": [65, "65%", "Flat ₹500"],
        "discount_percentage": [65.0, "65%", None],
    })
    safe = dataset_engine._prepare_parquet_frame(source)
    path = tmp_path / "hotels.parquet"
    safe.to_parquet(path, index=False)
    loaded = pd.read_parquet(path)

    assert loaded["discount"].tolist() == ["65", "65%", "Flat ₹500"]
    assert loaded["price"].tolist() == [1800, 2200, 2500]

def test_recommend_rejects_unsupported_artifact_metadata_schema(tmp_path, monkeypatch):
    import joblib

    raw = tmp_path / "raw"
    processed = tmp_path / "processed"
    models = tmp_path / "models"
    (raw / "hotels").mkdir(parents=True)
    pd.DataFrame([
        {
            "hotel_name": f"Schema Hotel {index}",
            "city": "Pune",
            "address": f"Area {index}",
            "price": 1200 + index * 25,
        }
        for index in range(15)
    ]).to_csv(raw / "hotels" / "sample.csv", index=False)
    monkeypatch.setattr(dataset_engine, "RAW", raw)
    monkeypatch.setattr(dataset_engine, "PROCESSED", processed)
    monkeypatch.setattr(dataset_engine, "MODELS", models)

    dataset_engine.train_category("hotels")
    artifact = models / "hotels.joblib"
    bundle = joblib.load(artifact)
    bundle["metadata"]["schema_version"] = 999
    joblib.dump(bundle, artifact)
    dataset_engine._load_model.cache_clear()

    result = dataset_engine.recommend("hotels", "hotel", city="Pune")

    assert result["status"] == "artifact_incompatible"
    assert result["reason"] == "ValueError"

def test_recommend_reports_missing_model_artifact_without_fabricating_results(tmp_path, monkeypatch):
    processed = tmp_path / "processed"
    models = tmp_path / "models"
    processed.mkdir()
    models.mkdir()
    pd.DataFrame([
        {"name": "Example Hotel", "city": "Pune", "search_text": "example hotel pune"}
    ]).to_parquet(processed / "hotels.parquet", index=False)
    monkeypatch.setattr(dataset_engine, "PROCESSED", processed)
    monkeypatch.setattr(dataset_engine, "MODELS", models)

    result = dataset_engine.recommend("hotels", "hotel", city="Pune")

    assert result["status"] == "dataset_missing"
    assert result["items"] == []


def test_recommend_rejects_price_feature_schema_missing_from_dataset(tmp_path, monkeypatch):
    import joblib

    raw = tmp_path / "raw"
    processed = tmp_path / "processed"
    models = tmp_path / "models"
    (raw / "hotels").mkdir(parents=True)
    pd.DataFrame([
        {
            "hotel_name": f"Feature Hotel {index}",
            "city": "Pune",
            "address": f"Area {index}",
            "property_type": "budget" if index % 2 else "premium",
            "price": 1000 + index * 40,
        }
        for index in range(100)
    ]).to_csv(raw / "hotels" / "sample.csv", index=False)
    monkeypatch.setattr(dataset_engine, "RAW", raw)
    monkeypatch.setattr(dataset_engine, "PROCESSED", processed)
    monkeypatch.setattr(dataset_engine, "MODELS", models)

    trained = dataset_engine.train_category("hotels")
    assert trained["price_model_status"] == "TRAINED"
    artifact = models / "hotels.joblib"
    bundle = joblib.load(artifact)
    bundle["price_model"]["feature_columns"] = ["missing_feature"]
    bundle["metadata"]["feature_schema"] = ["missing_feature"]
    joblib.dump(bundle, artifact)
    dataset_engine._load_model.cache_clear()

    result = dataset_engine.recommend("hotels", "hotel", city="Pune")

    assert result["status"] == "artifact_incompatible"
    assert result["reason"] == "price_feature_schema_mismatch"




def test_clean_frame_preserves_price_relevant_hotel_and_bus_attributes():
    hotel_source = pd.DataFrame([{
        "hotel_name": "Pune Central Hotel",
        "city": "Pune",
        "state": "Maharashtra",
        "hotel_brand": "Example Group",
        "hotel_category": "Business",
        "room_count": 80,
        "image_count": 12,
        "latitude": 18.52,
        "longitude": 73.85,
        "price": 2400,
    }])
    hotels, _ = dataset_engine.clean_frame(hotel_source, "hotels")
    assert hotels.loc[0, "state"] == "Maharashtra"
    assert hotels.loc[0, "hotel_brand"] == "Example Group"
    assert hotels.loc[0, "hotel_category"] == "Business"
    assert hotels.loc[0, "room_count"] == 80

    bus_source = pd.DataFrame([{
        "name": "Pune-Goa Express",
        "source": "Pune",
        "destination": "Goa",
        "operator": "Example Travels",
        "bus_type": "AC Sleeper",
        "bus_class": "Premium",
        "operator_grp": "Private",
        "is_govt": False,
        "days_to_departure": 12,
        "day_of_week": 5,
        "is_weekend_dep": True,
        "is_festival": False,
        "dep_slot": "Night",
        "duration_hrs": 10.5,
        "num_reviews": 120,
        "service_key": "PUN-GOI-001",
        "fare": 1400,
    }])
    buses, _ = dataset_engine.clean_frame(bus_source, "buses")
    assert buses.loc[0, "bus_class"] == "Premium"
    assert buses.loc[0, "operator_grp"] == "Private"
    assert buses.loc[0, "days_to_departure"] == 12
    assert buses.loc[0, "dep_slot"] == "Night"
    assert buses.loc[0, "service_key"] == "PUN-GOI-001"
