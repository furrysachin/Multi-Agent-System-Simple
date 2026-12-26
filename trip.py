"""Research a train journey, destination hotel options and nearby food.

Example:
    python trip.py Pune Delhi 2027-01-10 --nights 2
This script searches only; it never books or pays.
"""
import argparse
from datetime import date, timedelta

from dotenv import load_dotenv

from food_agent import FoodAgent
from hotel_agent import HotelAgent
from train_agent import TrainAgent


def main() -> None:
    load_dotenv()
    parser = argparse.ArgumentParser(description="Train, hotel and food research")
    parser.add_argument("origin")
    parser.add_argument("destination")
    parser.add_argument("day", type=date.fromisoformat)
    parser.add_argument("--travel-class", default="3A")
    parser.add_argument("--nights", type=int, default=2)
    parser.add_argument("--travelers", type=int, default=1)
    args = parser.parse_args()

    if args.nights < 1 or args.travelers < 1:
        parser.error("--nights and --travelers must be at least 1")

    with TrainAgent() as train_agent:
        trains = train_agent.run(
            args.origin, args.destination, args.day, args.travel_class
        )
    print(f"\n=== TRAINS {args.origin} → {args.destination} ({args.day}) ===")
    for train in trains["trains"]:
        fare = f"₹{train['fare']:.0f}" if train["fare"] is not None else "fare unavailable"
        print(
            f"{train['number']} {train['name']} | "
            f"{train['from']} {train['departure']} → {train['to']} {train['arrival']} | "
            f"{train['duration'] or 'duration unavailable'} | {fare}"
        )
    for warning in trains["warnings"]:
        print(warning)

    # Assumption: destination hotel check-in is the day after train departure.
    check_in = args.day + timedelta(days=1)
    hotels = HotelAgent().run({
        "origin": args.origin,
        "destination": args.destination,
        "country": "India",
        "start_date": check_in,
        "end_date": check_in + timedelta(days=args.nights),
        "travelers": args.travelers,
    })
    print("\n=== HOTELS ===")
    for hotel in hotels.hotels:
        price = (
            f"₹{hotel.nightly_price:.0f}/night"
            if hotel.nightly_price is not None
            else "price unavailable"
        )
        print(
            f"{hotel.name} | rating {hotel.rating or '-'} | "
            f"{price} | {hotel.source_url or ''}"
        )
    if not hotels.hotels:
        for warning in hotels.warnings:
            print(warning)

    food = FoodAgent().run({
        "query": "restaurants",
        "location": args.destination,
    })
    print("\n=== FOOD / RESTAURANTS ===")
    for place in food.restaurants:
        print(
            f"{place.name} | rating {place.rating or '-'} | "
            f"{place.address or ''}\n  {place.maps_url or ''}"
        )
    if not food.restaurants:
        for warning in food.warnings:
            print(warning)


if __name__ == "__main__":
    main()
