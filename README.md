# Smart Bus Tracker

Smart Bus Tracker is a Flask web application for campus transportation. It lets students view buses, routes and approximate arrival times; drivers can start trips and share GPS locations from a browser; administrators can manage buses. The application stores its data with SQLAlchemy and can broadcast live location updates over Socket.IO.

> **Scope:** This repository contains a working campus-tracking application and fictional demo fixtures. It does not include a production deployment configuration, a road-routing service, or real bus/device integrations.

## Contents

- [Features](#features)
- [Technology](#technology)
- [Architecture](#architecture)
- [Data model](#data-model)
- [How tracking and ETA work](#how-tracking-and-eta-work)
- [Requirements](#requirements)
- [Install and run locally](#install-and-run-locally)
- [Configure accounts and roles](#configure-accounts-and-roles)
- [Use the application](#use-the-application)
- [API overview](#api-overview)
- [Database operations](#database-operations)
- [Testing and checks](#testing-and-checks)
- [Configuration reference](#configuration-reference)
- [Security and deployment notes](#security-and-deployment-notes)
- [Project layout](#project-layout)

## Features

- Student registration and role-based student, driver and administrator views.
- Public route information and bus status/last-known coordinates.
- Leaflet maps for fleet tracking, route stops and bus locations.
- Browser GPS capture for drivers during an active trip.
- Approximate next-stop distance and ETA based on ordered route stops.
- Socket.IO location broadcasts for authenticated browser sessions, with periodic browser polling as a refresh mechanism.
- Administrator bus create, edit and delete controls.
- Flask-Migrate/Alembic database migrations and SQLite backup support.
- Fictional demo routes, stops, buses and GPS observations.
- CSRF protection, login/registration rate limits, secure cookie options, request IDs and basic security headers.

## Technology

| Area | Components |
| --- | --- |
| Server | Python, Flask, Flask-SQLAlchemy, Flask-Login |
| Database | SQLite by default; other SQLAlchemy database URLs require the matching database driver |
| Schema changes | Flask-Migrate and Alembic |
| Real-time updates | Flask-SocketIO and `simple-websocket` |
| Browser | Jinja templates, plain JavaScript, Leaflet maps and Socket.IO client |
| Map tiles and UI assets | External OpenStreetMap/Esri tile services and CDN-hosted libraries/fonts |

There is no frontend build step or JavaScript framework. `package.json` is not used to build or run the application; install the Python requirements instead.

## Architecture

### Working architecture

```mermaid
flowchart LR
    subgraph Clients["Browser clients"]
        Student["Student / visitor UI"]
        Driver["Driver UI<br/>browser geolocation"]
        Admin["Administrator UI"]
        Maps["Leaflet maps"]
    end

    subgraph App["Flask application"]
        Pages["Jinja page routes"]
        Auth["Flask-Login<br/>roles + CSRF"]
        API["JSON API<br/>buses, routes, ETA,<br/>trip and admin actions"]
        GPS["GPS validation<br/>and trip-state checks"]
        ETA["Route projection<br/>and ETA calculation"]
        Socket["Flask-SocketIO<br/>authenticated connect"]
    end

    DB[("SQLAlchemy database<br/>SQLite by default")]
    Tiles["External map tiles<br/>OpenStreetMap / Esri"]

    Student --> Pages
    Driver --> Pages
    Admin --> Pages
    Pages --> Auth
    Student --> API
    Admin --> API
    Driver --> API
    API --> Auth
    API --> GPS
    API --> ETA
    GPS --> DB
    ETA --> DB
    API --> DB
    GPS --> Socket
    Socket --> Student
    Socket --> Admin
    Socket --> Driver
    Maps --> Tiles
    Student --> Maps
    Driver --> Maps
    Admin --> Maps
```

### GPS location data flow

```mermaid
sequenceDiagram
    actor Driver
    participant Browser
    participant Flask as Flask API
    participant DB as SQL database
    participant Realtime as Socket.IO
    actor Viewer as Student / admin browser

    Driver->>Browser: Start trip
    Browser->>Flask: POST /api/trips/start (bus_id)
    Flask->>DB: Verify assignment and create running trip
    DB-->>Flask: Commit
    Flask-->>Browser: Trip started
    Browser->>Browser: Request GPS permission and start watchPosition()
    loop While trip is active and GPS reports a position
        Browser->>Flask: POST /api/location (coordinates, accuracy, speed)
        Flask->>DB: Validate and store GPS observation
        DB-->>Flask: Commit
        Flask->>Realtime: Emit bus_location event
        Realtime-->>Viewer: Broadcast location update to authenticated clients
        Viewer->>Flask: Refresh bus/route/ETA data
        Flask->>DB: Read buses, latest locations and ordered route stops
        DB-->>Flask: Current tracking data
        Flask-->>Viewer: JSON response
    end
    Driver->>Browser: Stop trip
    Browser->>Flask: POST /api/trips/stop (bus_id)
    Flask->>DB: Complete trip and set bus offline
    DB-->>Flask: Commit
```

The browser also polls bus data every 15 seconds, so the UI can refresh even when a Socket.IO event is missed. The server requires an authenticated session for a Socket.IO connection. Location events are broadcast to connected authenticated clients; the current code does not partition them into per-bus rooms.

## Data model

```mermaid
erDiagram
    USER {
        int id PK
        string name
        string email UK
        string password_hash
        string role
        boolean is_active_account
    }
    STUDENT {
        int id PK
        int user_id FK
        string roll_number
    }
    DRIVER {
        int id PK
        int user_id FK
        string phone
        int bus_id FK
    }
    BUS {
        int id PK
        string number UK
        string name
        int capacity
        string status
        int route_id FK
    }
    ROUTE {
        int id PK
        string name
        string start_point
        string destination
        float distance_km
        int estimated_minutes
    }
    BUS_STOP {
        int id PK
        string name
        float latitude
        float longitude
    }
    ROUTE_STOP {
        int id PK
        int route_id FK
        int stop_id FK
        int stop_order
    }
    GPS_LOCATION {
        int id PK
        int bus_id FK
        float latitude
        float longitude
        float accuracy
        float speed
        datetime timestamp
    }
    TRIP {
        int id PK
        int bus_id FK
        int driver_id FK
        string status
        datetime started_at
        datetime ended_at
    }
    NOTIFICATION {
        int id PK
        string title
        string message
        datetime created_at
    }

    USER ||--o{ STUDENT : "has profile"
    USER ||--o{ DRIVER : "has profile"
    BUS o|--o{ DRIVER : "assigned to"
    ROUTE o|--o{ BUS : "serves"
    ROUTE ||--o{ ROUTE_STOP : "orders"
    BUS_STOP ||--o{ ROUTE_STOP : "included in"
    BUS ||--o{ GPS_LOCATION : "records"
    BUS ||--o{ TRIP : "runs"
    DRIVER o|--o{ TRIP : "operates"
```

`RouteStop` connects routes to stops and stores their sequence. The database enforces unique stop order and unique stop membership within a route. A partial unique index prevents more than one `running` trip for a bus on SQLite and PostgreSQL. `Notification` is currently only a database model; there is no notification workflow or notification API in this application.

## How tracking and ETA work

1. A driver signs in, starts a trip and grants location permission to the browser. Browser geolocation requires HTTPS, except on `localhost`.
2. The browser sends GPS coordinates, reported accuracy and speed to `POST /api/location`. The server accepts updates only for a bus with an active trip, and drivers can update only their assigned bus. Administrators can manage any bus.
3. Each accepted position is saved as a `GPSLocation` record and emitted as a `bus_location` Socket.IO event. The public bus endpoint returns the latest coordinates, including last-known coordinates when they are stale, with freshness reflected in status and `location_fresh`.
4. ETA uses the bus's assigned route and ordered route stops. The server projects the GPS point onto the nearest straight segment between consecutive stops, then chooses the next stop by cumulative route progress.
5. ETA is unavailable if the location is missing or older than 90 seconds, the route has fewer than two mapped stops, or the bus is more than 2 km from the configured stop-to-stop line.
6. Speed is estimated from browser GPS speed (metres/second converted to km/h), recent GPS movement, route-average speed or a bounded 20 km/h fallback, in that order. This produces an estimate, not turn-by-turn road routing.

The map uses OpenStreetMap tiles and falls back to Esri tiles after repeated tile errors. Map tiles, fonts and several browser libraries are fetched from external services and therefore require network access.

## Requirements

- Python 3.11 or 3.12 (these are the versions exercised by the included CI workflow).
- `pip`.
- Node.js is optional; it is only needed for the JavaScript syntax check.
- A modern browser. Driver GPS requires a secure context (HTTPS or `localhost`).

## Install and run locally

### Windows PowerShell

From the repository root:

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements-dev.txt
Copy-Item .env.example .env
```

Edit `.env` as needed. For local development, the default SQLite database is `instance/smart_bus.db`. Apply the schema and load the optional fictional data:

```powershell
flask --app app db upgrade
python scripts/seed_demo_data.py
```

Start the Flask-SocketIO development server:

```powershell
python app.py
```

Open [http://127.0.0.1:5000](http://127.0.0.1:5000). Check [http://127.0.0.1:5000/health](http://127.0.0.1:5000/health) for a lightweight service/database readiness response.

### macOS or Linux

```bash
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
pip install -r requirements-dev.txt
cp .env.example .env
flask --app app db upgrade
python scripts/seed_demo_data.py
python app.py
```

The seed command is optional and idempotently adds/updates the fictional demo routes, stops, buses and GPS observations. It creates **no accounts or passwords** and refuses to run when `APP_ENV=production`. Use `python scripts/seed_demo_data.py --replace-gps` to replace GPS history for the demo buses.

## Configure accounts and roles

Public registration creates student accounts only. There is no public admin or driver registration, and the demo-data script does not create login accounts. The login page displays sample credential text, but those credentials are not provisioned by this repository's seed script and should not be assumed to exist in a fresh database.

Create the first administrator from the project environment with the Flask shell:

```powershell
flask --app app shell
```

Then enter:

```python
from getpass import getpass
from app import db, User, bcrypt

email = input("Admin email: ").strip().lower()
name = input("Admin name: ").strip()
password = getpass("Admin password: ")
admin = User(
    name=name,
    email=email,
    password_hash=bcrypt.generate_password_hash(password).decode("utf-8"),
    role="admin",
)
db.session.add(admin)
db.session.commit()
```

Choose a unique email and a strong password. Once signed in, administrators can add buses using the Admin dashboard. To create a driver, create a `User` with `role="driver"` and a matching `Driver` profile assigned to an existing bus; do this through the Flask shell or a trusted administrative process. For example, after loading or adding a bus, create the driver user and assignment in the Flask shell:

```python
from getpass import getpass
from app import db, User, Driver, Bus, bcrypt

driver_user = User(
    name=input("Driver name: ").strip(),
    email=input("Driver email: ").strip().lower(),
    password_hash=bcrypt.generate_password_hash(getpass("Driver password: ")).decode("utf-8"),
    role="driver",
)
db.session.add(driver_user)
db.session.flush()
bus = Bus.query.filter_by(number="DEMO-101").one()
db.session.add(Driver(user_id=driver_user.id, bus_id=bus.id))
db.session.commit()
```

Do not expose an unauthenticated account/role creation interface. Routes can be loaded from the demo fixtures or managed through the administrator-only route API; the current Admin dashboard does not provide route-editing controls.

## Use the application

### Student

1. Register from the landing page or sign in with an existing student account.
2. Open **Dashboard** to search buses by number or name, select a bus, and view its route and ETA.
3. Open **Live Tracking** for fleet locations, or **Routes** to see ordered route stops.
4. A stale or missing GPS signal is shown as unavailable; last-known coordinates are not proof that the bus is currently moving.

### Driver

1. Sign in with an administrator-provisioned driver account assigned to a bus.
2. Open **Trip Control** on a device with location enabled and visit over HTTPS (or localhost during development).
3. Select **Start Tracking**, grant location permission and keep the page open during the trip.
4. Select **Stop Tracking** when the trip ends. Closing the page or denying GPS prevents further browser location updates.

### Administrator

1. Sign in with an administrator-provisioned account.
2. Use the dashboard to review counts and create, edit or delete buses.
3. Bus deletion can be rejected when related trip or GPS records exist. Routes are not editable in the dashboard UI; see the admin API below.

### Contact form

The landing-page contact form submits directly to Web3Forms. Configure `WEB3FORMS_ACCESS_KEY` to enable it. Leaving the key blank displays a configuration message; the key is intended for this browser-side integration and is not a server-side contact proxy.

## API overview

All API paths are served by the Flask app. State-changing browser requests are subject to CSRF protection; the included JavaScript reads the CSRF token from the page and sends it in the `X-CSRFToken` header.

| Method and path | Access | Purpose |
| --- | --- | --- |
| `GET /health` | Public | Service/database readiness |
| `GET /api/buses` | Public | Bus metadata, last-known coordinates and freshness |
| `GET /api/routes` | Public | Routes and their ordered stops with coordinates |
| `GET /api/buses/<bus_id>/eta` | Public | Approximate next stop and ETA, or an unavailable/completed result |
| `POST /api/trips/start` | Driver or admin | Start a bus trip; JSON/form field: `bus_id` |
| `POST /api/trips/stop` | Driver or admin | Complete an active bus trip; field: `bus_id` |
| `POST /api/location` | Driver or admin | Store a GPS update: `bus_id`, `latitude`, `longitude`, `accuracy`, optional `speed` |
| `POST /api/admin/buses` | Admin | Create a bus |
| `PUT /api/admin/buses` | Admin | Update a bus; include `id` and changed fields |
| `DELETE /api/admin/buses` | Admin | Delete a bus; JSON/form field: `id` |
| `POST /api/admin/routes` | Admin | Create a route |
| `PUT /api/admin/routes` | Admin | Update a route; include `id` and changed fields |
| `DELETE /api/admin/routes` | Admin | Delete a route; JSON/form field: `id` |

Admin route fields are `name`, `start_point`, `destination`, `distance_km` and `estimated_minutes`. Route stop ordering is stored separately in `RouteStop`; there is no route-stop CRUD endpoint in this project, so configure stop mappings using the database/demo data workflow. Admin bus fields include `number`, `name`, `capacity` and optional `route_id`.

The public bus, route and ETA responses intentionally expose operational route/map data and bus coordinates. Do not add account or personal data to these responses without revisiting the access policy in [SECURITY.md](SECURITY.md).

## Database operations

### Migrations

For a new database, apply the committed migration:

```powershell
flask --app app db upgrade
```

Schema is not created or seeded automatically when the app starts. Before migrating an existing database from an older project version, take a backup and inspect its schema. The initial migration is a baseline that creates the current schema on an empty database. Only stamp an existing database after verifying it already matches that schema:

```powershell
flask --app app db stamp 20261203_01
```

Do not stamp an unverified database. See [SECURITY.md](SECURITY.md) for additional migration and backup notes.

### SQLite backup

With the configured database file present:

```powershell
python scripts/backup_database.py backups\smart_bus.sqlite
```

For PostgreSQL, use `pg_dump` and test restores; the backup helper is specifically for file-backed SQLite.

## Testing and checks

The repository includes a GitHub Actions workflow targeting Python 3.11 and 3.12. It checks Python and browser JavaScript syntax, applies a fresh migration and invokes pytest with coverage.

Local syntax checks:

```powershell
python -m compileall -q app.py scripts migrations
node --check static/js/app.js
```

The current checkout does not contain a `tests/` directory, although the workflow invokes `pytest` and compiles that path. Consequently, a pytest suite is not currently available from this checkout; add or restore the project tests before treating the CI test step as a passing verification. The browser acceptance checklist in [docs/PHASE6_FRONTEND.md](docs/PHASE6_FRONTEND.md) describes manual UI/GPS checks.

## Configuration reference

Copy `.env.example` to `.env` for local configuration. The app loads it with `python-dotenv`.

| Variable | Default | Description |
| --- | --- | --- |
| `APP_ENV` | `development` | Must be `development`, `testing` or `production`. |
| `SECRET_KEY` | Random per process outside production | Required in production and must be at least 32 characters. Use a unique secret; a generated development key resets sessions when the process restarts. |
| `DATABASE_URL` | `sqlite:///smart_bus.db` | SQLAlchemy database URL. Flask-SQLAlchemy places this relative SQLite database in the Flask instance directory. |
| `WEB3FORMS_ACCESS_KEY` | Empty | Enables the external landing-page contact form. |
| `SOCKETIO_CORS_ALLOWED_ORIGINS` | Empty | Optional comma-separated exact origins trusted for Socket.IO. Blank means same-origin only. |
| `RATELIMIT_STORAGE_URI` | `memory://` | Flask-Limiter storage. Configure shared storage such as Redis when using multiple workers. |
| `PORT` | `5000` | Port used by `python app.py`. |

Login POST requests are limited to 5 per minute and registration POST requests to 3 per hour (rate limiting is disabled in testing).

## Security and deployment notes

- Review [SECURITY.md](SECURITY.md) before exposing the service publicly.
- Use a unique production `SECRET_KEY`, HTTPS, secure cookie settings and trusted Socket.IO origins.
- `python app.py` is a development entry point. Production requires a deployment setup that supports Flask-SocketIO/WebSocket traffic; no production server configuration is included.
- For multiple application workers, configure shared rate-limit storage and a Socket.IO-compatible message queue/deployment strategy. The default limiter store is in-memory.
- Back up and verify existing databases before applying or stamping migrations.
- Demo locations are fictional illustrative points in Kanpur, India, not live vehicle telemetry.
- ETA is based on straight segments between configured stops; no external road-routing provider is configured.

## Project layout

```text
.
├── app.py                         # Flask app, SQLAlchemy models, routes, API and Socket.IO
├── templates/                     # Jinja pages for public, student, driver and admin views
├── static/
│   ├── js/app.js                  # Maps, API calls, driver GPS and browser interactions
│   └── css/                       # Application and contact-form styles
├── migrations/                    # Alembic migration environment and revisions
├── scripts/
│   ├── backup_database.py         # Consistent file-backed SQLite backup
│   └── seed_demo_data.py          # Load fictional route, bus and GPS fixtures
├── data/demo/                     # Fictional dataset and loading notes
├── docs/                          # Testing/operations and frontend acceptance notes
├── requirements.txt               # Runtime Python dependencies
├── requirements-dev.txt           # Runtime dependencies plus pytest tooling
├── .env.example                   # Environment-variable template
└── SECURITY.md                    # Endpoint access and operational security notes
```
