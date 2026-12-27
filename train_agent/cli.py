"""Command-line entry point for the RailRadar train research agent."""
from __future__ import annotations

import argparse
import json
from collections.abc import Sequence
from datetime import date

from dotenv import load_dotenv

from .agent import TrainAgent


def main(argv: Sequence[str] | None = None) -> int:
    """Run a train search and print a machine-readable JSON response."""
    load_dotenv()
    parser = argparse.ArgumentParser(
        description="Search Indian Railways trains and indicative fares (no booking)."
    )
    parser.add_argument("origin", help="Origin station or city, e.g. Pune")
    parser.add_argument("destination", help="Destination station or city, e.g. Goa")
    parser.add_argument("day", type=date.fromisoformat, metavar="YYYY-MM-DD")
    parser.add_argument("--travel-class", default="3A", help="Coach class (default: 3A)")
    parser.add_argument("--fares", type=int, default=3, help="Maximum fare lookups (0-8)")
    parser.add_argument("--passengers", type=int, default=1, help="Passenger count (1-6)")
    parser.add_argument("--limit", type=int, default=8, help="Maximum trains to return (1-50)")
    args = parser.parse_args(argv)

    with TrainAgent() as agent:
        result = agent.run(
            args.origin,
            args.destination,
            args.day,
            travel_class=args.travel_class,
            fares=args.fares,
            limit=args.limit,
            passengers=args.passengers,
        )

    print(json.dumps(result, ensure_ascii=False, indent=2, default=str))
    return 0 if result.get("status") in {"success", "no_results"} else 1


if __name__ == "__main__":
    raise SystemExit(main())
