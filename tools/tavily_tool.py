import os
import re
from dotenv import load_dotenv
from tavily import TavilyClient

load_dotenv()

def tavily_search(query: str, max_results: int = 5) -> str:
    """Return clearly attributed web research; this is not live hotel inventory."""
    api_key = os.getenv("TAVILY_API_KEY")
    if not api_key:
        raise RuntimeError("TAVILY_API_KEY is missing. Add it to your .env file.")

    client = TavilyClient(api_key=api_key)
    response = client.search(query=query, max_results=max(1, min(max_results, 10)))
    results = response.get("results", [])

    if not results:
        return "No hotel web search results were returned. Availability and prices are unverified."

    formatted = []
    for index, item in enumerate(results, 1):
        title = item.get("title") or "Untitled result"
        url = item.get("url") or "URL unavailable"
        snippet = (item.get("content") or "").strip()
        # Goa and Genoa are easily confused in search snippets; discard explicit
        # Genoa/Italy references before they enter the itinerary evidence.
        if re.search(r"\\b(genoa|italy|liguria)\\b", f"{title} {url} {snippet}", re.I) and re.search(r"\\bgoa\\b", query, re.I):
            continue
        if len(snippet) > 400:
            snippet = snippet[:397].rsplit(" ", 1)[0] + "..."
        formatted.append(f"{index}. {title}\nSource: {url}\nSummary: {snippet or 'No summary provided.'}")

    if not formatted:
        return "No destination-verified web research results were returned. Availability and prices are unverified."
    return (
        "WEB SEARCH RESULTS ONLY — NOT CONFIRMED HOTEL AVAILABILITY OR PRICES.\n\n"
        + "\n\n".join(formatted)
    )
