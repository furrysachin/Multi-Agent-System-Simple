"""Free Yaanmitra public-page fare fallback (read-only, no booking)."""
from __future__ import annotations

import re
from typing import Any
from urllib.parse import quote

import httpx

BASE_URL = "https://yaanmitra.in/api/public/v1"
CLASS_ALIASES = {
    "1A": {"1A", "FIRSTAC", "FIRSTCLASSAC"},
    "2A": {"2A", "AC2TIER", "SECONDAC"},
    "3A": {"3A", "AC3TIER", "THIRDAC"},
    "3E": {"3E", "AC3ECONOMY"},
    "SL": {"SL", "SLEEPER"},
    "CC": {"CC", "CHAIRCAR"},
    "EC": {"EC", "EXECUTIVECHAIRCAR"},
    "2S": {"2S", "SECONDSEATING"},
}


def _class_code(value: Any) -> str | None:
    if not isinstance(value, str):
        return None
    normalized = re.sub(r"[^A-Z0-9]", "", value.upper())
    for code, aliases in CLASS_ALIASES.items():
        if normalized in aliases:
            return code
    return None


def _train_number(title: Any) -> str | None:
    if not isinstance(title, str):
        return None
    match = re.search(r"(?<!\d)(\d{5})(?!\d)", title)
    return match.group(1) if match else None

def _train_name_key(value: Any) -> str | None:
    if not isinstance(value, str):
        return None

    # Ignore a 5-digit train number if it is included in the title.
    value = re.sub(r"(?<!\d)\d{5}(?!\d)", "", value)
    normalized = re.sub(r"[^a-z0-9]", "", value.casefold())
    return normalized or None


class YaanmitraFareProvider:
    """Fetch listed/estimated public fares with source and freshness metadata."""

    def __init__(self, client: httpx.Client | None = None):
        self.client = client or httpx.Client(timeout=55)
        self._owns_client = client is None

    def close(self) -> None:
        if self._owns_client:
            self.client.close()

    def search(
        self, origin: str, destination: str, journey_date: str, passengers: int = 1
    ) -> dict[str, Any]:
        response = self.client.get(
            f"{BASE_URL}/routes/{quote(origin, safe='')}/{quote(destination, safe='')}",
            params={"date": journey_date, "passengers": str(passengers)},
            headers={"Accept": "application/json"},
        )
        response.raise_for_status()
        body = response.json()
        if not isinstance(body, dict):
            raise TypeError("Yaanmitra returned a malformed response")
        if body.get("date") != journey_date:
            raise ValueError("Yaanmitra fare date does not match requested journey date")
        return body

    def fares_for_route(
        self, origin: str, destination: str, journey_date: str, passengers: int = 1
    ) -> dict[str, dict[str, Any]]:
        body = self.search(origin, destination, journey_date, passengers)
        result: dict[str, dict[str, Any]] = {}
        ambiguous_names: set[str] = set()

        for group in body.get("modes", []):
            if not isinstance(group, dict) or group.get("mode") != "train":
                continue

            for option in group.get("options", []):
                if not isinstance(option, dict):
                    continue

                number = _train_number(option.get("title"))
                name_key = _train_name_key(option.get("title"))

                source = (
                    option.get("source")
                    if isinstance(option.get("source"), dict)
                    else {}
                )
                classes = (
                    option.get("classes")
                    if isinstance(option.get("classes"), list)
                    else []
                )

                for item in classes:
                    if not isinstance(item, dict):
                        continue

                    code = _class_code(item.get("name"))
                    amount = item.get("price")

                    if (
                        code is None
                        or isinstance(amount, bool)
                        or not isinstance(amount, (int, float))
                        or amount <= 0
                    ):
                        continue


                    price_note = option.get("priceNote")

                    if isinstance(price_note, str):
                        match = re.match(
                            r"^\s*([A-Za-z0-9]+)(?:\s*[:\-]|\s+)",
                            price_note,
                        )

                        if match:
                            note_class = _class_code(match.group(1))
                            if note_class and note_class != code:
                                price_note = None

                    fare = {
                        "amount": amount,
                        "fare_type": option.get("fare"),
                        "price_note": price_note,
                        "source": source.get("name"),
                        "source_url": source.get("url"),
                        "read_at": option.get("readAt") or body.get("readAt"),
                        "data_status": body.get("data"),
                        "journey_date": body.get("date"),
                        "passengers": body.get("passengers"),
                        "booking_links": option.get("bookingLinks", []),
                        "attribution": body.get("attribution") or "Data via Yaanmitra",
                    }

                    if number:
                        result[f"{number}:{code}"] = fare

                    if name_key:
                        key = f"name:{name_key}:{code}"

                        if key in result:
                            ambiguous_names.add(key)
                        else:
                            result[key] = fare

        # Never expose a name key if multiple trains share that normalized name.
        for key in ambiguous_names:
            result.pop(key, None)

        return result
