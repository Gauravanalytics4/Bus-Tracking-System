"""Create a consistent file-backed SQLite backup."""
import argparse, sqlite3
from pathlib import Path
from sqlalchemy.engine import make_url
from app import app

def backup(destination):
    url = make_url(app.config["SQLALCHEMY_DATABASE_URI"])
    if not url.drivername.startswith("sqlite") or url.database in (None, "", ":memory:"):
        raise RuntimeError("Requires file-backed SQLite; use pg_dump for PostgreSQL.")
    source = Path(url.database)
    if not source.is_absolute():
        source = Path(app.instance_path) / source
    if not source.exists():
        raise FileNotFoundError(source)
    target = Path(destination).expanduser().resolve()
    target.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(str(source)) as src, sqlite3.connect(str(target)) as dst:
        src.backup(dst)
    print(f"Backup written to {target}")

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("destination")
    backup(parser.parse_args().destination)
