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
- `POST /api/location`: requires login and the driver/admin role. Drivers may submit coordinates only for their assigned bus.
- `POST/PUT/DELETE /api/admin/buses` and `POST/PUT/DELETE /api/admin/routes`: require an administrator account.

State-changing browser requests are protected by application-wide CSRF validation. Login and registration POST requests are rate-limited.

## Socket.IO

Live location subscriptions are intended only for authenticated sessions. The server should accept same-origin connections by default; additional origins must be explicitly configured for a trusted deployment.

## Review notes

The public read endpoints expose live bus coordinates by design. If the product later requires campus-only visibility, add an authenticated student/visitor policy and update the landing page flow before changing these endpoints. Re-review this policy whenever an endpoint begins returning user-linked data.
