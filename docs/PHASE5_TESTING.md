# Phase 5: testing and local reliability

Phase 5 adds automated API tests, application health diagnostics, safer error
responses, request correlation IDs, response security headers and a GitHub
Actions workflow. It intentionally does not add Docker or container tooling.

## Run locally on Windows

Create/activate your virtual environment and install development dependencies:

```powershell
python -m venv venv
venv\Scripts\activate
pip install -r requirements-dev.txt
```

Run the full suite:

```powershell
$env:APP_ENV = "testing"
$env:SECRET_KEY = "local-test-key-not-for-production"
$env:DATABASE_URL = "sqlite:///phase5_test.db"
python -m pytest -q
```

Run with coverage:

```powershell
python -m pytest --cov=app --cov-report=term-missing --cov-report=html
```

Open `htmlcov/index.html` to inspect coverage.

## Health check

Start the app with `python app.py`, then visit
`http://127.0.0.1:5000/health`. A healthy response contains only service and
database availability, not secrets or connection details.

## CI

GitHub Actions runs on Python 3.11 and 3.12 with SQLite. It checks syntax,
applies a fresh database migration, executes tests and uploads a coverage
report. No Docker installation, image build or container service is used.

## Scope and limitations

The current CI checks the Flask API and database behavior. It does not replace
manual browser testing, real GPS-device testing, deployment TLS configuration,
or a load test against production-like infrastructure. Those should be
performed before a public production launch.
