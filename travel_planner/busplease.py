"""Read-only BusPlease MCP adapter for live Indian intercity bus search.

The provider exposes a public Streamable HTTP MCP endpoint. No API key,
username or password is required. This client only calls search_buses.
"""
from __future__ import annotations

import json
from datetime import date, datetime, timezone
from typing import Any

import requests
from travel_planner.destinations import route_identity_matches

MCP_URL = "https://busplease.com/api/mcp"
MCP_PROTOCOL_VERSION = "2025-06-18"
TIMEOUT = (5, 25)


class BusPleaseError(RuntimeError):
    """Raised when the public BusPlease MCP service cannot be queried."""


def _decode_rpc_response(response: requests.Response) -> dict[str, Any]:
    if response.status_code == 202:
        return {}
    response.raise_for_status()
    content_type = response.headers.get("content-type", "")
    if "text/event-stream" in content_type:
        payload = None
        for line in response.text.splitlines():
            if line.startswith("data:"):
                raw = line[5:].strip()
                if raw:
                    payload = json.loads(raw)
        if payload is None:
            raise BusPleaseError("BusPlease MCP returned an empty event stream.")
        return payload
    try:
        payload = response.json()
    except ValueError as exc:
        raise BusPleaseError("BusPlease MCP returned a non-JSON response.") from exc
    if not isinstance(payload, dict):
        raise BusPleaseError("BusPlease MCP returned an unexpected response.")
    return payload


def _rpc(session: requests.Session, message: dict[str, Any],
         session_id: str | None = None, notification: bool = False) -> dict[str, Any]:
    headers = {
        "Content-Type": "application/json",
        "Accept": "application/json, text/event-stream",
        "MCP-Protocol-Version": MCP_PROTOCOL_VERSION,
    }
    if session_id:
        headers["MCP-Session-Id"] = session_id
    response = session.post(MCP_URL, json=message, headers=headers, timeout=TIMEOUT)
    returned_session = response.headers.get("Mcp-Session-Id") or response.headers.get("mcp-session-id")
    if returned_session:
        session.headers["MCP-Session-Id"] = returned_session
    if notification and response.status_code == 202:
        return {}
    return _decode_rpc_response(response)


def _call_search_buses(arguments: dict[str, Any]) -> dict[str, Any]:
    """Initialize MCP, discover search_buses, and invoke its read-only tool."""
    with requests.Session() as session:
        initialize = _rpc(session, {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "initialize",
            "params": {
                "protocolVersion": MCP_PROTOCOL_VERSION,
                "capabilities": {},
                "clientInfo": {"name": "agentic-travel-planner", "version": "1.0.0"},
            },
        })
        if initialize.get("error"):
            raise BusPleaseError(initialize["error"].get("message", "MCP initialization failed."))
        session_id = None
        # _rpc stores an MCP-Session-Id on the requests session when the server issues one.
        _rpc(session, {
            "jsonrpc": "2.0",
            "method": "notifications/initialized",
            "params": {},
        }, session_id=session_id, notification=True)

        tools_response = _rpc(session, {
            "jsonrpc": "2.0",
            "id": 2,
            "method": "tools/list",
            "params": {},
        }, session_id=session_id)
        if tools_response.get("error"):
            raise BusPleaseError(tools_response["error"].get("message", "Could not list BusPlease tools."))
        tools = (tools_response.get("result") or {}).get("tools") or []
        if not any(tool.get("name") == "search_buses" for tool in tools):
            raise BusPleaseError("BusPlease does not currently advertise the search_buses tool.")

        call_response = _rpc(session, {
            "jsonrpc": "2.0",
            "id": 3,
            "method": "tools/call",
            "params": {"name": "search_buses", "arguments": arguments},
        }, session_id=session_id)
        if call_response.get("error"):
            raise BusPleaseError(call_response["error"].get("message", "Bus search failed."))
        result = call_response.get("result") or {}
        if result.get("isError"):
            blocks = result.get("content") or []
            message = " ".join(block.get("text", "") for block in blocks if isinstance(block, dict))
            raise BusPleaseError(message or "BusPlease search returned an error.")
        return result


def _extract_bus_data(result: dict[str, Any]) -> dict[str, Any]:
    structured = result.get("structuredContent")
    if isinstance(structured, dict):
        return structured
    for block in result.get("content") or []:
        if not isinstance(block, dict) or block.get("type") != "text":
            continue
        raw = block.get("text", "")
        try:
            parsed = json.loads(raw)
            if isinstance(parsed, dict):
                return parsed
        except (TypeError, ValueError):
            continue
    return {"provider_text": result.get("content", [])}


def search_buses(
    origin: str | None,
    destination: str | None,
    journey_date: str | None,
    *,
    bus_kind: str | None = None,
    ac: bool | None = None,
    sort: str = "departure",
) -> dict[str, Any]:
    """Search live provider-listed buses, fares and seats-left for one route/date."""
    if not (origin and destination and journey_date):
        return {
            "status": "not_requested",
            "provider": "BusPlease",
            "reason": "Origin city, destination city and journey date are required.",
        }
    if origin.strip().casefold() == destination.strip().casefold():
        return {"status": "invalid_route", "provider": "BusPlease",
                "reason": "Origin and destination must be different."}
    try:
        date.fromisoformat(journey_date)
    except (TypeError, ValueError):
        return {"status": "invalid_date", "provider": "BusPlease",
                "reason": "Journey date must use YYYY-MM-DD."}

    arguments: dict[str, Any] = {
        "from": origin.strip(),
        "to": destination.strip(),
        "date": journey_date,
        "sort": sort,
    }
    if bus_kind:
        arguments["bus_kind"] = bus_kind
    if ac is not None:
        arguments["ac"] = ac

    try:
        raw = _call_search_buses(arguments)
        if raw.get("isError"):
            blocks = raw.get("content") or []
            message = " ".join(
                block.get("text", "") for block in blocks if isinstance(block, dict)
            )
            raise BusPleaseError(message or "BusPlease search returned an error.")
        data = _extract_bus_data(raw)
        actual_origin = data.get("from") or origin.strip()
        actual_destination = data.get("to") or destination.strip()
        if not route_identity_matches(origin, destination, actual_origin, actual_destination):
            return {
                "status": "destination_mismatch", "provider": "BusPlease",
                "origin": actual_origin, "destination": actual_destination,
                "rejected_destination_records": len(data.get("buses") or []),
                "buses": [],
                "reason": "Provider route does not match the requested origin and destination; results were discarded.",
            }
        raw_buses = data.get("buses") or []
        buses = []
        for bus in raw_buses:
            if not isinstance(bus, dict):
                continue
            bus_origin = bus.get("from") or bus.get("origin") or actual_origin
            bus_destination = bus.get("to") or bus.get("destination") or actual_destination
            if route_identity_matches(origin, destination, bus_origin, bus_destination):
                buses.append(bus)
        rejected_buses = len(raw_buses) - len(buses)
        return {
            "status": "bus_results" if buses else ("destination_mismatch" if rejected_buses else "no_buses_found"),
            "provider": "BusPlease",
            "origin": actual_origin,
            "destination": actual_destination,
            "journey_date": data.get("date") or journey_date,
            "rejected_destination_records": rejected_buses,
            "count": len(buses),
            "total_buses": data.get("total_buses"),
            "api_calls": 1,
            "buses": buses,
            "search_url": data.get("search_url"),
            "filters": data.get("filters") or {},
            "ignored_filters": data.get("ignored") or [],
            "retrieved_at": datetime.now(timezone.utc).isoformat(),
            "note": (
                "Live provider-listed departures, fares and seats-left count. "
                "Availability and fares can change; open the provider seat page to recheck. "
                "This application does not reserve or book tickets."
            ),
        }
    except (requests.RequestException, BusPleaseError, ValueError) as exc:
        return {"status": "provider_error", "provider": "BusPlease",
                "reason": str(exc)[:240]}
