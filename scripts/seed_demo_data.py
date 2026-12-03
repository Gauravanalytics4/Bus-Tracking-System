"""Load fictional CSV-free demo fixtures from data/demo/demo_dataset.json."""
import argparse, json
from datetime import datetime, timedelta
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app import app, db, Route, BusStop, RouteStop, Bus, GPSLocation

DATA = Path(__file__).resolve().parents[1] / "data" / "demo" / "demo_dataset.json"

def seed(replace_gps=False):
    if app.config.get("APP_ENV") == "production":
        raise RuntimeError("Demo data seeding is disabled in production.")
    payload = json.loads(DATA.read_text(encoding="utf-8"))
    routes, stops, buses = {}, {}, {}
    for row in payload["routes"]:
        obj = Route.query.filter_by(name=row["name"]).first()
        if obj is None:
            obj = Route(name=row["name"], start_point=row["start_point"], destination=row["destination"])
            db.session.add(obj)
        obj.start_point, obj.destination = row["start_point"], row["destination"]
        obj.distance_km, obj.estimated_minutes = row["distance_km"], row["estimated_minutes"]
        routes[row["code"]] = obj
    for row in payload["stops"]:
        obj = BusStop.query.filter_by(name=row["name"]).first()
        if obj is None:
            obj = BusStop(name=row["name"], latitude=row["latitude"], longitude=row["longitude"])
            db.session.add(obj)
        obj.latitude, obj.longitude = row["latitude"], row["longitude"]
        stops[row["code"]] = obj
    db.session.flush()
    for row in payload["route_stops"]:
        route, stop = routes[row["route_code"]], stops[row["stop_code"]]
        link = RouteStop.query.filter_by(route_id=route.id, stop_id=stop.id).first()
        if link is None:
            db.session.add(RouteStop(route_id=route.id, stop_id=stop.id, stop_order=row["stop_order"]))
        else:
            link.stop_order = row["stop_order"]
    for row in payload["buses"]:
        obj = Bus.query.filter_by(number=row["number"]).first()
        if obj is None:
            obj = Bus(number=row["number"])
            db.session.add(obj)
        obj.name, obj.capacity = row["name"], row["capacity"]
        obj.route_id, obj.status = routes[row["route_code"]].id, "offline"
        buses[row["number"]] = obj
    db.session.flush()
    if replace_gps:
        for obj in buses.values():
            GPSLocation.query.filter_by(bus_id=obj.id).delete(synchronize_session=False)
    now = datetime.utcnow()
    for row in payload["gps_locations"]:
        obj = buses[row["bus_number"]]
        timestamp = now - timedelta(seconds=row["age_seconds"])
        if GPSLocation.query.filter_by(bus_id=obj.id, timestamp=timestamp).first() is None:
            db.session.add(GPSLocation(bus_id=obj.id, latitude=row["latitude"], longitude=row["longitude"], accuracy=row["accuracy_m"], speed=row["speed_mps"], timestamp=timestamp))
    db.session.commit()
    print("Demo fixtures loaded: 2 routes, 6 stops, 3 buses and 4 GPS observations.")

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--replace-gps", action="store_true")
    args = parser.parse_args()
    with app.app_context():
        seed(args.replace_gps)
