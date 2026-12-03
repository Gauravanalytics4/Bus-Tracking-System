import os
import secrets
import logging
import uuid
from datetime import datetime, timedelta
from functools import wraps
from flask import Flask, render_template, request, redirect, url_for, jsonify, flash, Response, g
from werkzeug.exceptions import HTTPException
from flask_wtf.csrf import CSRFProtect
from flask_limiter import Limiter
from flask_limiter.util import get_remote_address
import requests
from flask_sqlalchemy import SQLAlchemy
from flask_login import LoginManager, UserMixin, login_user, logout_user, login_required, current_user
from flask_bcrypt import Bcrypt
from flask_socketio import SocketIO, emit
from dotenv import load_dotenv
from math import isfinite, radians, cos
from sqlalchemy import Index, text
from flask_migrate import Migrate
from sqlalchemy.exc import IntegrityError

# Load local environment variables when a developer has a .env file.
load_dotenv()

app = Flask(__name__)
APP_ENV = os.getenv("APP_ENV", "development").strip().lower()
if APP_ENV not in {"development", "testing", "production"}:
    raise RuntimeError(
        "APP_ENV must be one of: development, testing, production."
    )

secret_key = os.getenv("SECRET_KEY")
if APP_ENV == "production":
    if not secret_key or len(secret_key) < 32:
        raise RuntimeError(
            "A SECRET_KEY of at least 32 characters must be configured in production."
        )
elif not secret_key:
    # A random per-process key keeps local development usable without a
    # committed secret. Sessions will reset when the development server restarts.
    secret_key = secrets.token_urlsafe(48)

app.config["APP_ENV"] = APP_ENV
app.config["DEBUG"] = APP_ENV == "development"
app.config["SECRET_KEY"] = secret_key
app.config["WEB3FORMS_ACCESS_KEY"] = os.getenv("WEB3FORMS_ACCESS_KEY", "").strip()
app.config["SESSION_COOKIE_SECURE"] = APP_ENV == "production"
app.config["SESSION_COOKIE_HTTPONLY"] = True
app.config["SESSION_COOKIE_SAMESITE"] = "Lax"
app.config["REMEMBER_COOKIE_SECURE"] = APP_ENV == "production"
app.config["REMEMBER_COOKIE_HTTPONLY"] = True
app.config["REMEMBER_COOKIE_SAMESITE"] = "Lax"
app.config["SQLALCHEMY_DATABASE_URI"] = os.getenv(
    "DATABASE_URL", "sqlite:///smart_bus.db"
)
app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False
app.config["SQLALCHEMY_ENGINE_OPTIONS"] = {"pool_pre_ping": True, "pool_recycle": 1800}

db = SQLAlchemy(app)
migrate = Migrate(app, db, compare_type=True)
bcrypt = Bcrypt(app)
login_manager = LoginManager(app)
login_manager.login_view = 'login'
socket_origins = [
    origin.strip()
    for origin in os.getenv("SOCKETIO_CORS_ALLOWED_ORIGINS", "").split(",")
    if origin.strip()
]
# None keeps Socket.IO same-origin only; configure exact trusted origins when needed.
socketio = SocketIO(app, cors_allowed_origins=socket_origins or None)
csrf = CSRFProtect(app)
limiter = Limiter(
    get_remote_address,
    app=app,
    default_limits=[],
    storage_uri=os.getenv("RATELIMIT_STORAGE_URI", "memory://"),
    enabled=APP_ENV != "testing",
)
# Request-scoped correlation IDs and safe operational logging.
app.logger.setLevel(logging.INFO if APP_ENV == "production" else logging.DEBUG)

@app.before_request
def assign_request_id():
    g.request_id = str(uuid.uuid4())

@app.after_request
def add_security_and_diagnostic_headers(response):
    response.headers["X-Request-ID"] = getattr(g, "request_id", str(uuid.uuid4()))
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    response.headers.setdefault("Permissions-Policy", "geolocation=(self)")
    if APP_ENV == "production":
        response.headers.setdefault("Strict-Transport-Security", "max-age=31536000; includeSubDomains")
    app.logger.info("request_complete request_id=%s method=%s path=%s status=%s", response.headers["X-Request-ID"], request.method, request.path, response.status_code)
    return response

@app.errorhandler(Exception)
def handle_unexpected_error(error):
    if isinstance(error, HTTPException):
        status, message = error.code or 500, error.description
    else:
        status, message = 500, "An unexpected server error occurred."
        app.logger.exception("request_failed request_id=%s method=%s path=%s", getattr(g, "request_id", "unknown"), request.method, request.path)
    if request.path.startswith("/api/"):
        return jsonify(ok=False, message=message, request_id=getattr(g, "request_id", None)), status
    if isinstance(error, HTTPException):
        return error
    return "An unexpected server error occurred.", 500

@app.get("/health")
def health_check():
    """Lightweight readiness check without exposing database internals."""
    try:
        db.session.execute(text("SELECT 1"))
        return jsonify(status="ok", database="available"), 200
    except Exception:
        db.session.rollback()
        app.logger.exception("health_check_failed request_id=%s", getattr(g, "request_id", "unknown"))
        return jsonify(status="unavailable"), 503

@socketio.on("connect")
def authenticate_socket_connection(auth=None):
    """Only authenticated browser sessions may subscribe to live bus updates."""
    if not current_user.is_authenticated:
        return False

class User(UserMixin, db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(120), nullable=False)
    email = db.Column(db.String(120), unique=True, nullable=False)
    password_hash = db.Column(db.String(128), nullable=False)
    role = db.Column(db.String(20), nullable=False, default='student')
    is_active_account = db.Column(db.Boolean, default=True)

class Student(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    roll_number = db.Column(db.String(50))

class Driver(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    phone = db.Column(db.String(30))
    bus_id = db.Column(db.Integer, db.ForeignKey('bus.id'))

class Bus(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    number = db.Column(db.String(30), unique=True, nullable=False)
    name = db.Column(db.String(120))
    capacity = db.Column(db.Integer, default=40)
    status = db.Column(db.String(20), default='offline')
    route_id = db.Column(db.Integer, db.ForeignKey('route.id'))

class Route(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(120), nullable=False)
    start_point = db.Column(db.String(120), nullable=False)
    destination = db.Column(db.String(120), nullable=False)
    distance_km = db.Column(db.Float, default=0)
    estimated_minutes = db.Column(db.Integer, default=0)

class BusStop(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(120), nullable=False)
    latitude = db.Column(db.Float, nullable=False)
    longitude = db.Column(db.Float, nullable=False)

class RouteStop(db.Model):
    __table_args__ = (db.UniqueConstraint('route_id', 'stop_order', name='uq_route_stop_order'), db.UniqueConstraint('route_id', 'stop_id', name='uq_route_stop_pair'))
    id = db.Column(db.Integer, primary_key=True)
    route_id = db.Column(db.Integer, db.ForeignKey('route.id'), nullable=False)
    stop_id = db.Column(db.Integer, db.ForeignKey('bus_stop.id'), nullable=False)
    stop_order = db.Column(db.Integer, nullable=False)

class GPSLocation(db.Model):
    __table_args__ = (Index('ix_gps_bus_timestamp_id', 'bus_id', 'timestamp', 'id'),)
    id = db.Column(db.Integer, primary_key=True)
    bus_id = db.Column(db.Integer, db.ForeignKey('bus.id'), nullable=False)
    latitude = db.Column(db.Float, nullable=False)
    longitude = db.Column(db.Float, nullable=False)
    accuracy = db.Column(db.Float)
    speed = db.Column(db.Float)
    timestamp = db.Column(db.DateTime, default=datetime.utcnow)

class Trip(db.Model):
    __table_args__ = (Index('ix_trip_bus_status_started', 'bus_id', 'status', 'started_at'),)
    id = db.Column(db.Integer, primary_key=True)
    bus_id = db.Column(db.Integer, db.ForeignKey('bus.id'), nullable=False)
    driver_id = db.Column(db.Integer, db.ForeignKey('driver.id'))
    status = db.Column(db.String(20), default='not_started')
    started_at = db.Column(db.DateTime)
    ended_at = db.Column(db.DateTime)

# A bus can have at most one running trip at a time. SQLite and PostgreSQL
# support partial unique indexes; the application also checks before insert.
Index(
    "uq_trip_one_running_per_bus",
    Trip.bus_id,
    unique=True,
    sqlite_where=text("status = 'running'"),
    postgresql_where=text("status = 'running'"),
)

class Notification(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    title = db.Column(db.String(120), nullable=False)
    message = db.Column(db.String(500), nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

@login_manager.user_loader
def load_user(user_id):
    return db.session.get(User, int(user_id))

def role_required(*roles):
    def decorator(fn):
        @wraps(fn)
        def wrapped(*args, **kwargs):
            if not current_user.is_authenticated or current_user.role not in roles:
                if request.path.startswith("/api/"):
                    return jsonify(ok=False, message="You do not have permission to access this resource."), 403
                flash('You do not have permission to access that page.', 'error')
                return redirect(url_for('login'))
            return fn(*args, **kwargs)
        return wrapped
    return decorator

def haversine_km(lat1, lon1, lat2, lon2):
    from math import radians, sin, cos, sqrt, atan2
    r = 6371
    p1, p2 = radians(lat1), radians(lat2)
    dlat, dlon = radians(lat2-lat1), radians(lon2-lon1)
    a = sin(dlat/2)**2 + cos(p1)*cos(p2)*sin(dlon/2)**2
    return r * 2 * atan2(sqrt(a), sqrt(1-a))


def route_progress_km(latitude, longitude, ordered_stops):
    """Project GPS onto the nearest ordered stop-to-stop route segment."""
    valid = [s for s in ordered_stops if s and s.latitude is not None and s.longitude is not None]
    if len(valid) < 2:
        return None
    best, cumulative = None, 0.0
    for i in range(len(valid) - 1):
        a, b = valid[i], valid[i + 1]
        segment = haversine_km(a.latitude, a.longitude, b.latitude, b.longitude)
        if segment <= 0:
            continue
        mean_lat = radians((a.latitude + b.latitude + latitude) / 3.0)
        sx, sy = 111.320 * cos(mean_lat), 110.574
        ax, ay, bx, by = a.longitude * sx, a.latitude * sy, b.longitude * sx, b.latitude * sy
        px, py = longitude * sx, latitude * sy
        dx, dy = bx - ax, by - ay
        denom = dx * dx + dy * dy
        t = 0.0 if denom == 0 else ((px - ax) * dx + (py - ay) * dy) / denom
        t = max(0.0, min(1.0, t))
        qlat, qlon = a.latitude + t * (b.latitude - a.latitude), a.longitude + t * (b.longitude - a.longitude)
        cross = haversine_km(latitude, longitude, qlat, qlon)
        candidate = {"progress_km": cumulative + t * segment, "cross_track_km": cross, "segment_index": i}
        if best is None or cross < best["cross_track_km"]:
            best = candidate
        cumulative += segment
    return best


def route_stop_distances(ordered_rows):
    """Return route stops with cumulative distance from the first configured stop."""
    result, cumulative, previous = [], 0.0, None
    for route_stop, stop in ordered_rows:
        if previous is not None:
            cumulative += haversine_km(previous.latitude, previous.longitude, stop.latitude, stop.longitude)
        result.append((route_stop, stop, cumulative))
        previous = stop
    return result


def estimate_bus_speed_kmh(location, previous_location, route):
    """Convert browser GPS metres/second and apply ordered speed fallbacks."""
    if location.speed is not None and location.speed > 0:
        return min(90.0, max(5.0, location.speed * 3.6)), "gps"
    if previous_location and location.timestamp and previous_location.timestamp:
        seconds = (location.timestamp - previous_location.timestamp).total_seconds()
        if 5 <= seconds <= 300:
            distance = haversine_km(previous_location.latitude, previous_location.longitude, location.latitude, location.longitude)
            measured = distance / (seconds / 3600.0)
            if 5 <= measured <= 90:
                return measured, "recent_gps"
    if route and route.distance_km and route.estimated_minutes:
        if route.distance_km > 0 and route.estimated_minutes > 0:
            planned = route.distance_km / (route.estimated_minutes / 60.0)
            return min(90.0, max(5.0, planned)), "route_average"
    return 20.0, "fallback"


def request_data():
    """Return a dictionary payload, rejecting malformed/non-object JSON."""
    if request.is_json:
        payload = request.get_json(silent=True)
        return payload if isinstance(payload, dict) else None
    return request.form.to_dict()


def api_error(message, status):
    return jsonify(ok=False, message=message), status


def parse_positive_int(value, field_name):
    if isinstance(value, bool) or value is None or str(value).strip() == "":
        raise ValueError(f"{field_name} must be a positive integer.")
    try:
        numeric = float(value)
    except (TypeError, ValueError, OverflowError):
        raise ValueError(f"{field_name} must be a positive integer.")
    if not isfinite(numeric) or not numeric.is_integer() or numeric <= 0:
        raise ValueError(f"{field_name} must be a positive integer.")
    return int(numeric)


def parse_number(value, field_name, minimum=None, maximum=None, default=None):
    if value is None or (isinstance(value, str) and value.strip() == ""):
        if default is not None:
            return default
        raise ValueError(f"{field_name} is required.")
    if isinstance(value, bool):
        raise ValueError(f"{field_name} must be a valid number.")
    try:
        parsed = float(value)
    except (TypeError, ValueError, OverflowError):
        raise ValueError(f"{field_name} must be a valid number.")
    if not isfinite(parsed):
        raise ValueError(f"{field_name} must be a finite number.")
    if minimum is not None and parsed < minimum:
        raise ValueError(f"{field_name} must be at least {minimum}.")
    if maximum is not None and parsed > maximum:
        raise ValueError(f"{field_name} must be at most {maximum}.")
    return parsed


def parse_optional_number(data, field_name, minimum=None, maximum=None, default=None):
    if field_name not in data or data[field_name] is None or data[field_name] == "":
        return default
    return parse_number(data[field_name], field_name, minimum, maximum)


def is_location_fresh(location, now=None, max_age_seconds=90):
    """A location is fresh only when it is not future-dated and within the TTL."""
    if location is None or location.timestamp is None:
        return False
    age = (now or datetime.utcnow()) - location.timestamp
    return timedelta(0) <= age <= timedelta(seconds=max_age_seconds)


def driver_for_bus(bus_id):
    """Return the current driver's profile only when assigned to this bus."""
    if current_user.role == "admin":
        return None
    driver = Driver.query.filter_by(user_id=current_user.id).first()
    if not driver or driver.bus_id != bus_id:
        return False
    return driver

@app.route('/')
def home():
    return render_template('home.html')

@app.route('/login', methods=['GET', 'POST'])
@limiter.limit("5 per minute", methods=["POST"])
def login():
    if request.method == 'POST':
        data = request.get_json(silent=True) or request.form
        user = User.query.filter_by(email=data.get('email','').strip().lower()).first()
        if user and user.is_active_account and bcrypt.check_password_hash(user.password_hash, data.get('password','')):
            login_user(user)
            next_page = {'admin':'admin_dashboard','driver':'driver_dashboard','student':'student_dashboard'}[user.role]
            if request.is_json:
                return jsonify(ok=True, redirect=url_for(next_page))
            return redirect(url_for(next_page))
        msg = 'Invalid email or password.'
        if request.is_json:
            return jsonify(ok=False, message=msg), 401
        flash(msg, 'error')
    return render_template('login.html')

@app.route('/register', methods=['GET', 'POST'])
@limiter.limit("3 per hour", methods=["POST"])
def register():
    if request.method == 'POST':
        data = request.get_json(silent=True) or request.form
        name = data.get('name','').strip()
        email = data.get('email','').strip().lower()
        password = data.get('password','')
        if not name or not email or len(password) < 6:
            return (jsonify(ok=False, message='Please provide all fields; password must be at least 6 characters.'), 400) if request.is_json else (render_template('register.html', error='Invalid registration details.'))
        if User.query.filter_by(email=email).first():
            return (jsonify(ok=False, message='An account with this email already exists.'), 409) if request.is_json else (render_template('register.html', error='Email already registered.'))
        user = User(name=name, email=email, password_hash=bcrypt.generate_password_hash(password).decode('utf-8'), role='student')
        db.session.add(user); db.session.flush()
        db.session.add(Student(user_id=user.id, roll_number=data.get('roll_number','').strip()))
        db.session.commit(); login_user(user)
        if request.is_json:
            return jsonify(ok=True, redirect=url_for('student_dashboard'))
        return redirect(url_for('student_dashboard'))
    return render_template('register.html')

@app.route('/logout')
@login_required
def logout():
    logout_user()
    return redirect(url_for('home'))

@app.route('/student')
@login_required
@role_required('student','admin')
def student_dashboard():
    buses = Bus.query.all()
    return render_template('student.html', buses=buses)

@app.route('/tracking')
@login_required
def tracking():
    return render_template('tracking.html', buses=Bus.query.all())

@app.route('/routes')
def routes_page():
    routes = Route.query.all()
    return render_template('routes.html', routes=routes)

@app.route('/driver')
@login_required
@role_required('driver','admin')
def driver_dashboard():
    driver = Driver.query.filter_by(user_id=current_user.id).first()
    bus = db.session.get(Bus, driver.bus_id) if driver and driver.bus_id else None
    trip = Trip.query.filter_by(bus_id=bus.id).order_by(Trip.id.desc()).first() if bus else None
    return render_template('driver.html', bus=bus, trip=trip)

@app.route('/admin')
@login_required
@role_required('admin')
def admin_dashboard():
    stats = {
        'buses': Bus.query.count(), 'drivers': Driver.query.count(),
        'routes': Route.query.count(), 'students': Student.query.count(),
        'active': Bus.query.filter_by(status='running').count()
    }
    return render_template('admin.html', stats=stats, buses=Bus.query.all(), drivers=Driver.query.all(), routes=Route.query.all())

@app.route('/api/buses')
def api_buses():
    output = []
    for bus in Bus.query.all():
        loc = (
            GPSLocation.query.filter_by(bus_id=bus.id)
            .order_by(GPSLocation.timestamp.desc(), GPSLocation.id.desc())
            .first()
        )
        route = db.session.get(Route, bus.route_id) if bus.route_id else None
        fresh = is_location_fresh(loc)
        output.append({
            'id': bus.id,
            'number': bus.number,
            'name': bus.name,
            'capacity': bus.capacity,
            'status': 'running' if fresh and bus.status == 'running' else 'offline',
            'route_id': bus.route_id,
            'route_name': route.name if route else 'Not assigned',
            # Keep last-known coordinates visible, but always expose freshness via status/last_seen.
            'latitude': loc.latitude if loc else None,
            'longitude': loc.longitude if loc else None,
            'accuracy': loc.accuracy if loc else None,
            'speed': loc.speed if loc else None,
            'last_seen': loc.timestamp.isoformat() + 'Z' if loc else None,
            'location_fresh': bool(fresh),
        })
    return jsonify(output)

@app.route('/api/routes')
def api_routes():
    output=[]
    for route in Route.query.all():
        r_stops = RouteStop.query.filter_by(route_id=route.id).order_by(RouteStop.stop_order).all()
        stops=[]
        for rs in r_stops:
            stop=db.session.get(BusStop,rs.stop_id)
            if stop: stops.append({'id':stop.id,'name':stop.name,'latitude':stop.latitude,'longitude':stop.longitude,'order':rs.stop_order})
        output.append({'id':route.id,'name':route.name,'start':route.start_point,'destination':route.destination,'distance_km':route.distance_km,'estimated_minutes':route.estimated_minutes,'stops':stops})
    return jsonify(output)

@app.route('/api/buses/<int:bus_id>/eta')
def api_eta(bus_id):
    bus = db.session.get(Bus, bus_id)
    if not bus:
        return api_error('Bus not found', 404)

    locations = (
        GPSLocation.query.filter_by(bus_id=bus_id)
        .order_by(GPSLocation.timestamp.desc(), GPSLocation.id.desc())
        .limit(2).all()
    )
    if not locations:
        return jsonify(ok=True, unavailable=True, message='Location unavailable')
    location = locations[0]
    if not is_location_fresh(location):
        return jsonify(ok=True, unavailable=True, message='Location data is stale',
                       last_seen=location.timestamp.isoformat() + 'Z')

    route = db.session.get(Route, bus.route_id) if bus.route_id else None
    if not route:
        return jsonify(ok=True, unavailable=True, message='No route is assigned to this bus')

    route_rows = (
        db.session.query(RouteStop, BusStop)
        .join(BusStop, RouteStop.stop_id == BusStop.id)
        .filter(RouteStop.route_id == route.id)
        .order_by(RouteStop.stop_order.asc(), RouteStop.id.asc()).all()
    )
    if len(route_rows) < 2:
        return jsonify(ok=True, unavailable=True,
                       message='At least two mapped stops are required to calculate route progress')

    ordered_stops = [stop for _, stop in route_rows]
    progress = route_progress_km(location.latitude, location.longitude, ordered_stops)
    if progress is None:
        return jsonify(ok=True, unavailable=True, message='Route geometry unavailable')
    if progress['cross_track_km'] > 2.0:
        return jsonify(ok=True, unavailable=True,
                       message='Bus is too far from the configured route',
                       cross_track_km=round(progress['cross_track_km'], 2))

    stop_progress = route_stop_distances(route_rows)
    upcoming = [row for row in stop_progress if row[2] > progress['progress_km'] + 0.05]
    if not upcoming:
        return jsonify(ok=True, unavailable=False, completed=True, next_stop=None,
                       distance_to_next_stop_km=0, eta_minutes=0,
                       message='Bus has reached the final route stop')

    route_stop, stop, stop_km = upcoming[0]
    remaining_km = max(0.0, stop_km - progress['progress_km'])
    previous = locations[1] if len(locations) > 1 else None
    speed_kmh, speed_source = estimate_bus_speed_kmh(location, previous, route)
    eta_minutes = max(0, round((remaining_km / speed_kmh) * 60))
    return jsonify(
        ok=True, unavailable=False, completed=False,
        next_stop={'id': stop.id, 'name': stop.name, 'order': route_stop.stop_order, 'distance_km': round(remaining_km, 2)},
        distance_to_next_stop_km=round(remaining_km, 2),
        route_progress_km=round(progress['progress_km'], 2),
        cross_track_km=round(progress['cross_track_km'], 2),
        speed_kmh=round(speed_kmh, 1), speed_source=speed_source,
        eta_minutes=eta_minutes, estimate=True,
        routing='ordered_stop_polyline',
    )


@app.route('/api/trips/start', methods=['POST'])
@login_required
@role_required('driver','admin')
def start_trip():
    data = request_data()
    if data is None:
        return api_error('Request body must be a valid JSON object or form data', 400)
    try:
        bus_id = parse_positive_int(data.get('bus_id'), 'bus_id')
    except ValueError as exc:
        return api_error(str(exc), 400)

    bus = db.session.get(Bus, bus_id)
    if not bus:
        return api_error('Bus not found', 404)

    driver = driver_for_bus(bus_id)
    if driver is False:
        return api_error('This bus is not assigned to you', 403)

    active_trip = Trip.query.filter_by(bus_id=bus_id, status='running').first()
    if active_trip:
        return api_error('This bus already has an active trip', 409)

    trip = Trip(
        bus_id=bus_id,
        driver_id=driver.id if driver else None,
        status='running',
        started_at=datetime.utcnow(),
    )
    db.session.add(trip)
    bus.status = 'running'
    try:
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        return api_error('This bus already has an active trip', 409)
    return jsonify(ok=True, trip_id=trip.id), 201


@app.route('/api/trips/stop', methods=['POST'])
@login_required
@role_required('driver','admin')
def stop_trip():
    data = request_data()
    if data is None:
        return api_error('Request body must be a valid JSON object or form data', 400)
    try:
        bus_id = parse_positive_int(data.get('bus_id'), 'bus_id')
    except ValueError as exc:
        return api_error(str(exc), 400)

    bus = db.session.get(Bus, bus_id)
    if not bus:
        return api_error('Bus not found', 404)

    driver = driver_for_bus(bus_id)
    if driver is False:
        return api_error('This bus is not assigned to you', 403)

    trip = (
        Trip.query.filter_by(bus_id=bus_id, status='running')
        .order_by(Trip.started_at.desc(), Trip.id.desc())
        .first()
    )
    if not trip:
        return api_error('No active trip exists for this bus', 409)

    trip.status = 'completed'
    trip.ended_at = datetime.utcnow()
    bus.status = 'offline'
    db.session.commit()
    return jsonify(ok=True, trip_id=trip.id, status=trip.status)


@app.route('/api/location', methods=['POST'])
@login_required
@role_required('driver','admin')
def update_location():
    data = request_data()
    if data is None:
        return api_error('Request body must be a valid JSON object or form data', 400)

    try:
        bus_id = parse_positive_int(data.get('bus_id'), 'bus_id')
        latitude = parse_number(data.get('latitude'), 'latitude', -90, 90)
        longitude = parse_number(data.get('longitude'), 'longitude', -180, 180)
        accuracy = parse_number(data.get('accuracy'), 'accuracy', 0, 100)
        speed = parse_optional_number(data, 'speed', minimum=0)
    except ValueError as exc:
        return api_error(str(exc), 400)

    bus = db.session.get(Bus, bus_id)
    if not bus:
        return api_error('Bus not found', 404)

    driver = driver_for_bus(bus_id)
    if driver is False:
        return api_error('This bus is not assigned to you', 403)

    active_trip = Trip.query.filter_by(bus_id=bus_id, status='running').first()
    if not active_trip:
        return api_error('Start a trip before submitting GPS updates', 409)

    location = GPSLocation(
        bus_id=bus_id,
        latitude=latitude,
        longitude=longitude,
        accuracy=accuracy,
        speed=speed,
        timestamp=datetime.utcnow(),
    )
    db.session.add(location)
    bus.status = 'running'
    db.session.commit()

    payload = {
        'bus_id': bus_id,
        'number': bus.number,
        'latitude': latitude,
        'longitude': longitude,
        'accuracy': accuracy,
        'speed': speed,
        'timestamp': location.timestamp.isoformat() + 'Z',
    }
    socketio.emit('bus_location', payload)
    return jsonify(ok=True, location_id=location.id), 201


@app.route('/api/admin/buses', methods=['POST','PUT','DELETE'])
@login_required
@role_required('admin')
def manage_bus():
    data = request_data()
    if data is None:
        return api_error('Request body must be a valid JSON object or form data', 400)

    if request.method in {'PUT', 'DELETE'}:
        try:
            bus_id = parse_positive_int(data.get('id'), 'id')
        except ValueError as exc:
            return api_error(str(exc), 400)
        bus = db.session.get(Bus, bus_id)
        if not bus:
            return api_error('Bus not found', 404)
    else:
        bus = Bus()

    if request.method == 'DELETE':
        try:
            db.session.delete(bus)
            db.session.commit()
        except IntegrityError:
            db.session.rollback()
            return api_error('Bus cannot be deleted while related records exist', 409)
        return jsonify(ok=True)

    if request.method == 'POST' or 'number' in data:
        number = str(data.get('number', '')).strip()
        if not number or len(number) > 30:
            return api_error('number is required and must be at most 30 characters', 400)
        bus.number = number
    if 'name' in data:
        name = str(data.get('name') or '').strip()
        if len(name) > 120:
            return api_error('name must be at most 120 characters', 400)
        bus.name = name or None
    if request.method == 'POST' or 'capacity' in data:
        try:
            capacity = parse_number(data.get('capacity'), 'capacity', 1, 200)
            if not capacity.is_integer():
                raise ValueError('capacity must be a whole number between 1 and 200.')
            bus.capacity = int(capacity)
        except ValueError as exc:
            return api_error(str(exc), 400)
    if 'route_id' in data:
        if data['route_id'] in (None, ''):
            bus.route_id = None
        else:
            try:
                route_id = parse_positive_int(data['route_id'], 'route_id')
            except ValueError as exc:
                return api_error(str(exc), 400)
            if not db.session.get(Route, route_id):
                return api_error('Route not found', 404)
            bus.route_id = route_id

    if request.method == 'POST':
        db.session.add(bus)
    try:
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        return api_error('A bus with this number already exists or the data conflicts with related records', 409)
    return jsonify(ok=True, bus_id=bus.id), (201 if request.method == 'POST' else 200)


@app.route('/api/admin/routes', methods=['POST','PUT','DELETE'])
@login_required
@role_required('admin')
def manage_route():
    data = request_data()
    if data is None:
        return api_error('Request body must be a valid JSON object or form data', 400)

    if request.method in {'PUT', 'DELETE'}:
        try:
            route_id = parse_positive_int(data.get('id'), 'id')
        except ValueError as exc:
            return api_error(str(exc), 400)
        route = db.session.get(Route, route_id)
        if not route:
            return api_error('Route not found', 404)
    else:
        route = Route()

    if request.method == 'DELETE':
        try:
            db.session.delete(route)
            db.session.commit()
        except IntegrityError:
            db.session.rollback()
            return api_error('Route cannot be deleted while buses or route stops reference it', 409)
        return jsonify(ok=True)

    fields = (
        ('name', 120),
        ('start_point', 120),
        ('destination', 120),
    )
    for field, max_length in fields:
        if request.method == 'POST' or field in data:
            value = str(data.get(field, '')).strip()
            if not value or len(value) > max_length:
                return api_error(f'{field} is required and must be at most {max_length} characters', 400)
            setattr(route, field, value)

    if request.method == 'POST' or 'distance_km' in data:
        try:
            route.distance_km = parse_number(
                data.get('distance_km', 0), 'distance_km', minimum=0
            )
        except ValueError as exc:
            return api_error(str(exc), 400)
    if request.method == 'POST' or 'estimated_minutes' in data:
        try:
            minutes = parse_number(
                data.get('estimated_minutes', 0), 'estimated_minutes', minimum=0
            )
            if not minutes.is_integer():
                raise ValueError('estimated_minutes must be a whole number.')
            route.estimated_minutes = int(minutes)
        except ValueError as exc:
            return api_error(str(exc), 400)

    if request.method == 'POST':
        db.session.add(route)
    try:
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        return api_error('Route data conflicts with existing records', 409)
    return jsonify(ok=True, route_id=route.id), (201 if request.method == 'POST' else 200)


# Use Flask-Migrate for schema changes: flask --app app db upgrade.

if __name__=='__main__':
    socketio.run(
        app,
        host="0.0.0.0",
        port=int(os.getenv("PORT", "5000")),
        debug=app.config["DEBUG"],
        # Werkzeug's development server is intentionally not permitted in production.
        allow_unsafe_werkzeug=APP_ENV != "production",
    )
