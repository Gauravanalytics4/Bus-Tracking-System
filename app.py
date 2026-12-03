import os
import secrets
from datetime import datetime, timedelta
from functools import wraps
from flask import Flask, render_template, request, redirect, url_for, jsonify, flash, Response
from flask_wtf.csrf import CSRFProtect
from flask_limiter import Limiter
from flask_limiter.util import get_remote_address
import requests
from flask_sqlalchemy import SQLAlchemy
from flask_login import LoginManager, UserMixin, login_user, logout_user, login_required, current_user
from flask_bcrypt import Bcrypt
from flask_socketio import SocketIO, emit
from dotenv import load_dotenv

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

db = SQLAlchemy(app)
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
)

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
    id = db.Column(db.Integer, primary_key=True)
    route_id = db.Column(db.Integer, db.ForeignKey('route.id'), nullable=False)
    stop_id = db.Column(db.Integer, db.ForeignKey('bus_stop.id'), nullable=False)
    stop_order = db.Column(db.Integer, nullable=False)

class GPSLocation(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    bus_id = db.Column(db.Integer, db.ForeignKey('bus.id'), nullable=False)
    latitude = db.Column(db.Float, nullable=False)
    longitude = db.Column(db.Float, nullable=False)
    accuracy = db.Column(db.Float)
    speed = db.Column(db.Float)
    timestamp = db.Column(db.DateTime, default=datetime.utcnow)

class Trip(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    bus_id = db.Column(db.Integer, db.ForeignKey('bus.id'), nullable=False)
    driver_id = db.Column(db.Integer, db.ForeignKey('driver.id'))
    status = db.Column(db.String(20), default='not_started')
    started_at = db.Column(db.DateTime)
    ended_at = db.Column(db.DateTime)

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
    output=[]
    for bus in Bus.query.all():
        loc = GPSLocation.query.filter_by(bus_id=bus.id).order_by(GPSLocation.timestamp.desc()).first()
        route = db.session.get(Route, bus.route_id) if bus.route_id else None
        is_recent = loc and (datetime.utcnow()-loc.timestamp).total_seconds() < 90
        output.append({'id':bus.id,'number':bus.number,'name':bus.name,'capacity':bus.capacity,'status':'running' if is_recent and bus.status=='running' else 'offline','route_id':bus.route_id,'route_name':route.name if route else 'Not assigned','latitude':loc.latitude if loc else None,'longitude':loc.longitude if loc else None,'accuracy':loc.accuracy if loc else None,'speed':loc.speed if loc else None,'last_seen':loc.timestamp.isoformat()+'Z' if loc else None})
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
    bus=db.session.get(Bus,bus_id)
    if not bus: return jsonify(ok=False,message='Bus not found'),404
    loc=GPSLocation.query.filter_by(bus_id=bus_id).order_by(GPSLocation.timestamp.desc()).first()
    if not loc: return jsonify(ok=True,unavailable=True,message='Location unavailable')
    route=db.session.get(Route,bus.route_id) if bus.route_id else None
    next_stop=None
    if route:
        r_stops=RouteStop.query.filter_by(route_id=route.id).order_by(RouteStop.stop_order).all()
        for rs in r_stops:
            stop=db.session.get(BusStop,rs.stop_id)
            distance=haversine_km(loc.latitude,loc.longitude,stop.latitude,stop.longitude)
            if not next_stop or distance<next_stop['distance_km']: next_stop={'name':stop.name,'distance_km':round(distance,2)}
    speed=loc.speed or 20
    eta_minutes=round((next_stop['distance_km']/max(speed,5))*60) if next_stop else None
    return jsonify(ok=True,unavailable=False,next_stop=next_stop,eta_minutes=eta_minutes,estimate=True)

@app.route('/api/trips/start', methods=['POST'])
@login_required
@role_required('driver','admin')
def start_trip():
    data=request.get_json(silent=True) or request.form
    bus_id=int(data.get('bus_id',0))
    bus=db.session.get(Bus,bus_id)
    if not bus: return jsonify(ok=False,message='Bus not found'),404
    driver = driver_for_bus(bus_id)
    if driver is False:
        return jsonify(ok=False,message='This bus is not assigned to you'),403
    trip=Trip.query.filter_by(bus_id=bus_id,status='running').first()
    if not trip:
        trip=Trip(bus_id=bus_id,driver_id=driver.id if driver else None,status='running',started_at=datetime.utcnow())
        db.session.add(trip)
    bus.status='running'; db.session.commit()
    return jsonify(ok=True,trip_id=trip.id)

@app.route('/api/trips/stop', methods=['POST'])
@login_required
@role_required('driver','admin')
def stop_trip():
    data=request.get_json(silent=True) or request.form
    bus=db.session.get(Bus,int(data.get('bus_id',0)))
    if not bus: return jsonify(ok=False,message='Bus not found'),404
    driver = driver_for_bus(bus.id)
    if driver is False:
        return jsonify(ok=False,message='This bus is not assigned to you'),403
    trip=Trip.query.filter_by(bus_id=bus.id,status='running').first()
    if trip:
        trip.status='completed'; trip.ended_at=datetime.utcnow()
    bus.status='offline'; db.session.commit()
    return jsonify(ok=True)

@app.route('/api/location', methods=['POST'])
@login_required
@role_required('driver','admin')
def update_location():
    data=request.get_json(silent=True) or {}
    bus_id=int(data.get('bus_id',0)); lat=float(data.get('latitude',0)); lng=float(data.get('longitude',0)); accuracy=float(data.get('accuracy',9999))
    if not (-90 <= lat <= 90 and -180 <= lng <= 180) or lat==0 or lng==0:
        return jsonify(ok=False,message='Invalid GPS coordinates'),400
    if accuracy > 100:
        return jsonify(ok=False,message='GPS accuracy too low'),422
    bus=db.session.get(Bus,bus_id)
    if not bus: return jsonify(ok=False,message='Bus not found'),404
    if current_user.role=='driver':
        driver=Driver.query.filter_by(user_id=current_user.id).first()
        if not driver or driver.bus_id != bus_id: return jsonify(ok=False,message='This bus is not assigned to you'),403
    speed=data.get('speed')
    loc=GPSLocation(bus_id=bus_id,latitude=lat,longitude=lng,accuracy=accuracy,speed=float(speed) if speed is not None and float(speed)>=0 else None,timestamp=datetime.utcnow())
    db.session.add(loc); bus.status='running'; db.session.commit()
    payload={'bus_id':bus_id,'number':bus.number,'latitude':lat,'longitude':lng,'accuracy':accuracy,'speed':speed,'timestamp':loc.timestamp.isoformat()+'Z'}
    socketio.emit('bus_location',payload,broadcast=True)
    return jsonify(ok=True)

@app.route('/api/admin/buses', methods=['POST','PUT','DELETE'])
@login_required
@role_required('admin')
def manage_bus():
    data=request.get_json(silent=True) or request.form
    if request.method=='DELETE':
        bus=db.session.get(Bus,int(data.get('id',0))); 
        if bus: db.session.delete(bus); db.session.commit()
        return jsonify(ok=True)
    if request.method=='PUT':
        bus=db.session.get(Bus,int(data.get('id',0)))
        if not bus: return jsonify(ok=False,message='Bus not found'),404
    else:
        bus=Bus(); db.session.add(bus)
    bus.number=data.get('number',bus.number); bus.name=data.get('name',bus.name); bus.capacity=int(data.get('capacity',bus.capacity or 40)); bus.route_id=int(data.get('route_id')) if data.get('route_id') else bus.route_id
    db.session.commit(); return jsonify(ok=True)

@app.route('/api/admin/routes', methods=['POST','PUT','DELETE'])
@login_required
@role_required('admin')
def manage_route():
    data=request.get_json(silent=True) or request.form
    if request.method=='DELETE':
        route=db.session.get(Route,int(data.get('id',0)))
        if route: db.session.delete(route); db.session.commit()
        return jsonify(ok=True)
    if request.method=='PUT': route=db.session.get(Route,int(data.get('id',0)))
    else: route=Route(); db.session.add(route)
    if not route: return jsonify(ok=False,message='Route not found'),404
    route.name=data.get('name',route.name); route.start_point=data.get('start_point',route.start_point); route.destination=data.get('destination',route.destination)
    route.distance_km=float(data.get('distance_km',route.distance_km or 0)); route.estimated_minutes=int(data.get('estimated_minutes',route.estimated_minutes or 0))
    db.session.commit(); return jsonify(ok=True)

def seed_data():
    if User.query.count(): return
    admin=User(name='Administrator',email='admin@kit.edu',password_hash=bcrypt.generate_password_hash('admin123').decode(),role='admin')
    student=User(name='Demo Student',email='student@kit.edu',password_hash=bcrypt.generate_password_hash('student123').decode(),role='student')
    driver=User(name='Rajesh Kumar',email='driver@kit.edu',password_hash=bcrypt.generate_password_hash('driver123').decode(),role='driver')
    db.session.add_all([admin,student,driver]); db.session.flush()
    db.session.add(Student(user_id=student.id,roll_number='KIT2026-101'))
    route=Route(name='Campus Main Route',start_point='Kashi Institute of Technology',destination='Varanasi Cantt',distance_km=18.6,estimated_minutes=55)
    db.session.add(route); db.session.flush()
    stop_names=['Kashi Institute of Technology','Lanka','BHU Gate','Assi','Godowlia','Varanasi Cantt']
    coords=[(25.3356,82.9976),(25.2827,82.9995),(25.2707,82.9917),(25.2878,82.9960),(25.3175,82.9737),(25.3274,82.9614)]
    stops=[]
    for i,(name,(lat,lng)) in enumerate(zip(stop_names,coords),1):
        stop=BusStop(name=name,latitude=lat,longitude=lng); db.session.add(stop); db.session.flush(); stops.append(stop)
        db.session.add(RouteStop(route_id=route.id,stop_id=stop.id,stop_order=i))
    buses=[Bus(number='BUS-101',name='Campus Express',capacity=45,status='offline',route_id=route.id),Bus(number='BUS-102',name='City Connector',capacity=40,status='offline',route_id=route.id),Bus(number='BUS-103',name='Evening Shuttle',capacity=38,status='offline',route_id=route.id)]
    db.session.add_all(buses); db.session.flush()
    db.session.add(Driver(user_id=driver.id,phone='+91 98765 43210',bus_id=buses[0].id))
    db.session.commit()

if __name__=='__main__':
    with app.app_context():
        db.create_all(); seed_data()
    socketio.run(
        app,
        host="0.0.0.0",
        port=int(os.getenv("PORT", "5000")),
        debug=app.config["DEBUG"],
        # Werkzeug's development server is intentionally not permitted in production.
        allow_unsafe_werkzeug=APP_ENV != "production",
    )
