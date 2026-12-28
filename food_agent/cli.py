from __future__ import annotations

import argparse
import json

from dotenv import load_dotenv

from .agent import FoodAgent


def main() -> int:
    load_dotenv()
    parser = argparse.ArgumentParser(description="Food search. Never orders or pays.")
    parser.add_argument("--query", default="restaurants")
    parser.add_argument("--location")
    parser.add_argument("--latitude", type=float)
    parser.add_argument("--longitude", type=float)
    parser.add_argument("--min-rating", type=float)
    parser.add_argument("--max-distance-km", type=float)
    parser.add_argument("--open-now", action="store_true")
    parser.add_argument("--limit", type=int, default=5)
    result = FoodAgent().run(vars(parser.parse_args()))
    print(json.dumps(result.model_dump(mode="json"), indent=2, ensure_ascii=False))
    return 1 if result.status == "error" else 0


if __name__ == "__main__":
    raise SystemExit(main())
