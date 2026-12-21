"""Offline, dataset-only travel recommendation engine. No runtime travel APIs."""
from __future__ import annotations
import re
import os
from pathlib import Path
from functools import lru_cache
import json
from typing import Any
import joblib
import numpy as np
import pandas as pd
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.neighbors import NearestNeighbors
from sklearn.ensemble import RandomForestRegressor
from sklearn.model_selection import train_test_split
from sklearn.metrics import mean_absolute_error, mean_squared_error
from sklearn.preprocessing import OneHotEncoder

ROOT=Path(__file__).resolve().parents[1]
DATA_ROOT=Path(os.getenv("TRAVEL_DATA_DIR", str(ROOT/"data"))).expanduser().resolve()
RAW=DATA_ROOT/"raw"; PROCESSED=DATA_ROOT/"processed"; MODELS=DATA_ROOT/"models"/"travel"
CATEGORIES=("hotels","flights","trains","buses","food","sightseeing")
ALIASES={
"name":["name","hotel_name","property_name","restaurant_name","train_name","trainname","place_name","place","attraction","bus_name","operator","bus_type","route_name","route","airline","cab_type","vehicle_type","service_type","title"],
"city":["city","city_y","destination_city","source_city","location_city","place","state"],
"location":["address","locality","location","area","destination","station_name","source_station","destination_station","pickup_location"],
"price":["price","fare","ticket_price","entry_fee","entrance_fee","admission_fee","cost","approx_cost_for_two","average_cost_for_two","price_per_night","hotel_price","avg_price","fare_amount","fare_inr","fare_min","fare_max","total_fare","totalfare","base_fare","basefare","amount"],
"rating":["rating","aggregate_rating","review_scores_rating","site_review_rating","star_rating","hotel_rating","hotel_star_rating"],
"latitude":["latitude","lat"],"longitude":["longitude","lon","lng"],
"map_url":["map_url","bing_maps_url","maps_url","map_of_place"],
"image_url":["image_url","imageurl","image_link","featured_image","image","photo","photo_url","thumbnail","picture","image_of_place"],
"booking_url":["booking_url","url","website","link","pageurl","property_url","property_page_url"],
"category":["category","type","cuisine","cuisines","amenities","hotel_facilities","bus_type","description","hotel_description","features","transport_type","class","train_class","class_name"],
"origin":["origin","source_city","from_city","departure_city","source","from_station_name","source_station_name","station_from","stationfrom","fromstncode"],"destination":["destination","destination_city","to_city","arrival_city","drop_location","to_station_name","destination_station_name","station_to"],
"operator":["operator","airline","bus_operator","carrier"],"departure_time":["departure_time","departure"],"arrival_time":["arrival_time","arrival"],
"duration":["duration","duration_min","time_taken","travel_duration"],"stops":["stops","number_of_stops","stop_count"],"train_number":["train_number","train_no","trainnumber"],"flight_number":["flight_number","flight","flight_no"]}
def _map_columns(columns):
    normalized={re.sub(r"[^a-z0-9]+","_",str(c).strip().lower()).strip("_"):str(c) for c in columns}
    return {target:normalized[key] for target,choices in ALIASES.items() for key in [next((re.sub(r"[^a-z0-9]+","_",v).strip("_") for v in choices if re.sub(r"[^a-z0-9]+","_",v).strip("_") in normalized),None)] if key}

def load_raw(category):
    folder = RAW / category
    if not folder.exists():
        return pd.DataFrame()

    def read_file(path, usecols=None):
        suffix = path.suffix.lower()
        if suffix == ".csv":
            try:
                return pd.read_csv(
                    path, low_memory=False, encoding="utf-8", usecols=usecols
                )
            except UnicodeDecodeError:
                try:
                    return pd.read_csv(
                        path, low_memory=False, encoding="cp1252", usecols=usecols
                    )
                except UnicodeDecodeError:
                    return pd.read_csv(
                        path, low_memory=False, encoding="latin1", usecols=usecols
                    )
        if suffix == ".xlsx":
            return pd.read_excel(path)
        if suffix == ".parquet":
            return pd.read_parquet(path)
        if suffix == ".json":
            return pd.read_json(path)
        return pd.DataFrame()

    # Train schedules and fares must be joined by train AND route.
    if category == "trains":
        schedule_files = list(folder.glob("*schedules.csv"))
        fare_files = list(folder.glob("*price_data.csv"))

        if schedule_files and fare_files:
            schedules = read_file(schedule_files[0])
            fares = read_file(fare_files[0])

            required_schedule = {
                "trainNumber", "trainName", "stationFrom", "stationTo"
            }
            required_fares = {
                "trainNumber", "fromStnCode", "toStnCode",
                "classCode", "totalFare"
            }

            if not required_schedule.issubset(schedules.columns):
                raise ValueError("Train schedule dataset is missing required columns.")
            if not required_fares.issubset(fares.columns):
                raise ValueError("Train fare dataset is missing required columns.")

            for frame, columns in (
                (schedules, ["trainNumber", "stationFrom", "stationTo"]),
                (fares, ["trainNumber", "fromStnCode", "toStnCode"]),
            ):
                for column in columns:
                    frame[column] = frame[column].astype(str).str.strip().str.upper()

            fares["timeStamp"] = pd.to_datetime(
                fares.get("timeStamp"), errors="coerce"
            )
            fare_keys = [
                "trainNumber", "fromStnCode", "toStnCode", "classCode"
            ]
            fares = fares.sort_values("timeStamp").drop_duplicates(
                subset=fare_keys, keep="last"
            )

            merged = schedules.merge(
                fares,
                left_on=["trainNumber", "stationFrom", "stationTo"],
                right_on=["trainNumber", "fromStnCode", "toStnCode"],
                how="left",
                suffixes=("", "_fare"),
            )

            result = pd.DataFrame(index=merged.index)
            result["name"] = merged["trainName"]
            result["train_number"] = merged["trainNumber"]
            result["origin"] = merged["stationFrom"]
            result["destination"] = merged["stationTo"]
            result["city"] = ""
            result["location"] = (
                merged["stationFrom"].fillna("").astype(str)
                + " ? "
                + merged["stationTo"].fillna("").astype(str)
            )
            result["price"] = pd.to_numeric(
                merged["totalFare"], errors="coerce"
            )
            result["category"] = merged["classCode"].fillna("")
            result["distance"] = pd.to_numeric(
                merged.get("distance"), errors="coerce"
            )
            result["duration"] = pd.to_numeric(
                merged.get("duration"), errors="coerce"
            )
            result["availability"] = merged.get("availability")
            result["fare_snapshot_at"] = merged.get("timeStamp_fare")
            result["schedule_snapshot_at"] = merged.get("timeStamp")
            result["image_url"] = ""
            result["booking_url"] = ""
            result["map_url"] = ""
            return result

        print("Train schedule/fare files not both found; using available files.")

    # Sightseeing: Excel sheets are the master place records.
    # Review CSV is aggregated separately; reviewer names are never place names.
    if category == "sightseeing":
        master_frames = []

        for path in folder.glob("*.xlsx"):
            frame = read_file(path)
            if frame.empty or "name" not in frame.columns:
                continue

            stem = path.stem.casefold()
            if "pune" in stem:
                city = "Pune"
            elif "mumbai" in stem:
                city = "Mumbai"
            else:
                city = "Maharashtra"

            master = pd.DataFrame()
            master["name"] = frame["name"]
            master["city"] = city
            master["location"] = frame.get(
                "address", pd.Series("", index=frame.index)
            )
            master["rating"] = frame.get(
                "rating", pd.Series(np.nan, index=frame.index)
            )
            master["latitude"] = frame.get(
                "latitude", pd.Series(np.nan, index=frame.index)
            )
            master["longitude"] = frame.get(
                "longitude", pd.Series(np.nan, index=frame.index)
            )
            master["map_url"] = frame.get(
                "map_of_place", pd.Series("", index=frame.index)
            )

            master["latitude"] = pd.to_numeric(
                master["latitude"], errors="coerce"
            )
            master["longitude"] = pd.to_numeric(
                master["longitude"], errors="coerce"
            )

            map_urls = master["map_url"].fillna("").astype(str)
            map_lat = pd.to_numeric(
                map_urls.str.extract(r"!3d(-?\d+(?:\.\d+)?)", expand=False),
                errors="coerce",
            )
            map_lon = pd.to_numeric(
                map_urls.str.extract(r"!4d(-?\d+(?:\.\d+)?)", expand=False),
                errors="coerce",
            )
            master["latitude"] = master["latitude"].fillna(map_lat)
            master["longitude"] = master["longitude"].fillna(map_lon)

            master["image_url"] = frame.get(
                "image_of_place", pd.Series("", index=frame.index)
            )
            master["category"] = frame.get(
                "type", pd.Series("attraction", index=frame.index)
            )
            master["review_count_source"] = frame.get(
                "total_reviews", pd.Series(np.nan, index=frame.index)
            )
            master_frames.append(master)

        # Aggregate the large review dataset using only the required columns.
        review_files = list(folder.glob("*Review_db.csv"))
        if master_frames and review_files:
            reviews = read_file(
                review_files[0], usecols=["Place", "Rating"]
            )
            reviews["place_key"] = (
                reviews["Place"].fillna("").astype(str)
                .str.casefold().str.replace(r"\s+", " ", regex=True).str.strip()
            )
            reviews["Rating"] = pd.to_numeric(
                reviews["Rating"], errors="coerce"
            )
            reviews = reviews[reviews["place_key"].ne("")]
            reviews = reviews[reviews["Rating"].between(0, 5)]

            review_stats = reviews.groupby("place_key").agg(
                review_rating=("Rating", "mean"),
                review_count=("Rating", "count"),
            ).reset_index()

            for index, master in enumerate(master_frames):
                master["place_key"] = (
                    master["name"].fillna("").astype(str)
                    .str.casefold().str.replace(r"\s+", " ", regex=True).str.strip()
                )
                master = master.merge(review_stats, on="place_key", how="left")
                master = master.drop(columns=["place_key"])
                master_frames[index] = master

        # Include other sightseeing files, but never concatenate the raw review rows.
        for path in folder.glob("*"):
            if path.suffix.lower() not in {".csv", ".parquet", ".json"}:
                continue
            if "review_db" in path.name.casefold():
                continue

            frame = read_file(path)
            if frame.empty:
                continue

            mapping = _map_columns(frame.columns)
            rename_map = {
                source: target for target, source in mapping.items()
                if source in frame.columns
            }
            frame = frame.rename(columns=rename_map)
            if "city" not in frame.columns:
                frame["city"] = ""
            master_frames.append(frame)

        return (
            pd.concat(master_frames, ignore_index=True, sort=False)
            if master_frames else pd.DataFrame()
        )

    files = [
        *folder.glob("*.csv"),
        *folder.glob("*.parquet"),
        *folder.glob("*.json"),
        *folder.glob("*.xlsx"),
    ]
    frames = []

    for path in files:
        try:
            frame = read_file(path)
            if frame.empty:
                continue

            mapping = _map_columns(frame.columns)
            rename_map = {
                source: target for target, source in mapping.items()
                if source in frame.columns
            }
            frame = frame.rename(columns=rename_map)
            frames.append(frame)

        except (ValueError, OSError, UnicodeDecodeError, ImportError) as exc:
            print(f"Skipping unreadable dataset {path.name}: {exc}")

    return pd.concat(frames, ignore_index=True, sort=False) if frames else pd.DataFrame()

def clean_frame(frame,category):
    if frame.empty: return pd.DataFrame(),{"input_rows":0,"output_rows":0}
    mapping=_map_columns(frame.columns); out=pd.DataFrame(index=frame.index)
    for field,source in mapping.items(): out[field]=frame[source]
    extras={
        "hotels":["property_id","hotel_brand","hotel_star_rating","site_review_count","property_type","room_type","room_area","image_count","guest_recommendation"],
        "flights":["flight","class","days_left","departure_date","route","additional_info"],
        "trains":["train_no","train_type","train_class","class_name","from_station_name","to_station_name","from_station_code","to_station_code","distance","running_days","classes","availability","seat_availability","availability_status","available_seats","journey_date","scraped_at","base_fare","reservation_charge","superfast_charge","tatkal_charge","gst","fare_snapshot_at","schedule_snapshot_at"],
        "buses":["bus_type","is_ac","is_sleeper","departure_date","scrape_date","duration_min","fare_max","num_reviews","seats_available","total_seats","via","service_id"],
        "food":["country_code","country","cuisines","average_cost_for_two","approx_cost_for_two","votes","online_order","table_booking","restaurant_type","price_range"],
        "sightseeing":["place","entry_fee","review_count","review_rating","review_count_source","visit_duration","state","Google review rating","Number of google review in lakhs"],
    }
    lookup={re.sub(r"[^a-z0-9]+","_",str(col).strip().lower()).strip("_"):str(col) for col in frame.columns}
    for extra in extras.get(category,[]):
        key=re.sub(r"[^a-z0-9]+","_",extra).strip("_")
        if key in lookup and extra not in out: out[extra]=frame[lookup[key]]
    for field in ("name","city","location","category","image_url","booking_url","map_url"):
        if field not in out: out[field]=""
        out[field]=out[field].fillna("").astype(str).str.strip()
    for field in ("price", "rating", "latitude", "longitude"):
        if field not in out:
            out[field] = np.nan

    for field in ("price", "rating"):
        out[field] = pd.to_numeric(
            out[field].astype(str).str.replace(r"[^0-9.\-]", "", regex=True),
            errors="coerce",
        )

    # Coordinates must be strictly numeric; never extract digits from IDs.
    for field in ("latitude", "longitude"):
        out[field] = pd.to_numeric(out[field], errors="coerce")

    for field in ("review_rating", "review_count",
                  "review_count_source", "Google review rating",
                  "Number of google review in lakhs"):
        if field in out:
            out[field] = pd.to_numeric(out[field], errors="coerce")

    if "review_rating" in out:
        out.loc[~out["review_rating"].between(0, 5), "review_rating"] = np.nan

    if "review_count" in out:
        out.loc[out["review_count"] < 0, "review_count"] = np.nan

    # The source's total_reviews field contains negative values;
    # retain only non-negative source counts.
    if "review_count_source" in out:
        out.loc[out["review_count_source"] < 0, "review_count_source"] = np.nan
    if category=="food":
        if "country_code" in out:
            out=out[pd.to_numeric(out["country_code"],errors="coerce").eq(1)]
        elif "country" in out:
            out=out[out["country"].astype(str).str.casefold().eq("india")]
    for url_field in ("image_url","booking_url","map_url"):
        out[url_field]=out[url_field].where(out[url_field].str.match(r"^https?://",case=False,na=False),"")
    start=len(out); out["name"]=out["name"].str.replace(r"\s+"," ",regex=True)
    out=out[out.name.ne("")]; missing_names=start-len(out)
    if "seats_available" in out:
        out["seats_available_at_scrape"]=out.pop("seats_available")
    if "total_seats" in out:
        out["total_seats_at_scrape"]=out.pop("total_seats")
    for availability_field in ("availability","seat_availability","availability_status","available_seats"):
        if availability_field in out:
            out[f"{availability_field}_at_scrape"]=out.pop(availability_field)
    out["category_detail"]=out["category"]
    out["category"]={"hotels":"hotel","flights":"flight","trains":"train","buses":"bus","food":"restaurant","sightseeing":"attraction"}[category]
    out.loc[~out.rating.between(0,5),"rating"]=np.nan
    out.loc[~out.latitude.between(6,38),"latitude"]=np.nan
    out.loc[~out.longitude.between(68,98),"longitude"]=np.nan

    # Recover missing or invalid coordinates from each row's own Maps URL.
    if "map_url" in out:
        map_urls = out["map_url"].fillna("").astype(str)

        map_lat = pd.to_numeric(
            map_urls.str.extract(r"!3d(-?\d+(?:\.\d+)?)", expand=False),
            errors="coerce",
        )
        map_lon = pd.to_numeric(
            map_urls.str.extract(r"!4d(-?\d+(?:\.\d+)?)", expand=False),
            errors="coerce",
        )

        out["latitude"] = out["latitude"].fillna(map_lat)
        out["longitude"] = out["longitude"].fillna(map_lon)

        out.loc[~out["latitude"].between(6, 38), "latitude"] = np.nan
        out.loc[~out["longitude"].between(68, 98), "longitude"] = np.nan
    out.loc[out.price<=0,"price"]=np.nan
    values=out.price.dropna()
    if len(values)>=20:
        q1,q3=values.quantile([.25,.75]); spread=q3-q1
        if spread>0: out.loc[(out.price<max(0,q1-3*spread))|(out.price>q3+3*spread),"price"]=np.nan
    before=len(out); key=(out.name.str.casefold()+"|"+out.city.str.casefold()+"|"+out.location.str.casefold()+"|"+out.get("origin",pd.Series("",index=out.index)).fillna("").astype(str).str.casefold()+"|"+out.get("destination",pd.Series("",index=out.index)).fillna("").astype(str).str.casefold()+"|"+out.get("train_number",pd.Series("",index=out.index)).fillna("").astype(str)+"|"+out.get("flight_number",pd.Series("",index=out.index)).fillna("").astype(str)+"|"+out.get("category_detail",pd.Series("",index=out.index)).fillna("").astype(str))
    out=out.loc[~key.duplicated()].copy()
    out["category_name"]=category; out["price_label"]="Historical dataset value — not a live quote"
    search_fields=[c for c in ("name","city","location","locality","state","province","category","category_detail","hotel_facilities","room_type","property_type","hotel_description","cuisines","bus_type","fare_min","fare_max","via","service_id","origin","destination","operator","train_number","flight_number","departure_time","arrival_time","duration","stops","flight","days_left","departure_date","journey_date","train_type","classes","entry_fee","vehicle_type","pickup_location","drop_location","surge_multiplier") if c in out]
    out["search_text"] = [
        " ".join(str(value) for value in row if pd.notna(value)).casefold().strip()
        for row in out[search_fields].itertuples(index=False, name=None)
    ]
    return out.reset_index(drop=True),{"input_rows":start,"output_rows":len(out),"missing_names_removed":missing_names,"duplicates_removed":before-len(out),"missing_prices":int(out.price.isna().sum()),"missing_ratings":int(out.rating.isna().sum()),"missing_coordinates":int((out.latitude.isna()|out.longitude.isna()).sum())}
def train_category(category):
    if category not in CATEGORIES: raise ValueError(f"Unknown category: {category}")
    frame,stats=clean_frame(load_raw(category),category)
    if frame.empty: return {"category":category,"status":"no_dataset","cleaning":stats}
    PROCESSED.mkdir(parents=True,exist_ok=True); MODELS.mkdir(parents=True,exist_ok=True)
    frame.to_parquet(PROCESSED/f"{category}.parquet",index=False)
    vectorizer=TfidfVectorizer(ngram_range=(1,2),max_features=20000,dtype=np.float32,sublinear_tf=True)
    matrix=vectorizer.fit_transform(frame.search_text.fillna("").tolist())
    ranker=NearestNeighbors(metric="cosine",algorithm="brute").fit(matrix)
    price_rows=frame.dropna(subset=["price"]); price_model=None
    if len(price_rows)>=30:
        # Bound supervised price training to keep memory predictable on an 8 GB laptop.
        sample=price_rows.sample(n=min(50000,len(price_rows)),random_state=42)
        encoder=OneHotEncoder(handle_unknown="ignore",sparse_output=True)
        price_features={
            "hotels":["city","location","property_type","room_type","hotel_star_rating"],
            "flights":["origin","destination","operator","flight_number","category_detail","stops","departure_time","arrival_time","duration","days_left"],
            "trains":["origin","destination","train_number","category_detail","distance","train_type"],
            "buses":["origin","destination","operator","category_detail","departure_time","arrival_time","duration"],
            "food":["city","location","category_detail"],
            "sightseeing":["city","location","category_detail"],
        }[category]
        feature_columns=[column for column in price_features if column in sample.columns] or ["category"]
        feature_frame=sample[feature_columns].fillna("").astype(str)
        features=encoder.fit_transform(feature_frame)
        x_train,x_test,y_train,y_test=train_test_split(features,sample.price,test_size=0.2,random_state=42)
        model_args={"n_estimators":60,"max_depth":18,"min_samples_leaf":3,"max_features":"sqrt","n_jobs":1,"random_state":42}
        evaluator=RandomForestRegressor(**model_args).fit(x_train,y_train)
        predicted=evaluator.predict(x_test)
        metrics={"mae":round(float(mean_absolute_error(y_test,predicted)),2),"rmse":round(float(mean_squared_error(y_test,predicted)**0.5),2),"test_rows":len(y_test),"training_sample_rows":len(sample)}
        final_model=RandomForestRegressor(**model_args).fit(features,sample.price)
        price_model={"encoder":encoder,"model":final_model,"evaluation":metrics}
    joblib.dump({"category":category,"vectorizer":vectorizer,"ranker":ranker,"rows":len(frame),"price_model":price_model},MODELS/f"{category}.joblib",compress=3)
    _load_processed.cache_clear()
    return {"category":category,"status":"trained","rows":len(frame),"cleaning":stats,"price_model_evaluation":(price_model or {}).get("evaluation") }
def train_all(): return [train_category(c) for c in CATEGORIES]
@lru_cache(maxsize=7)
def _load_processed(category):
    return pd.read_parquet(PROCESSED/f"{category}.parquet")

def recommend(category,query,city=None,budget=None,limit=8):
    path=MODELS/f"{category}.joblib"
    data_path=PROCESSED/f"{category}.parquet"
    if not path.exists() or not data_path.exists(): return {"status":"dataset_missing","category":category,"items":[]}
    bundle=joblib.load(path); frame=_load_processed(category)
    text=" ".join(x for x in (query,city or "") if x).casefold()
    vector=bundle["vectorizer"].transform([text]); n=min(max(limit*5,limit),bundle["rows"])
    distances,indices=bundle["ranker"].kneighbors(vector,n_neighbors=n); results=[]
    for distance,index in zip(distances[0],indices[0]):
        row=json.loads(frame.iloc[[int(index)]].to_json(orient="records",date_format="iso"))[0]
        if city and (not row.get("city") or city.casefold() not in str(row["city"]).casefold()): continue
        if budget is not None and row.get("price") is not None and float(row["price"])>budget: continue
        row["recommendation_score"]=round(1-float(distance),4); row["source"]="local_dataset"; row["price_type"]="historical_dataset_value"
        results.append(row)
        if len(results)>=limit: break
    return {"status":"dataset_results" if results else "no_match","category":category,"items":results,"dataset_rows":bundle["rows"],"price_notice":"Historical dataset values only; not current prices, schedules, availability or booking inventory."}
