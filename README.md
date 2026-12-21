# Dataset-Only AI Travel Planner

A Python + FastAPI + LangGraph travel planner that uses downloaded Indian travel datasets and FreeModel for language reasoning. The runtime does **not** call hotel, flight, train, bus, restaurant, attraction, map, routing, weather, or web-search APIs.

## Architecture

```mermaid
flowchart TD
    U[User trip request] --> A[Request Analyzer]
    A --> H[Hotel Agent]
    A --> F[Flight Agent]
    A --> T[Train Agent]
    A --> B[Bus Agent]
    A --> R[Restaurant and Food Agent]
    A --> S[Sightseeing Agent]
    H --> M[Local trained models and cleaned datasets]
    F --> M
    T --> M
    B --> M
    C --> M
    R --> M
    S --> M
    M --> L[FreeModel LLM itinerary synthesis]
    L --> V[Deterministic evidence and budget validation]
    V --> O[Chat cards, photos and map pins when dataset fields exist]
```

## Separate dataset/model per travel category

| Agent | Dataset family | What it can recommend | Important limitation |
|---|---|---|---|
| Hotels | Indian hotel listings | Property, city, locality, historical price/rating, source image/link when present | No exact-date room inventory |
| Flights | Indian historical flight fares | Airline, route, time/duration/stops and historical fare where present | No current timetable, fare or seat inventory |
| Trains | Indian Railways schedules, fare components and availability snapshots | Train/station/route, class, historical fare and availability snapshot | No live running status or current seat availability |
| Buses | Indian intercity redBus fare snapshot | Operator, route, bus type, schedule fields, historical fare range and seat-map snapshot | 8 corridors and 13 departure dates only; no current inventory |
| Food | Indian restaurant listings | Restaurant, locality, cuisine, coordinates, rating and cost-for-two when present | Historical listing/menu values only |
| Sightseeing | Indian places-to-visit dataset | Place names, source ratings, entrance fees, visit duration, weekly closure, coordinates and featured images when present | Fees remain historical source values; opening hours are not inferred |

Dataset sources and caveats are listed in `data/dataset_manifest.json`. Initial public sources:
- Hotels: [Goibibo Indian Hotels (4,000 records)](https://www.kaggle.com/datasets/PromptCloudHQ/hotels-on-goibibo) and [OYO Hotel Dataset](https://www.kaggle.com/datasets/jiscecseaiml/oyo-hotel-dataset) and [Google Indian Hotel Data 2023](https://www.kaggle.com/datasets/alvinmanojalex/google-indian-hotel-data).
- Flights: [Indian airline fare dataset](https://www.kaggle.com/datasets/rohitgrewal/airlines-flights-data).
- Trains: [Indian Railways schedules, fares and availability snapshot](https://www.kaggle.com/datasets/bhavyarajdev/indian-railways-schedule-prices-availability-data) (326,643 fare observations + 3,292 schedules; availability remains historical).
- Buses: [India intercity redBus fare snapshot (GitHub)](https://github.com/deeepak-17/intercity-bus-fare-timing-analytics) (31,838 cleaned listings from 8 corridors, scraped 25 Sep 2026; academic-use source, not live inventory).
- Food: [Zomato restaurant dataset](https://www.kaggle.com/datasets/shrutimehta/zomato-restaurants-data).
- Sightseeing: [Indian places-to-visit reviews](https://www.kaggle.com/datasets/ritvik1909/indian-places-to-visit-reviews-data), [all-India destination guide](https://www.kaggle.com/datasets/saketk511/travel-dataset-guide-to-indias-must-see-places), and [Maharashtra/Mumbai/Pune tourist places with Featured Image URLs and coordinates](https://github.com/reyandabreo/Tourist-places-dataset).

Dataset names/slugs can change or be removed by their owners; the downloader records failures rather than silently substituting unrelated data. Check each dataset's license and terms before redistribution or commercial use. The application never invents missing image URLs, coordinates, ratings, fares or links.

## Data cleaning and training

1. Download the selected public Kaggle datasets into `data/raw/<category>/`.
2. Normalize source columns into a common schema.
3. Remove rows with no usable entity name and deduplicate by name + city + locality.
4. Parse numeric price/rating/coordinate fields; invalid ratings and out-of-India coordinates become missing.
5. Preserve source prices, flag statistical outliers for audit, and exclude flagged values from supervised price-model fitting; never impute fake ratings or live fares.
6. Save cleaned data to Parquet and train a separate TF-IDF + cosine-neighbour recommender for every category.
7. Evaluate price models on a grouped holdout where enough distinct entities exist, compare MAE with a training-median baseline, and expose an estimate only when it beats a median-price baseline and holdout MAE is at most 35% of the holdout median. It is never a live quote.

Model artifacts are local under `models/travel/`; cleaned datasets are under `data/processed/`. Large raw data and trained artifacts are intentionally not committed to Git.

## Windows PowerShell setup

```powershell
git clone https://github.com/furrysachin/Multi-Agent-System-Simple.git
cd Multi-Agent-System-Simple
git switch feat/india-only-travel-ai-v2
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
pip install -r requirements-dataset.txt
```

### One-command Windows setup

Activate your project's `.venv`, then run:

```powershell
.\scripts\setup_dataset_pipeline.ps1
```

To store the datasets away from the system drive:

```powershell
.\scripts\setup_dataset_pipeline.ps1 -DataDir "E:\TravelData"
```

The script installs dependencies, downloads the six supported category datasets, cleans them, trains their local recommenders and eligible historical-price models, and leaves `TRAVEL_DATA_DIR` set in that PowerShell session. Keep the same window open when starting FastAPI.

### Train on GitHub Actions (without committing raw datasets)

1. Push this branch and open its pull request.
2. In GitHub, open **Actions → India-only dataset download and training → Run workflow**.
3. The workflow downloads the configured public Indian sources, cleans them, trains the six category models, runs the test suite, and uploads an artifact named `india-travel-trained-artifacts`.
4. Download that artifact from the completed workflow run. It contains cleaned Parquet datasets, trained model files, and `training_report.json`. Raw datasets and model binaries are not committed to Git history.
5. Review per-category holdout metrics and source coverage before using price estimates. A successful training job does not mean every category model is accurate enough to estimate prices.

GitHub-hosted runners are temporary. The uploaded artifact is a build output, not a live model deployment; download it and configure `TRAVEL_DATA_DIR` on the machine or server running the app.

### Dataset acquisition (one-time, not used by the running app)

To avoid filling the Windows system drive, you can store raw datasets, cleaned Parquet files and model binaries on another drive before downloading:

```powershell
$env:TRAVEL_DATA_DIR = "D:\TravelData"
```

The same variable must be set in the terminal used to train and run the app.

Install the dataset extras, then download the public datasets (KaggleHub supports public dataset downloads without storing a Kaggle token):

```powershell
python scripts/download_datasets.py
```

KaggleHub is used only during one-time public dataset acquisition. The running application does not call Kaggle.

### Clean and train all category models

```powershell
python scripts/train_datasets.py
```

Review `data/training_report.json`. Categories without downloaded data will report `no_dataset`; the planner will not invent substitute records.

### Run

Set only the FreeModel and PostgreSQL values in local `.env`:

- `FREEMODEL_API_KEY`
- `FREEMODEL_BASE_URL=https://freemodel.in/v1`
- `FREEMODEL_MODEL=deepseek-v4.1-flash-1017`
- `DATABASE_URL`

```powershell
python -m uvicorn app:app --reload
```

Open http://127.0.0.1:8000.

## Dataset values versus live facts

The planner is deliberately dataset-only at this stage. A historical fare is not a current fare. A hotel row is not a date-specific room offer. A timetable is not live running status. Every numeric dataset price must be labeled as a historical dataset value. Images, links and coordinates are rendered only when they actually exist in the downloaded source.

No booking, payment, reservation or live availability check is performed.
