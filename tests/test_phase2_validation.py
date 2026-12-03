"""Focused unit tests for Phase 2 input and GPS freshness helpers."""

import unittest
from datetime import datetime, timedelta

from app import GPSLocation, is_location_fresh, parse_number, parse_positive_int


class Phase2ValidationTests(unittest.TestCase):
    def test_positive_integer_accepts_integer_string(self):
        self.assertEqual(parse_positive_int("12", "bus_id"), 12)

    def test_positive_integer_rejects_zero_and_negative(self):
        for value in ("0", "-3"):
            with self.subTest(value=value), self.assertRaises(ValueError):
                parse_positive_int(value, "bus_id")

    def test_positive_integer_rejects_fractional_and_non_finite_values(self):
        for value in (1.5, "2.25", float("inf"), float("nan")):
            with self.subTest(value=value), self.assertRaises(ValueError):
                parse_positive_int(value, "bus_id")

    def test_number_rejects_nan_and_infinity(self):
        for value in ("nan", "inf", "-inf"):
            with self.subTest(value=value), self.assertRaises(ValueError):
                parse_number(value, "latitude", -90, 90)

    def test_number_enforces_coordinate_range(self):
        with self.assertRaises(ValueError):
            parse_number(91, "latitude", -90, 90)
        with self.assertRaises(ValueError):
            parse_number(-181, "longitude", -180, 180)

    def test_zero_coordinates_are_valid_numbers(self):
        self.assertEqual(parse_number(0, "latitude", -90, 90), 0.0)
        self.assertEqual(parse_number(0, "longitude", -180, 180), 0.0)

    def test_location_is_fresh_inside_ninety_second_window(self):
        now = datetime.utcnow()
        location = GPSLocation(timestamp=now - timedelta(seconds=45))
        self.assertTrue(is_location_fresh(location, now=now))

    def test_missing_stale_and_future_locations_are_not_fresh(self):
        now = datetime.utcnow()
        self.assertFalse(is_location_fresh(None, now=now))
        stale = GPSLocation(timestamp=now - timedelta(seconds=91))
        future = GPSLocation(timestamp=now + timedelta(seconds=1))
        self.assertFalse(is_location_fresh(stale, now=now))
        self.assertFalse(is_location_fresh(future, now=now))


if __name__ == "__main__":
    unittest.main()
