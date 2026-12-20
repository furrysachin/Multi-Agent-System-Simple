# Streaming and local Docker verification

## True incremental responses

The web client uses `POST /chat/stream` and consumes Server-Sent Events (SSE). The writer sends `stream: true` to the configured FreeModel OpenAI-compatible endpoint. Each `choices[0].delta.content` chunk is forwarded through LangGraph custom stream events and emitted to the browser immediately. Research stages still run concurrently before synthesis; streaming starts when the writer begins producing text, not while external providers are still searching.

If the configured gateway does not support OpenAI-compatible SSE, the writer reports a safe failure and the existing evidence-based fallback is returned. Do not silently claim token streaming if the provider returns a single non-streaming completion.

## Local checks (Windows PowerShell)

```powershell
python -m pip install -r requirements-dev.txt
python -m compileall -q .
node --check static/app.js
python -m pytest -q
docker build -t travel-assistant:local .
```

Run the container only after configuring the existing API keys and PostgreSQL connection string:

```powershell
docker run --rm -p 8000:8000 --env-file .env travel-assistant:local
```

Then verify `http://localhost:8000/health` and send a request through the UI. The health endpoint is liveness-only; it does not prove that external providers are reachable.

## Free-tier and credentials

Use the repository's existing FreeModel, API.SH, Tavily, BusPlease and PostgreSQL configuration. No paid service or new secret is introduced by this change. Never commit `.env`. GitHub Actions builds the Docker image but does not publish it to a paid registry.
