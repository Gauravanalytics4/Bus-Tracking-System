"""Add lookup indexes and route-stop uniqueness."""
from alembic import op
import sqlalchemy as sa
from flask import current_app

revision = "20261203_01"
down_revision = None
branch_labels = None
depends_on = None

def names(inspector, table, getter):
    try:
        return {x.get("name") for x in getattr(inspector, getter)(table)}
    except sa.exc.NoSuchTableError:
        return set()

def upgrade():
    # Create the complete current schema on a fresh installation. Existing
    # databases must be verified and stamped before using this baseline.
    current_app.extensions['migrate'].db.create_all()
    i = sa.inspect(op.get_bind())
    tables = set(i.get_table_names())
    if "gps_location" in tables and "ix_gps_bus_timestamp_id" not in names(i, "gps_location", "get_indexes"):
        op.create_index("ix_gps_bus_timestamp_id", "gps_location", ["bus_id", "timestamp", "id"])
    if "trip" in tables and "ix_trip_bus_status_started" not in names(i, "trip", "get_indexes"):
        op.create_index("ix_trip_bus_status_started", "trip", ["bus_id", "status", "started_at"])
    if "route_stop" in tables:
        ix, uq = names(i, "route_stop", "get_indexes"), names(i, "route_stop", "get_unique_constraints")
        if "uq_route_stop_order" not in ix | uq:
            op.create_index("uq_route_stop_order", "route_stop", ["route_id", "stop_order"], unique=True)
        if "uq_route_stop_pair" not in ix | uq:
            op.create_index("uq_route_stop_pair", "route_stop", ["route_id", "stop_id"], unique=True)

def downgrade():
    i = sa.inspect(op.get_bind())
    for table, indexes in (("route_stop", ["uq_route_stop_pair", "uq_route_stop_order"]), ("trip", ["ix_trip_bus_status_started"]), ("gps_location", ["ix_gps_bus_timestamp_id"])):
        if table in i.get_table_names():
            existing = names(i, table, "get_indexes")
            for index in indexes:
                if index in existing:
                    op.drop_index(index, table_name=table)
