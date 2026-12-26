# StayScout — React Hotel Search UI

React 18 + Vite frontend for the repository's LangGraph / SerpApi hotel agent.

## Requirements

- Python 3.10+
- Node.js 20+
- A configured `SERPAPI_API_KEY` in the repository-root `.env`

## Run the API

From the repository root:

```powershell
python -m pip install -r requirements.txt
python -m uvicorn hotel_agent.api:app --reload --host 127.0.0.1 --port 8000
```

API health: http://127.0.0.1:8000/health  
Interactive API docs: http://127.0.0.1:8000/docs

## Run the frontend

Open a second terminal:

```powershell
cd frontend
Copy-Item .env.example .env
npm install
npm run dev
```

Open http://localhost:5173.

The frontend calls `POST /api/hotels/search`. The API allows the local Vite origins by default. Set `HOTEL_AGENT_CORS_ORIGINS` to a comma-separated list when deploying to a different origin.

## Features

- Origin, destination, country, dates, travelers and optional nightly budget.
- Google Hotels results with price, rating, reviews, amenities, photos and source links.
- List and OpenStreetMap views when coordinates are available.
- Rating/price filters and sorting.
- Responsive desktop and mobile layout.

Search is research-only. It does not book rooms or process payments. Prices and availability can change and must be confirmed with the provider.
