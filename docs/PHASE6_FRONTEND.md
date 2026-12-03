# Phase 6: frontend experience and live tracking

Phase 6 improves the existing Flask-rendered frontend without adding a frontend framework or Docker.

## Delivered
- Responsive student, driver, admin, route and tracking views with mobile map sizing.
- Accessible live status messages and non-blocking error notifications.
- Safe rendering of API-provided labels and map popup content.
- Live marker updates without rebuilding every marker on each refresh.
- Route layers are cleared before a new route is drawn.
- Bus search supports both bus number and name; landing-page search opens the selected bus.
- GPS permission, unsupported-browser, insecure-origin and device-error guidance.
- Driver trip controls reflect an already-running trip and prevent duplicate starts.
- CSRF token propagation for JavaScript API writes and hidden tokens on login/registration forms.
- Admin edit dialog pre-fills existing bus values.
- JavaScript syntax validation in CI.

## Local verification (Windows PowerShell)
```powershell
python -m venv venv
venv\Scripts\activate
pip install -r requirements-dev.txt
$env:APP_ENV = "testing"
$env:SECRET_KEY = "local-test-key-not-for-production"
$env:DATABASE_URL = "sqlite:///phase6_test.db"
python -m pytest -q
node --check static/js/app.js
```

## Browser acceptance checklist
1. Sign in as student; search by bus number and bus name, select a bus, and confirm ETA clearly reports when GPS is stale or unavailable.
2. Open Live Tracking; select multiple buses and routes; confirm old route lines disappear and markers move on updates.
3. Sign in as driver over HTTPS or localhost; start a trip, grant location permission, verify coordinate and accuracy updates, then stop the trip.
4. Deny GPS permission and verify the page explains how to recover without losing the dashboard.
5. Sign in as admin; edit a bus and confirm existing values populate the dialog; add/delete a test bus and confirm errors appear in-page.
6. Repeat at desktop, tablet and narrow mobile widths; verify maps, controls and bottom navigation remain usable.

## Important real-world GPS note
A browser cannot provide live GPS while the page is closed or the device has denied location permission. GPS testing must use a real device with location enabled and a secure HTTPS origin (localhost is allowed for local development). Map tiles and Socket.IO require network access. No coordinates are fabricated by this phase.
