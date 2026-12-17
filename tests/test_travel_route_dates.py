"""Regression tests for deterministic travel route and date parsing."""
import unittest

from tools.flight_tool import parse_route
from travel_planner.date_parser import (
    derive_checkout_date,
    extract_trip_dates,
    extract_trip_duration_days,
)


class TravelRouteDateRegressionTests(unittest.TestCase):
    def test_full_travel_prompt_resolves_mumbai_to_delhi(self):
        query = (
            "Plan a 7-day trip from Mumbai to Delhi for 2 people, "
            "starting 10 January 2027."
        )
        self.assertEqual(parse_route(query), ("BOM", "DEL"))

    def test_short_route_resolves_mumbai_to_delhi(self):
        self.assertEqual(parse_route("Mumbai to Delhi, 7 days"), ("BOM", "DEL"))

    def test_hyphenated_duration_is_parsed(self):
        self.assertEqual(
            extract_trip_duration_days("Plan a 7-day trip from Mumbai to Delhi"),
            7,
        )

    def test_hindi_duration_is_parsed(self):
        self.assertEqual(extract_trip_duration_days("Mumbai to Delhi 7 din"), 7)

    def test_start_date_is_parsed(self):
        self.assertEqual(
            extract_trip_dates("starting 10 January 2027"),
            ["2027-01-10"],
        )

    def test_seven_days_means_six_nights(self):
        self.assertEqual(derive_checkout_date("2027-01-10", 7), "2027-01-16")

    def test_invalid_duration_does_not_create_checkout(self):
        self.assertIsNone(derive_checkout_date("2027-01-10", 0))


if __name__ == "__main__":
    unittest.main()
