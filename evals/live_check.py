from __future__ import annotations

import json
import time
from datetime import date, timedelta

from dotenv import load_dotenv

from hotel_agent.agent import HotelAgent


def main() -> int:
    load_dotenv()
    agent = HotelAgent()
    check_in = date.today() + timedelta(days=14)
    check_out = check_in + timedelta(days=2)
    for city in ("Goa", "Jaipur", "Manali"):
        started = time.perf_counter()
        result = agent.run({
            "origin": "Pune",
            "destination": city,
            "country": "India",
            "start_date": check_in.isoformat(),
            "end_date": check_out.isoformat(),
            "travelers": 2,
        })
        elapsed = round(time.perf_counter() - started, 2)
        report = {
            "city": city,
            "status": result.status,
            "hotels_found": len(result.hotels),
            "with_price": sum(h.nightly_price is not None for h in result.hotels),
            "with_rating": sum(h.rating is not None for h in result.hotels),
            "with_image": sum(h.image_url is not None for h in result.hotels),
            "time_seconds": elapsed,
            "errors": result.warnings,
        }
        print(json.dumps(report, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
