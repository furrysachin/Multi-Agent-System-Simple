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
        return "No web research results were returned. Availability and prices are unverified."

    formatted = []
    for index, item in enumerate(results, 1):
        title = item.get("title") or "Untitled result"
        url = item.get("url") or "URL unavailable"
        snippet = (item.get("content") or "").strip()
        # Goa and Genoa are easily confused in search snippets; discard explicit
        # Genoa/Italy references before they enter the itinerary evidence.
        if re.search(r"\b(genoa|italy|liguria)\b", f"{title} {url} {snippet}", re.I) and re.search(r"\bgoa\b", query, re.I):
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



def tavily_hotel_search(destination: str, dates: str, travelers: int = 1, max_results: int = 5) -> dict:
    """Focused hotel fallback: collect only property, location, price evidence and image URLs."""
    api_key = os.getenv("TAVILY_API_KEY")
    if not api_key:
        return {"status": "not_configured", "provider": "Tavily Web Search",
                "reason": "TAVILY_API_KEY is missing."}
    query = (
        f"Hotels in {destination}. Find hotel name, exact area/address, "
        f"displayed room price and currency for {dates} for {travelers} guests, "
        "and direct hotel photo/image URL if available. Prefer official hotel pages "
        "and reputable booking sites. Return source URLs. Do not return attractions or restaurants."
    )
    try:
        client = TavilyClient(api_key=api_key)
        response = client.search(query=query, max_results=max(1, min(max_results, 8)),
                                 include_images=True)
        rows = []
        for item in response.get("results", []):
            rows.append({
                "name": item.get("title"),
                "source_url": item.get("url"),
                "evidence": (item.get("content") or "")[:700],
                "image_url": item.get("image") or item.get("image_url"),
                "price": None,
                "price_status": "not_extracted",
                "location": None,
            })
        images = response.get("images") or []
        for index, image in enumerate(images):
            if index < len(rows) and isinstance(image, str) and not rows[index].get("image_url"):
                rows[index]["image_url"] = image
        return {
            "status": "web_results" if rows else "no_web_results",
            "provider": "Tavily Web Search",
            "destination": destination,
            "dates": dates,
            "travelers": travelers,
            "hotels": rows,
            "retrieved_at": __import__("datetime").datetime.now(__import__("datetime").timezone.utc).isoformat(),
            "note": "Search snippets are web research only. Prices, exact location and images are included only when explicitly present in source evidence; availability is not live-verified.",
        }
    except Exception as exc:
        return {"status": "provider_error", "provider": "Tavily Web Search",
                "reason": f"{type(exc).__name__}: {str(exc)[:180]}"}
