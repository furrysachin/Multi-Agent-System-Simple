from __future__ import annotations
import argparse, json
from datetime import date
from dotenv import load_dotenv
from .agent import HotelAgent
from .models import HotelRequest

def main() -> int:
    load_dotenv()
    parser = argparse.ArgumentParser(description="Evidence-grounded hotel research. Never books or pays.")
    parser.add_argument("--origin", required=True)
    parser.add_argument("--destination", required=True)
    parser.add_argument("--country", required=True)
    parser.add_argument("--start-date", required=True, type=date.fromisoformat)
    parser.add_argument("--end-date", required=True, type=date.fromisoformat)
    parser.add_argument("--travelers", required=True, type=int)
    args = parser.parse_args()
    request = HotelRequest(origin=args.origin, destination=args.destination, country=args.country, start_date=args.start_date, end_date=args.end_date, travelers=args.travelers)
    result = HotelAgent().run(request)
    print(json.dumps(result.model_dump(mode="json"), indent=2, ensure_ascii=False))
    return 0 if result.status != "error" else 1

if __name__ == "__main__":
    raise SystemExit(main())
