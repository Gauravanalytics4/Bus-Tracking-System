# Security access policy

This document records the intended authentication boundary for the current Flask API.

## Public read-only endpoints

The following endpoints intentionally remain public because the landing page and public route information use them:

- `GET /api/buses`: bus identifiers, display names, status, and latest bus coordinates.
- `GET /api/routes`: route and stop names with their map coordinates.
- `GET /api/buses/{bus_id}/eta`: calculated stop and ETA information.

These responses must not include student or driver personal information, account data, credentials, or internal administrative fields. Treat bus coordinates as operational information that is intentionally visible to visitors.

## Authenticated endpoints

- `POST /api/trips/start` and `POST /api/trips/stop`: require login and the driver/admin role. Drivers may control only their assigned bus; administrators may manage any bus.
- `POST /api/location`: requires login and the driver/admin role. Drivers may submit coordinates only for their assigned bus, and GPS updates require an active trip.
- `POST/PUT/DELETE /api/admin/buses` and `POST/PUT/DELETE /api/admin/routes`: require an administrator account.

State-changing browser requests are protected by application-wide CSRF validation. Login and registration POST requests are rate-limited.

## Input and trip-state rules

API identifiers must be positive integers. Numeric coordinates and route metrics must be finite and within their documented ranges. Latitude and longitude may validly be zero. A bus may have only one running trip; starting an already-running bus returns HTTP 409. Stopping a bus without an active trip also returns HTTP 409. Missing or stale GPS data (older than 90 seconds, or future-dated) is not used to produce an ETA.

## Socket.IO

Live location subscriptions are intended only for authenticated sessions. The server should accept same-origin connections by default; additional origins must be explicitly configured for a trusted deployment.

## Review notes

The public read endpoints expose live bus coordinates by design. If the product later requires campus-only visibility, add an authenticated student/visitor policy and update the landing page flow before changing these endpoints. Re-review this policy whenever an endpoint begins returning user-linked data.


## Existing database note

The model declares a partial unique index for one running trip per bus on SQLite and PostgreSQL. Existing databases created before this change may need the index applied through a controlled schema migration; do not delete historical trip rows blindly. Phase 4 will introduce the project's formal migration workflow.


## GPS tracking and ETA behavior

ETA follows configured route-stop order. The current GPS point is projected onto the nearest stop-to-stop polyline segment, and the next stop is selected using cumulative route progress rather than straight-line proximity to every stop. Browser GPS speed (metres/second) is converted to kilometres/hour; if unavailable, recent GPS movement, route-average speed, and a bounded fallback are used in that order. Missing or stale GPS remains unavailable. A position more than 2 km from the configured route is not used for ETA.

This is an approximate stop-to-stop route-shape estimate, not turn-by-turn road routing. The polyline consists of straight segments between configured stop coordinates. An external road-routing provider is not enabled because the repository has no configured routing service or demonstrated API integration.


## Database operations

- Apply schema changes with `flask --app app db upgrade`; the app no longer creates or seeds tables on startup.
- Existing pre-migration databases must be backed up and verified before baselining with `flask --app app db stamp 20261203_01`. Do not stamp an unverified schema.
- New databases use `flask --app app db upgrade`.
- SQLite backups: `python scripts/backup_database.py backups/smart_bus.sqlite`. For PostgreSQL, use `pg_dump` and test restores.
- Synthetic demo seeding is blocked in production and creates no user accounts or passwords.


## Phase 5 operational safeguards

- `GET /health` is a lightweight readiness endpoint. It returns only service/database availability and never exposes connection strings or internal exception details.
- Every response includes an `X-Request-ID` for support correlation. Request logs record method, path, status and request ID, not query strings or request bodies.
- Responses include anti-sniffing, clickjacking, referrer and browser permissions headers. HSTS is enabled only in production, where HTTPS must terminate correctly.
- Unexpected API exceptions return a generic JSON error and request ID; detailed exception information is written to server logs.
- Automated tests use an isolated in-memory SQLite database and disable CSRF only in test configuration. Production CSRF protection remains enabled.
- CI uses GitHub Actions with Python and SQLite. Docker is not required.
