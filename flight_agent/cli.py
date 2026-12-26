from __future__ import annotations

import argparse
import json

from dotenv import load_dotenv

from .agent import FlightAgent


def main() -> int:
    load_dotenv()
    parser = argparse.ArgumentParser(
        description="Flight research using Google Flights via SerpApi. Never books or pays."
    )
    parser.add_argument("--departure-id", required=True)
    parser.add_argument("--arrival-id", required=True)
    parser.add_argument("--outbound-date", required=True)
    parser.add_argument("--return-date")
    parser.add_argument("--adults", type=int, default=1)
    parser.add_argument("--currency", default="INR")
    parser.add_argument("--max-price", type=int)
    parser.add_argument("--max-stops", type=int)
    parser.add_argument("--limit", type=int, default=5)
    result = FlightAgent().run(vars(parser.parse_args()))
    print(json.dumps(result.model_dump(mode="json"), indent=2, ensure_ascii=False))
    return 1 if result.status == "error" else 0


if __name__ == "__main__":
    raise SystemExit(main())
