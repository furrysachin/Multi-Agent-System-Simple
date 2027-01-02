# YatraAI — Multi-Agent Travel Planner

A LangGraph-powered travel research assistant that coordinates flight, train, hotel and local-food agents in parallel, then calculates transparent trip-budget scenarios. The React interface is a GPT-style chat workspace. The application researches only: it never books or pays.

## What it does

- Accepts natural-language route prompts such as “Plan a 3 day trip from Delhi to Pune for 2 people”.
- Runs flight, train, hotel and local-food research as parallel LangGraph branches.
- Shows flight prices, airline/flight numbers, departure and arrival times, stops and duration.
- Shows train numbers, stations, timings, duration, class and available fare provenance.
- Shows hotel photos, source links, ratings, review counts, amenities and stay prices when supplied by Google Hotels.
- Shows local restaurants, cuisine/type, ratings, review counts, price labels, addresses and map links.
- Calculates food estimates from an editable per-person daily budget and computes separate flight and train scenarios.
- Preserves missing prices as unavailable instead of inventing them; warnings identify excluded or estimated costs.

## Budget rules

- A 3-day trip uses 2 hotel nights (checkout on day 3).
- Food estimate = daily per-person budget × travellers × trip days.
- Hotel estimate uses the source stay total when available; otherwise nightly price × nights × rooms.
- Flight and train are alternative transport choices. Their totals are never added together.
- Flight provider quote is used as returned for the requested adult count.
- Train totals use fare passenger provenance: a one-passenger fare is multiplied by group size; a multi-passenger public quote is accepted only when its passenger count matches.
- Local transport, paid attractions, shopping, and unlisted taxes/fees are excluded and disclosed.

## Requirements

- Python 3.11+
- Node.js 20+
- SERPAPI_API_KEY for Google Flights, Google Hotels and Google Maps food search
- RAILRADAR_API_KEY for train schedules and RailRadar fares; the read-only Yaanmitra public fare fallback may provide listed fares when available
- Optional FREEMODEL_API_KEY for natural-language intent extraction using the OpenAI-compatible FreeModel endpoint. Without it, a conservative route/date parser is used.

## Train-agent requirements and troubleshooting

- Train schedules and station resolution require a valid `RAILRADAR_API_KEY`. Without it, the train agent returns a clear configuration error and cannot search schedules.
- Yaanmitra is used only as a read-only public fare fallback after RailRadar has returned train schedules; it is not a schedule-search fallback.
- If no trains are returned, check the key, provider quota, route station codes, journey date and the agent warnings. City aliases resolve to a primary station where configured (for example, Chennai → MAS, Delhi → NDLS, Goa → MAO/Madgaon).
- Fare data can be unavailable even when a train schedule is found. The UI must show the schedule and mark the fare as unavailable rather than hiding the train or inventing a price.

## Setup — Windows PowerShell

1. Checkout feature/travel-planner-chatbot.
2. Create and activate a Python virtual environment.
3. Install dependencies with: python -m pip install -r requirements.txt
4. Copy .env.example to .env and add provider keys locally.
5. Install frontend dependencies with: npm ci --prefix frontend
6. Copy frontend/.env.example to frontend/.env.
7. Start the API with: uvicorn travel_planner.api:app --reload --host 127.0.0.1 --port 8000
8. Start the frontend in another terminal with: npm run dev --prefix frontend
9. Open http://localhost:5173. API health: http://127.0.0.1:8000/health

## API

- POST /api/trips/chat — natural-language route prompt plus date/group settings; asks for a departure date when missing.
- POST /api/trips/plan — structured TripRequest for direct API clients.

Example request fields: origin=Delhi, destination=Pune, departure_date=2027-01-15, days=3, travelers=2, rooms=1, travel_class=3A, food_budget_per_person_per_day=900, currency=INR.

Flight search uses an explicit IATA city mapping. Unknown cities are not guessed; flight search returns a warning while other agents can still run.

## Quality checks

Run Python compileall, Ruff, pytest, npm ci and npm run build. Golden datasets are stored under evals/. CI validates JSONL structure and runs the regression suite. Provider tests use mocked responses and do not consume search credits.

## Safety and accuracy

- Search and comparison only; no ticket or hotel booking and no payment.
- Provider prices and availability can change; open the linked source to confirm.
- Unknown/missing fares, ratings, images and coordinates remain unavailable.
- Food spend is a planning estimate, not a restaurant quote.
- A missing IATA mapping is not guessed.
