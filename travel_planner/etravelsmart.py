"""eTravelSmart bus search adapter.

Read-only search and seat-layout operations. Ticket blocking, booking and
cancellation are intentionally not exposed by this portfolio application.
"""
from __future__ import annotations

import os
import re
import time
from datetime import date, datetime, timezone
from threading import Lock
from typing import Any
from urllib.parse import urlparse

import requests
from requests.auth import HTTPDigestAuth

_TIMEOUT = (5, 20)
_STATION_CACHE_TTL_SECONDS = 23 * 60 * 60
_station_cache: dict[str, Any] = {"expires_at": 0.0, "data": None}
_station_lock = Lock()


class ETravelSmartConfigurationError(RuntimeError):
    """Raised when the ETS account or API URL is not configured."""


def _configuration() -> tuple[str, HTTPDigestAuth]:
    base_url = os.getenv("ETRAVELSMART_API_BASE_URL", "").strip().rstrip("/")
    username = os.getenv("ETRAVELSMART_USERNAME", "").strip()
    password = os.getenv("ETRAVELSMART_PASSWORD", "")
    if not (base_url and username and password):
        raise ETravelSmartConfigurationError(
            "Set ETRAVELSMART_API_BASE_URL, ETRAVELSMART_USERNAME and ETRAVELSMART_PASSWORD."
        )
    parsed = urlparse(base_url)
    if parsed.scheme != "https" and os.getenv("ETRAVELSMART_ALLOW_HTTP", "").lower() != "true":
        raise ETravelSmartConfigurationError(
            "ETRAVELSMART_API_BASE_URL must use HTTPS. HTTP is allowed only for local provider testing."
        )
    if not parsed.netloc:
        raise ETravelSmartConfigurationError("ETRAVELSMART_API_BASE_URL is not a valid URL.")
    return base_url, HTTPDigestAuth(username, password)


def _get(path: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
    base_url, auth = _configuration()
    response = requests.get(
        f"{base_url}/{path.lstrip('/')}",
        params=params or {},
        auth=auth,
        headers={"Accept": "application/json"},
        timeout=_TIMEOUT,
    )
    response.raise_for_status()
    payload = response.json()
    if not isinstance(payload, dict):
        raise ValueError("eTravelSmart returned an unexpected response format.")
    status = payload.get("apiStatus") or {}
    if status and status.get("success") is False:
        raise RuntimeError(status.get("message") or "eTravelSmart request failed.")
    return payload


def _valid_date(value: str) -> bool:
    try:
        date.fromisoformat(value)
        return True
    except (TypeError, ValueError):
        return False


def get_stations(force_refresh: bool = False) -> dict[str, Any]:
    """Return ETS station list, cached for <24h to limit provider load."""
    now = time.time()
    with _station_lock:
        if not force_refresh and _station_cache["data"] is not None and now < _station_cache["expires_at"]:
            return {**_station_cache["data"], "cached": True}
        try:
            payload = _get("getStations")
            stations = payload.get("stationList") or []
            result = {
                "status": "station_results" if stations else "no_stations",
                "provider": "eTravelSmart",
                "stations": stations,
                "count": len(stations),
                "retrieved_at": datetime.now(timezone.utc).isoformat(),
                "cached": False,
                "note": "Station names are used in available-bus search; stationId is not required by the supplied ETS FAQ.",
            }
            _station_cache["data"] = result
            _station_cache["expires_at"] = now + _STATION_CACHE_TTL_SECONDS
            return result
        except ETravelSmartConfigurationError as exc:
            return {"status": "not_configured", "provider": "eTravelSmart", "reason": str(exc)}
        except (requests.RequestException, ValueError, RuntimeError) as exc:
            return {"status": "provider_error", "provider": "eTravelSmart", "reason": str(exc)[:240]}


def search_available_buses(
    source_city: str | None,
    destination_city: str | None,
    journey_date: str | None,
) -> dict[str, Any]:
    """Search read-only bus inventory by city names and YYYY-MM-DD journey date."""
    provider = "eTravelSmart"
    if not (source_city and destination_city and journey_date):
        return {"status": "not_requested", "provider": provider,
                "reason": "Source city, destination city and journey date are required."}
    if source_city.strip().casefold() == destination_city.strip().casefold():
        return {"status": "invalid_route", "provider": provider,
                "reason": "Source and destination cities must be different."}
    if not _valid_date(journey_date):
        return {"status": "invalid_date", "provider": provider,
                "reason": "Journey date must use YYYY-MM-DD."}
    try:
        payload = _get("getAvailableBuses", {
            "sourceCity": source_city.strip(),
            "destinationCity": destination_city.strip(),
            "doj": journey_date,
        })
        buses = payload.get("apiAvailableBuses") or []
        return {
            "status": "bus_results" if buses else "no_buses_found",
            "provider": provider,
            "source_city": source_city.strip(),
            "destination_city": destination_city.strip(),
            "journey_date": journey_date,
            "buses": buses,
            "count": len(buses),
            "retrieved_at": datetime.now(timezone.utc).isoformat(),
            "note": "Provider-reported bus inventory and fares; recheck seat and fare before booking. This app does not book tickets.",
        }
    except ETravelSmartConfigurationError as exc:
        return {"status": "not_configured", "provider": provider, "reason": str(exc)}
    except (requests.RequestException, ValueError, RuntimeError) as exc:
        return {"status": "provider_error", "provider": provider, "reason": str(exc)[:240]}


def get_bus_layout(
    source_city: str | None,
    destination_city: str | None,
    journey_date: str | None,
    inventory_type: int | None,
    route_schedule_id: str | None,
) -> dict[str, Any]:
    """Read-only seat layout for a selected ETS bus service."""
    provider = "eTravelSmart"
    if not all([source_city, destination_city, journey_date, inventory_type is not None, route_schedule_id]):
        return {"status": "not_requested", "provider": provider,
                "reason": "Source, destination, journey date, inventoryType and routeScheduleId are required."}
    if not _valid_date(journey_date):
        return {"status": "invalid_date", "provider": provider,
                "reason": "Journey date must use YYYY-MM-DD."}
    try:
        payload = _get("getBusLayout", {
            "sourceCity": source_city.strip(),
            "destinationCity": destination_city.strip(),
            "doj": journey_date,
            "inventoryType": inventory_type,
            "routeScheduleId": route_schedule_id,
        })
        seats = payload.get("seats") or []
        return {
            "status": "seat_layout" if seats else "no_seat_layout",
            "provider": provider,
            "inventory_type": payload.get("inventoryType", inventory_type),
            "boarding_points": payload.get("boardingPoints") or [],
            "dropping_points": payload.get("droppingPoints") or [],
            "seats": seats,
            "service_tax_applicable": payload.get("serviceTaxApplicable"),
            "retrieved_at": datetime.now(timezone.utc).isoformat(),
            "note": "Seat availability and fares can change; refresh before any booking. No booking is performed.",
        }
    except ETravelSmartConfigurationError as exc:
        return {"status": "not_configured", "provider": provider, "reason": str(exc)}
    except (requests.RequestException, ValueError, RuntimeError) as exc:
        return {"status": "provider_error", "provider": provider, "reason": str(exc)[:240]}
