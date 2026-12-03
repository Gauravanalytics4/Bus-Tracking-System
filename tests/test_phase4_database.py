"""Phase 4 database model/index tests."""
import unittest
from sqlalchemy import inspect
from app import app, db, Route, RouteStop

class Phase4DatabaseTests(unittest.TestCase):
    def setUp(self):
        app.config["SQLALCHEMY_DATABASE_URI"] = "sqlite://"
        self.ctx = app.app_context()
        self.ctx.push()
        db.create_all()

    def tearDown(self):
        db.session.remove()
        db.drop_all()
        self.ctx.pop()

    def test_route_stop_unique_constraints_exist(self):
        names = {x.get("name") for x in inspect(db.engine).get_unique_constraints("route_stop")}
        self.assertIn("uq_route_stop_order", names)
        self.assertIn("uq_route_stop_pair", names)

    def test_gps_composite_index_exists(self):
        names = {x["name"] for x in db.inspect(db.engine).get_indexes("gps_location")}
        self.assertIn("ix_gps_bus_timestamp_id", names)

    def test_trip_lookup_index_exists(self):
        names = {x["name"] for x in db.inspect(db.engine).get_indexes("trip")}
        self.assertIn("ix_trip_bus_status_started", names)

    def test_duplicate_route_stop_order_is_rejected(self):
        route = Route(name="Demo", start_point="A", destination="B")
        db.session.add(route)
        db.session.flush()
        db.session.add_all([RouteStop(route_id=route.id, stop_id=1, stop_order=1), RouteStop(route_id=route.id, stop_id=2, stop_order=1)])
        with self.assertRaises(Exception):
            db.session.commit()
        db.session.rollback()

if __name__ == "__main__":
    unittest.main()
