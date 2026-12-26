from __future__ import annotations

import argparse
import json
from datetime import date

from dotenv import load_dotenv

from .agent import HotelAgent
from .models import HotelRequest


def main() -> int:
    load_dotenv()
    parser = argparse.ArgumentParser(
        description="SerpApi Google Hotels research. Never books or pays."
    )
    parser.add_argument("--origin", required=True)
    parser.add_argument("--destination", required=True)
    parser.add_argument("--country", required=True)
    parser.add_argument("--start-date", required=True, type=date.fromisoformat)
    parser.add_argument("--end-date", required=True, type=date.fromisoformat)
    parser.add_argument("--travelers", required=True, type=int)
    parser.add_argument("--currency", default="INR")
    parser.add_argument("--max-nightly-price", type=int)
    parser.add_argument("--limit", type=int, default=5)
    args = parser.parse_args()

    request = HotelRequest(
        origin=args.origin,
        destination=args.destination,
        country=args.country,
        start_date=args.start_date,
        end_date=args.end_date,
        travelers=args.travelers,
        currency=args.currency,
        max_nightly_price=args.max_nightly_price,
        limit=args.limit,
    )
    result = HotelAgent().run(request)
    print(json.dumps(result.model_dump(mode="json"), indent=2, ensure_ascii=False))
    return 1 if result.status == "error" else 0


if __name__ == "__main__":
    raise SystemExit(main())
