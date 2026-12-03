"""Unit tests for Phase 3 route progress and ETA speed calculations."""
import unittest
from types import SimpleNamespace
from datetime import datetime, timedelta
from app import estimate_bus_speed_kmh, route_progress_km, route_stop_distances

class Phase3RouteProgressTests(unittest.TestCase):
    def setUp(self):
        self.stops = [
            SimpleNamespace(id=1, latitude=0.0, longitude=0.0, name="A"),
            SimpleNamespace(id=2, latitude=0.0, longitude=0.01, name="B"),
            SimpleNamespace(id=3, latitude=0.0, longitude=0.02, name="C"),
        ]

    def test_progress_uses_ordered_route_geometry(self):
        result = route_progress_km(0.0, 0.015, self.stops)
        self.assertAlmostEqual(result["progress_km"], 1.667, delta=0.03)
        self.assertLess(result["cross_track_km"], 0.01)

    def test_off_route_distance_is_reported(self):
        result = route_progress_km(0.02, 0.01, self.stops)
        self.assertGreater(result["cross_track_km"], 2.0)

    def test_route_stop_distances_are_cumulative(self):
        rows = [(SimpleNamespace(stop_order=i + 1), stop) for i, stop in enumerate(self.stops)]
        result = route_stop_distances(rows)
        self.assertEqual([row[0].stop_order for row in result], [1, 2, 3])
        self.assertAlmostEqual(result[2][2], 2.224, delta=0.04)

    def test_one_stop_is_not_enough_to_define_route_geometry(self):
        self.assertIsNone(route_progress_km(0, 0, self.stops[:1]))

    def test_gps_speed_meters_per_second_converts_to_kmh(self):
        loc = SimpleNamespace(speed=10.0, timestamp=datetime.utcnow(), latitude=0.0, longitude=0.0)
        speed, source = estimate_bus_speed_kmh(loc, None, None)
        self.assertAlmostEqual(speed, 36.0)
        self.assertEqual(source, "gps")

    def test_recent_gps_fallback_is_used(self):
        now = datetime.utcnow()
        latest = SimpleNamespace(speed=None, timestamp=now, latitude=0.0, longitude=0.001)
        previous = SimpleNamespace(timestamp=now - timedelta(seconds=30), latitude=0.0, longitude=0.0)
        speed, source = estimate_bus_speed_kmh(latest, previous, None)
        self.assertEqual(source, "recent_gps")
        self.assertGreaterEqual(speed, 5.0)
        self.assertLessEqual(speed, 90.0)

    def test_route_average_speed_is_used_before_default(self):
        loc = SimpleNamespace(speed=None, timestamp=datetime.utcnow(), latitude=0.0, longitude=0.0)
        route = SimpleNamespace(distance_km=12.0, estimated_minutes=30)
        speed, source = estimate_bus_speed_kmh(loc, None, route)
        self.assertEqual(speed, 24.0)
        self.assertEqual(source, "route_average")

    def test_default_speed_is_bounded_fallback(self):
        loc = SimpleNamespace(speed=None, timestamp=datetime.utcnow(), latitude=0.0, longitude=0.0)
        speed, source = estimate_bus_speed_kmh(loc, None, None)
        self.assertEqual(speed, 20.0)
        self.assertEqual(source, "fallback")

if __name__ == "__main__":
    unittest.main()
