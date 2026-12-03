"""Phase 5 Flask API integration, authorization and operational tests."""
import unittest
from app import app, db, bcrypt, User, Student, Driver, Bus, Trip, GPSLocation

class ApiIntegrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        app.config.update(TESTING=True, WTF_CSRF_ENABLED=False, SQLALCHEMY_DATABASE_URI="sqlite://", RATELIMIT_ENABLED=False)
        with app.app_context():
            db.engine.dispose()

    def setUp(self):
        self.context = app.app_context()
        self.context.push()
        db.session.remove()
        db.drop_all()
        db.create_all()
        self.client = app.test_client()
        self.bus = Bus(number="BUS-101", name="Test Shuttle", capacity=40)
        self.other_bus = Bus(number="BUS-202", name="Other Shuttle", capacity=35)
        db.session.add_all([self.bus, self.other_bus])
        db.session.flush()
        self.driver_user = self.create_user("driver@example.test", "driver")
        self.student_user = self.create_user("student@example.test", "student")
        self.admin_user = self.create_user("admin@example.test", "admin")
        db.session.add(Driver(user_id=self.driver_user.id, bus_id=self.bus.id))
        db.session.add(Student(user_id=self.student_user.id, roll_number="TEST-01"))
        db.session.commit()

    def tearDown(self):
        db.session.remove()
        db.drop_all()
        self.context.pop()

    def create_user(self, email, role):
        user = User(name=role.title(), email=email, password_hash=bcrypt.generate_password_hash("TestPass123!").decode("utf-8"), role=role, is_active_account=True)
        db.session.add(user)
        db.session.flush()
        return user

    def login(self, email):
        response = self.client.post("/login", json={"email": email, "password": "TestPass123!"})
        self.assertEqual(response.status_code, 200, response.get_data(as_text=True))

    def test_health_endpoint_reports_database_readiness(self):
        response = self.client.get("/health")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json()["status"], "ok")
        self.assertEqual(response.get_json()["database"], "available")

    def test_responses_include_request_and_security_headers(self):
        response = self.client.get("/health")
        self.assertTrue(response.headers.get("X-Request-ID"))
        self.assertEqual(response.headers["X-Content-Type-Options"], "nosniff")
        self.assertEqual(response.headers["X-Frame-Options"], "DENY")
        self.assertEqual(response.headers["Referrer-Policy"], "strict-origin-when-cross-origin")

    def test_public_bus_and_route_endpoints_return_json(self):
        buses, routes = self.client.get("/api/buses"), self.client.get("/api/routes")
        self.assertEqual(buses.status_code, 200)
        self.assertEqual(routes.status_code, 200)
        self.assertEqual(buses.get_json()[0]["number"], "BUS-101")
        self.assertIsInstance(routes.get_json(), list)

    def test_unknown_api_route_returns_json_404(self):
        response = self.client.get("/api/not-a-real-endpoint")
        self.assertEqual(response.status_code, 404)
        self.assertFalse(response.get_json()["ok"])
        self.assertTrue(response.get_json()["request_id"])

    def test_driver_can_start_and_stop_assigned_bus_trip(self):
        self.login("driver@example.test")
        started = self.client.post("/api/trips/start", json={"bus_id": self.bus.id})
        self.assertEqual(started.status_code, 201)
        self.assertEqual(Trip.query.filter_by(bus_id=self.bus.id, status="running").count(), 1)
        stopped = self.client.post("/api/trips/stop", json={"bus_id": self.bus.id})
        self.assertEqual(stopped.status_code, 200)
        self.assertEqual(Trip.query.filter_by(bus_id=self.bus.id, status="completed").count(), 1)

    def test_driver_cannot_start_trip_for_unassigned_bus(self):
        self.login("driver@example.test")
        response = self.client.post("/api/trips/start", json={"bus_id": self.other_bus.id})
        self.assertEqual(response.status_code, 403)
        self.assertEqual(Trip.query.count(), 0)

    def test_student_cannot_start_driver_trip(self):
        self.login("student@example.test")
        response = self.client.post("/api/trips/start", json={"bus_id": self.bus.id})
        self.assertEqual(response.status_code, 403)

    def test_duplicate_trip_start_returns_conflict(self):
        self.login("driver@example.test")
        first = self.client.post("/api/trips/start", json={"bus_id": self.bus.id})
        second = self.client.post("/api/trips/start", json={"bus_id": self.bus.id})
        self.assertEqual(first.status_code, 201)
        self.assertEqual(second.status_code, 409)

    def test_gps_update_requires_active_trip(self):
        self.login("driver@example.test")
        response = self.client.post("/api/location", json={"bus_id": self.bus.id, "latitude": 26.45, "longitude": 80.33, "accuracy": 8, "speed": 4})
        self.assertEqual(response.status_code, 409)
        self.assertEqual(GPSLocation.query.count(), 0)

    def test_driver_can_submit_gps_after_starting_trip(self):
        self.login("driver@example.test")
        self.client.post("/api/trips/start", json={"bus_id": self.bus.id})
        response = self.client.post("/api/location", json={"bus_id": self.bus.id, "latitude": 26.45, "longitude": 80.33, "accuracy": 8, "speed": 4})
        self.assertEqual(response.status_code, 201)
        self.assertEqual(GPSLocation.query.filter_by(bus_id=self.bus.id).count(), 1)

    def test_invalid_gps_coordinates_are_rejected(self):
        self.login("driver@example.test")
        self.client.post("/api/trips/start", json={"bus_id": self.bus.id})
        response = self.client.post("/api/location", json={"bus_id": self.bus.id, "latitude": 91, "longitude": 80, "accuracy": 8})
        self.assertEqual(response.status_code, 400)
        self.assertEqual(GPSLocation.query.count(), 0)

    def test_admin_can_create_bus(self):
        self.login("admin@example.test")
        response = self.client.post("/api/admin/buses", json={"number": "BUS-303", "name": "New Shuttle", "capacity": 30})
        self.assertEqual(response.status_code, 201)
        self.assertIsNotNone(Bus.query.filter_by(number="BUS-303").first())

    def test_student_cannot_create_bus(self):
        self.login("student@example.test")
        response = self.client.post("/api/admin/buses", json={"number": "BUS-303", "name": "New Shuttle", "capacity": 30})
        self.assertEqual(response.status_code, 403)
        self.assertIsNone(Bus.query.filter_by(number="BUS-303").first())

    def test_api_trip_endpoint_requires_authentication(self):
        response = self.client.post("/api/trips/start", json={"bus_id": 1})
        self.assertIn(response.status_code, (302, 401))

    def test_public_eta_returns_not_found_for_unknown_bus(self):
        response = self.client.get("/api/buses/99999/eta")
        self.assertEqual(response.status_code, 404)
        self.assertIn("Bus not found", response.get_json()["message"])

if __name__ == "__main__":
    unittest.main()
