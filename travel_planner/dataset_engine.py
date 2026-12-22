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
import hashlib
from travel_planner.model_training import (
    train_price_model, engineer_category_features, prepare_price_features,
)
from travel_planner.source_audit import audit_category_sources
from travel_planner.date_utils import parse_travel_dates

ROOT=Path(__file__).resolve().parents[1]
DATA_ROOT=Path(os.getenv("TRAVEL_DATA_DIR", str(ROOT/"data"))).expanduser().resolve()
RAW=DATA_ROOT/"raw"; PROCESSED=DATA_ROOT/"processed"; MODELS=DATA_ROOT/"models"/"travel"
CATEGORIES=("hotels","flights","trains","buses","food","sightseeing")
# Remove conversational filler without deleting travel intent words such as "near",
# "from", "to", "under", "budget", station codes, cabin classes or transport terms.
TRAVEL_STOP_WORDS=("a","an","and","are","as","at","be","by","can","could","do","for","find","from","give","i","in","is","it","me","my","of","on","or","please","show","some","the","there","to","want","with","would")
ALIASES={
"name":["name","hotel_name","property_name","restaurant_name","train_name","trainname","place_name","place","attraction","bus_name","operator","bus_type","route_name","route","airline","cab_type","vehicle_type","service_type","title"],
"city":["city","city_y","location_city"],
"location":["address","locality","location","area","destination","station_name","source_station","destination_station","pickup_location"],
"price":["price","fare","ticket_price","entry_fee","entrance_fee","entrance_fee_inr","entrance_fee_in_inr","admission_fee","cost","approx_cost_for_two","average_cost_for_two","price_per_night","hotel_price","avg_price","fare_amount","fare_inr","fare_min","fare_max","total_fare","totalfare","base_fare","basefare","amount"],
"rating":["rating","aggregate_rating","review_scores_rating","site_review_rating","google_review_rating","star_rating","hotel_rating","hotel_star_rating"],
"latitude":["latitude","lat"],"longitude":["longitude","lon","lng"],
"map_url":["map_url","bing_maps_url","maps_url","map_of_place"],
"image_url":["image_url","imageurl","image_link","featured_image","image","photo","photo_url","thumbnail","picture","image_of_place"],
"booking_url":["booking_url","url","website","link","pageurl","property_url","property_page_url"],
"category":["category","type","cuisine","cuisines","amenities","hotel_facilities","bus_type","description","hotel_description","features","transport_type","class","train_class","class_name"],
"origin":["origin","source_city","from_city","departure_city","source","from_station_name","source_station_name","station_from","stationfrom","fromstncode"],"destination":["destination","destination_city","to_city","arrival_city","drop_location","to_station_name","destination_station_name","station_to"],
"operator":["operator","airline","bus_operator","carrier"],"departure_time":["departure_time","departure"],"arrival_time":["arrival_time","arrival"],
"duration":["duration","duration_min","time_taken","travel_duration","time_needed_to_visit_in_hrs"],"stops":["stops","number_of_stops","stop_count"],"train_number":["train_number","train_no","trainnumber"],"flight_number":["flight_number","flight","flight_no"]}
def _map_columns(columns):
    normalized={re.sub(r"[^a-z0-9]+","_",str(c).strip().lower()).strip("_"):str(c) for c in columns}
    return {target:normalized[key] for target,choices in ALIASES.items() for key in [next((re.sub(r"[^a-z0-9]+","_",v).strip("_") for v in choices if re.sub(r"[^a-z0-9]+","_",v).strip("_") in normalized),None)] if key}

def _normalize_country_code(value):
    if pd.isna(value):
        return ""
    text = str(value).strip().casefold()
    try:
        numeric = float(text)
        if np.isfinite(numeric) and numeric.is_integer():
            return str(int(numeric))
    except (TypeError, ValueError):
        pass
    return text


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

    # Keep every Indian fare observation (station-pair + class + snapshot).
    # Joining only schedule terminal stations drops intermediate-station fares.
    if category == "trains":
        schedule_files = [path for path in folder.rglob("*") if path.is_file() and path.name.casefold().endswith("schedules.csv")]
        fare_files = [path for path in folder.rglob("*") if path.is_file() and path.name.casefold().endswith("price_data.csv")]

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
            # Preserve fare history across distinct snapshots. Only collapse
            # duplicate observations for the same route/class/snapshot.
            if "timeStamp" in fares.columns:
                fare_keys.append("timeStamp")
            fares = fares.sort_values("timeStamp").drop_duplicates(
                subset=fare_keys, keep="last"
            )

            schedules = schedules.drop_duplicates("trainNumber", keep="last")
            merged = fares.merge(
                schedules, on="trainNumber", how="left",
                suffixes=("_fare", "_schedule"), validate="many_to_one",
            )

            result = pd.DataFrame(index=merged.index)
            result["name"] = merged["trainName"]
            result["train_number"] = merged["trainNumber"]
            result["origin"] = merged["fromStnCode"]
            result["destination"] = merged["toStnCode"]
            result["city"] = ""
            result["location"] = (
                merged["fromStnCode"].fillna("").astype(str)
                + " -> "
                + merged["toStnCode"].fillna("").astype(str)
            )
            result["price"] = pd.to_numeric(
                merged["totalFare"], errors="coerce"
            )
            result["category"] = merged["classCode"].fillna("")
            result["distance"] = pd.to_numeric(
                merged.get("distance_fare", merged.get("distance")),
                errors="coerce",
            )
            result["duration"] = pd.to_numeric(
                merged.get("duration_fare", merged.get("duration")),
                errors="coerce",
            )
            result["availability"] = merged.get("availability")
            result["fare_snapshot_at"] = merged.get("timeStamp_fare", merged.get("timeStamp"))
            result["schedule_snapshot_at"] = merged.get("timeStamp_schedule")
            result["image_url"] = ""
            result["booking_url"] = ""
            result["map_url"] = ""
            return result

        print("Train schedule/fare files not both found; using available files.")

    # Sightseeing: Excel sheets are the master place records.
    # Review CSV is aggregated separately; reviewer names are never place names.
    if category == "sightseeing":
        master_frames = []

        for path in [path for path in folder.rglob("*") if path.is_file() and path.suffix.casefold() == ".xlsx"]:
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
        review_files = [path for path in folder.rglob("*") if path.is_file() and path.name.casefold().endswith("review_db.csv")]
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
        for path in folder.rglob("*"):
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

    supported_suffixes = {".csv", ".parquet", ".json", ".xlsx"}
    files = [
        path for path in folder.rglob("*")
        if path.is_file() and path.suffix.casefold() in supported_suffixes
    ]
    frames = []

    for path in files:
        try:
            frame = read_file(path)
            if frame.empty:
                continue

            # OYO "Rating" is a review-count-like value, not a 1-5 star score.
            if "oyo" in path.name.casefold() and "Rating" in frame.columns:
                frame["oyo_review_count_source"] = pd.to_numeric(frame["Rating"], errors="coerce")
                frame = frame.drop(columns=["Rating"])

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

def _parse_price_value(value):
    """Parse the first amount in a price/range string without joining digits."""
    if pd.isna(value):
        return np.nan
    if isinstance(value, (int, float, np.number)):
        number = float(value)
    else:
        text = str(value).strip().lower().replace(",", "")
        match = re.search(r"-?\d+(?:\.\d+)?", text)
        if not match:
            return np.nan
        number = float(match.group())
        suffix = text[match.end():].lstrip()
        if suffix.startswith(("lakh", "lac")):
            number *= 100000
        elif suffix.startswith(("crore", "cr")):
            number *= 10000000
        elif suffix.startswith(("thousand", "k")):
            number *= 1000
    return number if np.isfinite(number) else np.nan


def clean_frame(frame,category):
    if frame.empty: return pd.DataFrame(),{"input_rows":0,"output_rows":0}
    raw_input_rows = len(frame)
    mapping=_map_columns(frame.columns); out=pd.DataFrame(index=frame.index)
    for field,source in mapping.items(): out[field]=frame[source]
    extras={
        "hotels":["property_id","hotel_brand","hotel_star_rating","hotel_category","hotel_facilities","room_facilities","additional_info","point_of_interest","state","site_review_count","oyo_review_count_source","property_type","room_type","room_area","room_count","image_count","guest_recommendation","discount","discount_percentage","original_price","discounted_price","country_code","country","check_in_date","checkin_date","travel_date","date","scrape_date","snapshot_date"],
        "flights":["flight","class","days_left","departure_date","route","additional_info","discount","discount_percentage","country_code","country"],
        "trains":["train_no","train_type","train_class","class_name","from_station_name","to_station_name","from_station_code","to_station_code","distance","running_days","classes","availability","seat_availability","availability_status","available_seats","journey_date","scraped_at","base_fare","reservation_charge","superfast_charge","tatkal_charge","gst","fare_snapshot_at","schedule_snapshot_at","country_code","country"],
        "buses":["bus_type","bus_class","operator_grp","is_govt","is_ac","is_sleeper","departure_date","scrape_date","days_to_departure","day_of_week","is_weekend_dep","is_festival","dep_slot","duration_min","duration_hrs","fare_max","num_reviews","seats_available","total_seats","occupancy","via","service_id","service_key","discount","discount_percentage","country_code","country"],
        "food":["country_code","country","cuisines","average_cost_for_two","approx_cost_for_two","votes","online_order","table_booking","restaurant_type","price_range"],
        "sightseeing":["place","entry_fee","review_count","review_rating","review_count_source","visit_duration","time_needed_to_visit_in_hrs","state","Google review rating","Number of google review in lakhs","weekly_off","best_time_to_visit","establishment_year","significance","dslr_allowed","airport_with_50km_radius","zone","country_code","country"],
    }
    lookup={re.sub(r"[^a-z0-9]+","_",str(col).strip().lower()).strip("_"):str(col) for col in frame.columns}
    for extra in extras.get(category,[]):
        key=re.sub(r"[^a-z0-9]+","_",extra).strip("_")
        if key in lookup and extra not in out: out[extra]=frame[lookup[key]]
    if category == "hotels":
        site_count = (
            pd.to_numeric(out["site_review_count"], errors="coerce")
            if "site_review_count" in out
            else pd.Series(np.nan, index=out.index)
        )
        oyo_count = (
            pd.to_numeric(out["oyo_review_count_source"], errors="coerce")
            if "oyo_review_count_source" in out
            else pd.Series(np.nan, index=out.index)
        )
        # Explicit where() avoids pandas' deprecated empty-Series concat path
        # while preserving site counts as the preferred source.
        out["review_count"] = site_count.where(site_count.notna(), oyo_count)
        out["hotel_review_count_source"] = np.select(
            [site_count.notna(), oyo_count.notna()],
            ["site_review_count", "oyo_review_count_source"],
            default="",
        )

    # Resolve the all-India guide's explicit fields directly from the raw
    # source columns. This avoids alias collisions with generic rating/count
    # fields when multiple sightseeing datasets are concatenated.
    if category == "sightseeing":
        google_rating_source = lookup.get("google_review_rating")
        guide_count_source = lookup.get("number_of_google_review_in_lakhs")
        if google_rating_source:
            source_rating = pd.to_numeric(
                frame[google_rating_source], errors="coerce"
            )
            out["rating"] = source_rating.where(source_rating.between(0, 5))
        if guide_count_source:
            out["review_count"] = (
                pd.to_numeric(frame[guide_count_source], errors="coerce")
                * 100000
            )
    for field in ("name","city","location","category","image_url","booking_url","map_url"):
        if field not in out: out[field]=""
        out[field]=out[field].fillna("").astype(str).str.strip()
    for field in ("price", "rating", "latitude", "longitude"):
        if field not in out:
            out[field] = np.nan

    raw_price_values = out["price"].copy()
    out["price"] = out["price"].map(_parse_price_value)
    invalid_price_parse_count = int(
        raw_price_values.notna().sum() - out["price"].notna().sum()
    )
    invalid_negative_price_count = int(out["price"].lt(0).sum())
    invalid_zero_price_count = int(
        out["price"].eq(0).sum() if category != "sightseeing" else 0
    )
    raw_rating_values = out["rating"].copy()
    out["rating"] = pd.to_numeric(
        out["rating"].astype(str).str.replace(",", "", regex=False),
        errors="coerce",
    )
    invalid_rating_count = int(
        (raw_rating_values.notna() & ~out["rating"].between(0, 5)).sum()
    )

    # The all-India sightseeing guide labels its Google score explicitly.
    # Prefer that validated 0-5 source value when present instead of allowing
    # another generic rating column to mask it during alias resolution.
    if category == "sightseeing" and "Google review rating" in out:
        google_rating = pd.to_numeric(out["Google review rating"], errors="coerce")
        valid_google_rating = google_rating.between(0, 5)
        out.loc[valid_google_rating, "rating"] = google_rating[valid_google_rating]

    # Coordinates must be strictly numeric; never extract digits from IDs.
    for field in ("latitude", "longitude"):
        out[field] = pd.to_numeric(out[field], errors="coerce")
    invalid_coordinate_count = int(
        (
            (out["latitude"].notna() & ~out["latitude"].between(6, 38))
            | (out["longitude"].notna() & ~out["longitude"].between(68, 98))
        ).sum()
    )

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
    # Enforce India-only whenever a source supplies explicit country metadata.
    # Other manifest sources are India-specific; never guess country from a city.
    india_codes = {"in", "ind", "356"}
    # Zomato's country_code is a source-specific numeric ID (1 = India),
    # not the ISO-3166 numeric code; do not apply that assumption globally.
    if category == "food":
        india_codes.add("1")
    before_country_filter = len(out)
    if "country" in out:
        country_values = out["country"].astype(str).str.strip().str.casefold()
        has_country = country_values.ne("") & country_values.ne("nan")
        country_is_india = country_values.isin({"india", "in", "ind"})
        country_mask = ~has_country | country_is_india
        if "country_code" in out:
            country_codes = out["country_code"].map(_normalize_country_code)
            has_country_code = country_codes.ne("") & country_codes.ne("nan")
            code_is_india = country_codes.isin(india_codes)
            country_mask = country_mask & (~has_country_code | code_is_india)
            country_mask = country_mask | (~has_country & has_country_code & code_is_india)
        out = out[country_mask]
    elif "country_code" in out:
        country_codes = out["country_code"].map(_normalize_country_code)
        has_country_code = country_codes.ne("") & country_codes.ne("nan")
        out = out[(~has_country_code) | country_codes.isin(india_codes)]
    country_filter_removed = before_country_filter - len(out)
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
    if category == "sightseeing":
        # A zero entrance fee is a valid "free entry" observation.
        out.loc[out.price<0,"price"]=np.nan
    else:
        out.loc[out.price<=0,"price"]=np.nan
    # Flag statistical price outliers for audit/model filtering, but keep source
    # values visible: premium hotels and long-haul fares can be legitimate outliers.
    out["price_outlier_flag"] = False
    values=out.price.dropna()
    if len(values)>=20:
        q1,q3=values.quantile([.25,.75]); spread=q3-q1
        if spread>0:
            out["price_outlier_flag"] = (
                out.price.notna()
                & ((out.price < max(0,q1-3*spread)) | (out.price > q3+3*spread))
            )
    # Keep separate dated departures, room types, train classes and bus services.
    before = len(out)
    identity_fields = {
        "hotels": ["property_id", "room_type", "room_area", "property_type",
                    "check_in_date", "checkin_date", "date", "scrape_date",
                    "snapshot_date", "travel_date"],
        "flights": ["flight_number", "flight", "operator", "route", "class",
                    "departure_date", "days_left", "departure_time",
                    "arrival_time", "stops"],
        "trains": ["train_number", "train_no", "category_detail",
                   "journey_date", "departure_date", "train_type",
                   "fare_snapshot_at", "schedule_snapshot_at"],
        "buses": ["service_id", "departure_date", "scrape_date",
                  "departure_time", "arrival_time", "bus_type"],
        "food": ["cuisines", "restaurant_type"],
        "sightseeing": ["state", "place"],
    }
    key_columns = ["name", "city", "location", "origin", "destination"]
    key_columns.extend(identity_fields.get(category, []))
    key_columns = [column for column in key_columns if column in out.columns]
    key_frame = out[key_columns].fillna("").astype(str).apply(
        lambda column: column.str.casefold().str.replace(r"\s+", " ", regex=True).str.strip()
    )
    key = key_frame.agg("|".join, axis=1)
    out = out.loc[~key.duplicated(keep="last")].copy()
    # Normalize the all-India guide review count (stored in lakhs) without
    # confusing it with a raw integer count.
    if "Number of google review in lakhs" in out:
        guide_counts = (
            pd.to_numeric(out["Number of google review in lakhs"], errors="coerce")
            * 100000
        )
        # The all-India guide's count is authoritative for its own rows.
        # Do not let a generic/empty review_count alias (often zero) mask it.
        if "review_count" not in out:
            out["review_count"] = guide_counts
        else:
            existing_counts = pd.to_numeric(out["review_count"], errors="coerce")
            out["review_count"] = existing_counts.where(
                existing_counts.notna() & existing_counts.gt(0), guide_counts
            )
    if "review_count" in out:
        out["review_count"] = pd.to_numeric(out["review_count"], errors="coerce")
        out.loc[out["review_count"] < 0, "review_count"] = np.nan
    out["popularity_score"] = np.nan
    out["is_popular"] = False
    if category == "sightseeing":
        counts = out["review_count"] if "review_count" in out else pd.Series(np.nan, index=out.index)
        strong_review_evidence = counts.ge(10000)
        out["is_popular"] = out["rating"].ge(4.5) & strong_review_evidence
        out["popularity_score"] = (
            out["rating"].fillna(0) * np.log1p(counts.fillna(0))
        ).round(3)
    out["category_name"]=category; out["price_label"]="Historical dataset value — not a live quote"
    search_fields=[c for c in ("name","city","location","locality","state","province","category","category_detail","hotel_facilities","room_type","property_type","hotel_description","cuisines","bus_type","fare_min","fare_max","via","service_id","origin","destination","operator","train_number","flight_number","departure_time","arrival_time","duration","stops","flight","days_left","departure_date","journey_date","train_type","classes","entry_fee","vehicle_type","pickup_location","drop_location","surge_multiplier","discount","discount_percentage") if c in out]
    out["search_text"] = [
        " ".join(str(value) for value in row if pd.notna(value)).casefold().strip()
        for row in out[search_fields].itertuples(index=False, name=None)
    ]
    if category == "sightseeing":
        out.loc[out["is_popular"], "search_text"] = (
            out.loc[out["is_popular"], "search_text"]
            + " popular famous highly reviewed landmark must see"
        )
    normalized_names = out["name"].fillna("").astype(str).str.casefold().str.replace(
        r"[^a-z0-9]+", " ", regex=True
    ).str.strip()
    name_variant_counts = pd.DataFrame({
        "normalized": normalized_names,
        "original": out["name"].fillna("").astype(str),
    }).groupby("normalized")["original"].nunique()
    name_collision_keys = set(name_variant_counts[name_variant_counts > 1].index)
    name_collision_rows = int(normalized_names.isin(name_collision_keys).sum())

    normalized_cities = out["city"].fillna("").astype(str).str.casefold().str.replace(
        r"[^a-z0-9]+", " ", regex=True
    ).str.strip()
    city_variant_counts = pd.DataFrame({
        "normalized": normalized_cities,
        "original": out["city"].fillna("").astype(str),
    }).groupby("normalized")["original"].nunique()
    city_collision_keys = {
        key for key, count in city_variant_counts.items() if key and count > 1
    }
    city_collision_rows = int(normalized_cities.isin(city_collision_keys).sum())

    price_values = pd.to_numeric(out["price"], errors="coerce").dropna()
    price_distribution = {
        "count": int(len(price_values)),
        "zero_count": int(price_values.eq(0).sum()),
        "positive_count": int(price_values.gt(0).sum()),
        "min": float(price_values.min()) if len(price_values) else None,
        "p25": float(price_values.quantile(0.25)) if len(price_values) else None,
        "median": float(price_values.median()) if len(price_values) else None,
        "p75": float(price_values.quantile(0.75)) if len(price_values) else None,
        "p95": float(price_values.quantile(0.95)) if len(price_values) else None,
        "max": float(price_values.max()) if len(price_values) else None,
    }

    missing_by_column = {}
    for column in out.columns:
        values = out[column]
        missing_mask = values.isna()
        if pd.api.types.is_object_dtype(values) or pd.api.types.is_string_dtype(values):
            missing_mask = missing_mask | values.astype(str).str.strip().eq("")
        missing_by_column[column] = int(missing_mask.sum())
    row_has_optional_missing = pd.Series(False, index=out.index)
    for column in ("price", "rating", "review_count", "latitude", "longitude",
                   "image_url", "booking_url", "map_url"):
        if column in out:
            values = out[column]
            missing_mask = values.isna()
            if pd.api.types.is_object_dtype(values) or pd.api.types.is_string_dtype(values):
                missing_mask = missing_mask | values.astype(str).str.strip().eq("")
            row_has_optional_missing |= missing_mask

    critical_fields = {
        "hotels": ("city",),
        "flights": ("origin", "destination"),
        "trains": ("origin", "destination", "train_number"),
        "buses": ("origin", "destination"),
        "food": ("city",),
        "sightseeing": ("city",),
    }[category]
    missing_critical_by_field = {}
    for field in critical_fields:
        if field not in out:
            missing_critical_by_field[field] = len(out)
        else:
            missing_critical_by_field[field] = int(
                out[field].isna().sum() + out[field].astype(str).str.strip().eq("").sum()
            )

    invalid_dates_by_column = {}
    for column in ("departure_date", "journey_date", "check_in_date", "checkin_date",
                   "travel_date", "date", "scrape_date", "fare_snapshot_at",
                   "schedule_snapshot_at"):
        if column in out:
            raw_values = out[column]
            present = raw_values.notna() & raw_values.astype(str).str.strip().ne("")
            parsed = parse_travel_dates(raw_values)
            invalid_dates_by_column[column] = int((present & parsed.isna()).sum())
    currency_values = {}
    for column in out.columns:
        if "currency" in column.casefold():
            values = out[column].dropna().astype(str).str.strip()
            currency_values[column] = sorted(values[values.ne("")].unique().tolist())[:50]

    return out.reset_index(drop=True),{
        "input_rows":raw_input_rows,
        "output_rows":len(out),
        "missing_names_removed":missing_names,
        "country_filter_removed":country_filter_removed,
        "duplicates_removed":before-len(out),
        "missing_prices":int(out.price.isna().sum()),
        "missing_ratings":int(out.rating.isna().sum()),
        "missing_coordinates":int((out.latitude.isna()|out.longitude.isna()).sum()),
        "missing_images":int(out.image_url.eq("").sum()),
        "missing_booking_links":int(out.booking_url.eq("").sum()),
        "price_outliers_flagged":int(out.price_outlier_flag.sum()),
        "price_distribution":price_distribution,
        "invalid_price_parse_count":invalid_price_parse_count,
        "invalid_negative_price_count":invalid_negative_price_count,
        "invalid_zero_price_count":invalid_zero_price_count,
        "invalid_rating_count":invalid_rating_count,
        "invalid_coordinate_count":invalid_coordinate_count,
        "invalid_dates_by_column":invalid_dates_by_column,
        "currency_values":currency_values,
        "missing_by_column":missing_by_column,
        "missing_pct_by_column":{
            column: round(count / len(out), 6) if len(out) else None
            for column, count in missing_by_column.items()
        },
        "missing_critical_by_field":missing_critical_by_field,
        "valid_but_incomplete_rows":int(row_has_optional_missing.sum()),
        "name_normalization_collision_groups":len(name_collision_keys),
        "name_normalization_collision_rows":name_collision_rows,
        "city_normalization_collision_groups":len(city_collision_keys),
        "city_normalization_collision_rows":city_collision_rows,
    }
def _parquet_text_value(value):
    if isinstance(value, (list, tuple, dict, set, np.ndarray)):
        return json.dumps(value, ensure_ascii=False, default=str, sort_keys=True)
    try:
        if pd.isna(value):
            return pd.NA
    except (TypeError, ValueError):
        pass
    return str(value)


def _prepare_parquet_frame(frame):
    result = frame.copy()
    date_columns = {
        "departure_date", "arrival_date", "journey_date", "fare_snapshot_at",
        "schedule_snapshot_at", "scrape_date", "check_in_date", "checkin_date",
        "travel_date", "date", "booking_date",
    }
    for column in result.columns:
        if column in date_columns and result[column].dtype == object:
            result[column] = parse_travel_dates(result[column])
        elif result[column].dtype == object:
            result[column] = result[column].map(_parquet_text_value).astype("string")
    return result


def train_category(category):
    if category not in CATEGORIES:
        raise ValueError(f"Unknown category: {category}")
    source_audit = audit_category_sources(category, RAW)
    frame, stats = clean_frame(load_raw(category), category)
    frame = engineer_category_features(frame, category)
    frame = _prepare_parquet_frame(frame)
    source_audit["rows_after_loader"] = stats.get("input_rows", 0)
    if category == "trains" and source_audit.get("primary_fare_source_rows") is not None:
        source_audit["loader_level_fare_rows_removed"] = max(
            0, source_audit["primary_fare_source_rows"] - stats.get("input_rows", 0)
        )
    stats["source_audit"] = source_audit
    if frame.empty:
        return {"category": category, "status": "no_dataset", "cleaning": stats}

    PROCESSED.mkdir(parents=True, exist_ok=True)
    MODELS.mkdir(parents=True, exist_ok=True)
    processed_path = PROCESSED / f"{category}.parquet"
    frame.to_parquet(processed_path, index=False)
    dataset_fingerprint = hashlib.sha256(processed_path.read_bytes()).hexdigest()

    training = train_price_model(frame, category, dataset_fingerprint)
    price_model = training.get("price_model")
    metadata = training.get("training_metadata") or {}
    bundle = {
        "category": category,
        "schema_version": 2,
        "vectorizer": None,
        "ranker": None,
        "rows": len(frame),
        "price_model": price_model,
        "metadata": {
            "schema_version": 2,
            "model_version": "1.1.0",
            "category": category,
            "dataset_fingerprint_sha256": dataset_fingerprint,
            "training_timestamp_utc": (
                metadata.get("training_timestamp_utc")
                or pd.Timestamp.now(tz="UTC").isoformat()
            ),
            "target_column": metadata.get("target_column"),
            "feature_schema": metadata.get("feature_columns", []),
            "retrieval_schema": {
                "schema_version": 1,
                "text_column": "search_text",
                "vectorizer": "TfidfVectorizer",
                "ngram_range": [1, 2],
                "max_features": 30000,
            },
            "training_metadata": metadata,
        },
    }

    vectorizer = TfidfVectorizer(
        ngram_range=(1, 2), max_features=30000, dtype=np.float32,
        sublinear_tf=True, stop_words=list(TRAVEL_STOP_WORDS),
    )
    matrix = vectorizer.fit_transform(frame.search_text.fillna("").tolist())
    ranker = NearestNeighbors(metric="cosine", algorithm="brute").fit(matrix)
    bundle["vectorizer"] = vectorizer
    bundle["ranker"] = ranker

    joblib.dump(bundle, MODELS / f"{category}.joblib", compress=3)
    _load_processed.cache_clear()
    _load_model.cache_clear()
    # Validate the serialized artifact against the persisted dataset immediately.
    # This catches schema/fingerprint incompatibilities during training, not later
    # when a user request reaches the runtime recommendation path.
    validated_bundle = _load_model(category)
    validated_frame = _load_processed(category)
    if int(validated_bundle.get("rows", -1)) != len(validated_frame):
        raise ValueError(f"{category} artifact row count does not match its processed dataset.")
    return {
        "category": category,
        "status": "trained",
        "rows": len(frame),
        "cleaning": stats,
        "price_model_status": training.get("status", "NOT_TRAINABLE"),
        "selected_model": price_model.get("model_name") if price_model else None,
        "price_model_reason": training.get("reason"),
        "price_model_evaluation": training.get("price_model_evaluation"),
        "evaluation_details": training.get("evaluation_details", {}),
        "model_comparison": training.get("model_comparison", []),
        "training_metadata": metadata,
    }


def train_all():
    """Train every supported category independently and retain per-category failures."""
    results = []
    for category in CATEGORIES:
        try:
            results.append(train_category(category))
        except Exception as exc:
            results.append({
                "category": category,
                "status": "error",
                "error_type": type(exc).__name__,
                "error": str(exc)[:500],
            })
    return results
@lru_cache(maxsize=7)
def _load_processed(category):
    return pd.read_parquet(PROCESSED/f"{category}.parquet")


@lru_cache(maxsize=7)
def _load_model(category):
    bundle = joblib.load(MODELS / f"{category}.joblib")
    if not isinstance(bundle, dict):
        raise ValueError("Model artifact must be a dictionary.")
    if bundle.get("category") != category:
        raise ValueError("Model artifact category does not match the requested category.")
    if bundle.get("vectorizer") is None or bundle.get("ranker") is None:
        raise ValueError("Model artifact is missing its retrieval components.")
    metadata = bundle.get("metadata")
    if (
        bundle.get("schema_version") != 2
        or not isinstance(metadata, dict)
        or metadata.get("schema_version") != 2
    ):
        raise ValueError("Model artifact is missing a supported metadata schema.")
    retrieval_schema = metadata.get("retrieval_schema")
    if (
        not isinstance(retrieval_schema, dict)
        or retrieval_schema.get("schema_version") != 1
        or retrieval_schema.get("text_column") != "search_text"
        or retrieval_schema.get("vectorizer") != "TfidfVectorizer"
    ):
        raise ValueError("Model artifact retrieval feature schema is incompatible.")
    if not metadata.get("training_timestamp_utc"):
        raise ValueError("Model artifact training timestamp is missing.")
    if metadata.get("category") != category:
        raise ValueError("Model artifact metadata category is incompatible.")
    fingerprint = metadata.get("dataset_fingerprint_sha256")
    processed_path = PROCESSED / f"{category}.parquet"
    if not fingerprint or not processed_path.exists():
        raise ValueError("Model artifact dataset fingerprint is missing.")
    actual_fingerprint = hashlib.sha256(processed_path.read_bytes()).hexdigest()
    if actual_fingerprint != fingerprint:
        raise ValueError("Model artifact was trained against a different dataset version.")
    price_model = bundle.get("price_model")
    if price_model:
        feature_columns = price_model.get("feature_columns") or []
        if metadata.get("feature_schema") != feature_columns:
            raise ValueError("Price model feature schema does not match artifact metadata.")
        if price_model.get("metadata", {}).get("dataset_fingerprint_sha256") != fingerprint:
            raise ValueError("Price model dataset fingerprint does not match retrieval data.")
    return bundle


def recommend(category, query, city=None, budget=None, limit=8, origin=None, destination=None):
    if category not in CATEGORIES:
        raise ValueError(f"Unknown category: {category}")
    path=MODELS/f"{category}.joblib"
    data_path=PROCESSED/f"{category}.parquet"
    if not path.exists() or not data_path.exists():
        return {"status":"dataset_missing","category":category,"items":[]}
    try:
        bundle = _load_model(category)
        frame = _load_processed(category)
    except (OSError, EOFError, ValueError, KeyError, ImportError) as exc:
        return {
            "status": "artifact_incompatible",
            "category": category,
            "items": [],
            "reason": type(exc).__name__,
        }
    if len(frame) != int(bundle.get("rows", -1)):
        return {
            "status": "artifact_incompatible",
            "category": category,
            "items": [],
            "reason": "dataset_row_count_mismatch",
        }
    price_model_schema = bundle.get("price_model")
    if price_model_schema:
        missing_features = [
            column for column in price_model_schema.get("feature_columns", [])
            if column not in frame.columns
        ]
        if missing_features:
            return {
                "status": "artifact_incompatible",
                "category": category,
                "items": [],
                "reason": "price_feature_schema_mismatch",
            }
    if bundle["ranker"]._fit_X.shape[0] != len(frame):
        return {
            "status": "artifact_incompatible",
            "category": category,
            "items": [],
            "reason": "retrieval_index_row_count_mismatch",
        }
    text=" ".join(x for x in (query,city or "") if x).casefold()
    vector=bundle["vectorizer"].transform([text])
    if vector.nnz == 0:
        return {"status":"no_match","category":category,"items":[],"dataset_rows":bundle["rows"]}
    # Filter by destination first, then rank only matching sparse rows.
    def normalize_location(value):
        return re.sub(r"[^a-z0-9]+", " ", str(value or "").casefold()).strip()

    candidate_mask = np.ones(len(frame), dtype=bool)
    if city:
        requested_city = normalize_location(city)
        city_values = frame["city"].fillna("").astype(str).map(normalize_location)
        candidate_mask &= city_values.eq(requested_city).to_numpy()

    route_filter = {"origin": origin, "destination": destination}
    for field, requested in route_filter.items():
        if not requested:
            continue
        if field not in frame.columns:
            return {
                "status": "no_match", "category": category, "items": [],
                "reason": f"route_{field}_field_missing",
                "route_filter": route_filter,
            }
        values = frame[field].fillna("").astype(str).map(normalize_location)
        candidate_mask &= values.eq(normalize_location(requested)).to_numpy()

    candidate_indices = np.flatnonzero(candidate_mask)
    if not len(candidate_indices):
        return {
            "status": "no_match", "category": category, "items": [],
            "dataset_rows": bundle["rows"],
            "route_filter": route_filter if origin or destination else None,
            "city_filter": city,
        }
    from sklearn.metrics.pairwise import cosine_similarity
    candidate_matrix=bundle["ranker"]._fit_X[candidate_indices]
    scores=cosine_similarity(vector,candidate_matrix).ravel()
    if category == "sightseeing" and "popularity_score" in frame.columns:
        popularity = pd.to_numeric(
            frame.iloc[candidate_indices]["popularity_score"], errors="coerce"
        ).fillna(0).to_numpy(dtype=float)
        if np.any(popularity > 0):
            popularity_rank = pd.Series(popularity).rank(pct=True).to_numpy()
            scores = scores + (0.08 * popularity_rank)
    order=np.argsort(-scores)
    results=[]
    for position in order:
        index=candidate_indices[int(position)]
        row=json.loads(frame.iloc[[int(index)]].to_json(orient="records",date_format="iso"))[0]
        row_price=row.get("price")
        if budget is not None and row_price is not None and float(row_price)>budget:
            continue
        row["recommendation_score"]=round(float(scores[int(position)]),4)
        row["source"]="local_dataset"
        row["price_type"]="historical_dataset_value"
        # Never present a model estimate as an observed/live price.
        price_model=bundle.get("price_model")
        if row_price is None and price_model:
            metrics=price_model.get("evaluation",{})
            relative_error=metrics.get("mae_pct_of_median")
            wape = metrics.get("wape")
            if (relative_error is not None and relative_error <= 0.35
                    and wape is not None and wape <= 0.35
                    and metrics.get("beats_median_baseline")):
                numeric_columns = price_model.get("numeric_feature_columns") or []
                categorical_columns = price_model.get("categorical_feature_columns")
                if categorical_columns is None:
                    # Backward compatibility for Phase 1 artifacts.
                    categorical_columns = price_model["feature_columns"]
                raw_features = pd.DataFrame([{
                    column: row.get(column, np.nan if column in numeric_columns else "")
                    for column in [*numeric_columns, *categorical_columns]
                }])
                features = prepare_price_features(
                    raw_features, numeric_columns, categorical_columns
                )
                estimate=float(price_model["model"].predict(
                    price_model["encoder"].transform(features)
                )[0])
                if np.isfinite(estimate) and estimate > 0:
                    row["estimated_price"]=round(estimate,2)
                    row["estimated_price_mae"]=metrics["mae"]
                    row["estimated_price_label"]="Model estimate; not a live quote"
        if budget is not None:
            budget_price=row_price if row_price is not None else row.get("estimated_price")
            if budget_price is None or float(budget_price)>budget:
                continue
        results.append(row)
        if len(results)>=limit:
            break
    return {"status":"dataset_results" if results else "no_match","category":category,"items":results,"dataset_rows":bundle["rows"],"price_notice":"Historical dataset values only; model estimates are approximate and are never live prices or availability."}
