# Dataset-Only AI Travel Planner

A Python + FastAPI + LangGraph travel planner that uses downloaded Indian travel datasets and FreeModel for language reasoning. The runtime does **not** call hotel, flight, train, bus, restaurant, attraction, cab, map, routing, weather, or web-search APIs.

## Architecture

```mermaid
flowchart TD
    U[User trip request] --> A[Request Analyzer]
    A --> H[Hotel Agent]
    A --> F[Flight Agent]
    A --> T[Train Agent]
    A --> B[Bus Agent]
    A --> C[Cab Agent]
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
| Sightseeing | Indian places-to-visit dataset | Place names/reviews and coordinates only if present | Entry fee/opening hours are not assumed |
| Cabs | Indian cab fare sample | Historical sample fare patterns where city coverage exists | No live cab quote or dispatch |

Dataset sources and caveats are listed in `data/dataset_manifest.json`. Initial public sources:
- Hotels: [Goibibo Indian Hotels (4,000 records)](https://www.kaggle.com/datasets/PromptCloudHQ/hotels-on-goibibo) and [OYO Hotel Dataset](https://www.kaggle.com/datasets/jiscecseaiml/oyo-hotel-dataset) and [Google Indian Hotel Data 2023](https://www.kaggle.com/datasets/alvinmanojalex/google-indian-hotel-data).
- Flights: [Indian airline fare dataset](https://www.kaggle.com/datasets/rohitgrewal/airlines-flights-data).
- Trains: [Indian Railways schedules, fares and availability snapshot](https://www.kaggle.com/datasets/bhavyarajdev/indian-railways-schedule-prices-availability-data) (326,643 fare observations + 3,292 schedules; availability remains historical).
- Buses: [India intercity redBus fare snapshot (GitHub)](https://github.com/deeepak-17/intercity-bus-fare-timing-analytics) (31,838 cleaned listings from 8 corridors, scraped 25 Sep 2026; academic-use source, not live inventory).
- Food: [Zomato restaurant dataset](https://www.kaggle.com/datasets/shrutimehta/zomato-restaurants-data).
- Sightseeing: [Indian places-to-visit reviews](https://www.kaggle.com/datasets/ritvik1909/indian-places-to-visit-reviews-data), [all-India destination guide](https://www.kaggle.com/datasets/saketk511/travel-dataset-guide-to-indias-must-see-places), and [Maharashtra/Mumbai/Pune tourist places with Featured Image URLs and coordinates](https://github.com/reyandabreo/Tourist-places-dataset).
- Cabs: [Indian city cab fare sample](https://www.kaggle.com/datasets/jessiasusanjohn/cab-fares-surge-pricing-in-cities-india).

Dataset names/slugs can change or be removed by their owners; the downloader records failures rather than silently substituting unrelated data. Check each dataset's license and terms before redistribution or commercial use. The application never invents missing image URLs, coordinates, ratings, fares or links.

## Data cleaning and training

1. Download the selected public Kaggle datasets into `data/raw/<category>/`.
2. Normalize source columns into a common schema.
3. Remove rows with no usable entity name and deduplicate by name + city + locality.
4. Parse numeric price/rating/coordinate fields; invalid ratings and out-of-India coordinates become missing.
5. Flag extreme price outliers using a conservative IQR rule; do not impute fake prices or ratings.
6. Save cleaned data to Parquet and train a separate TF-IDF + cosine-neighbour recommender for every category.
7. Train a separate Random Forest price-estimation model only when a category has enough valid historical price observations. It is not a live quote.

Model artifacts are local under `models/travel/`; cleaned datasets are under `data/processed/`. Large raw data and trained artifacts are intentionally not committed to Git.

## Windows PowerShell setup

```powershell
git clone https://github.com/furrysachin/Multi-Agent-System-Simple.git
cd Multi-Agent-System-Simple
git switch feat/dataset-only-travel-agents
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

The script installs dependencies, downloads all configured datasets, cleans them, trains the seven category models, and leaves `TRAVEL_DATA_DIR` set in that PowerShell session. Keep the same window open when starting FastAPI.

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

The planner is deliberately dataset-only at this stage. A historical fare is not a current fare. A hotel row is not a date-specific room offer. A timetable is not live running status. A cab fare sample is not a current quote. Every numeric dataset price must be labeled as a historical dataset value. Images, links and coordinates are rendered only when they actually exist in the downloaded source.

No booking, payment, reservation or live availability check is performed.
