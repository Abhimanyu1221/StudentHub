"""Columns introduced by the RC5 service work but missing from older databases.

The original 001 migration called ``create_all`` only when the database was
empty. Databases created by an early RC5 build therefore kept their original
column set while the ORM gained new fields. This migration reconciles those
databases without touching existing rows, and is a no-op on fresh installs.

Every object is added only when absent so the migration is safe to re-run.
"""
from alembic import op
from sqlalchemy import inspect, text

revision = "005"
down_revision = "004"
branch_labels = None
depends_on = None

COLUMNS = {
    "notices": {
        "is_draft": "BOOLEAN NOT NULL DEFAULT FALSE",
        "is_demo": "BOOLEAN NOT NULL DEFAULT FALSE",
    },
    "space_requests": {
        "kind": "VARCHAR(30) NOT NULL DEFAULT 'space'",
    },
    "audit_events": {
        "detail": "VARCHAR(500)",
    },
    "campus_files": {
        "original_name": "VARCHAR(255)",
        "content_type": "VARCHAR(100)",
        "created_at": "TIMESTAMP",
    },
    "campus_requests": {
        "created_at": "TIMESTAMP",
    },
}

INDEXES = {
    "notices": [
        ("ix_notices_is_draft", "is_draft"),
        ("ix_notices_is_demo", "is_demo"),
    ],
}


def upgrade():
    bind = op.get_bind()
    inspector = inspect(bind)
    tables = set(inspector.get_table_names())

    for table, columns in COLUMNS.items():
        if table not in tables:
            continue
        existing = {c["name"] for c in inspector.get_columns(table)}
        for name, kind in columns.items():
            if name not in existing:
                bind.execute(text(f"ALTER TABLE {table} ADD COLUMN {name} {kind}"))

    inspector = inspect(bind)
    for table, indexes in INDEXES.items():
        if table not in tables:
            continue
        existing = {index["name"] for index in inspector.get_indexes(table)}
        for name, column in indexes:
            if name not in existing:
                bind.execute(text(f"CREATE INDEX IF NOT EXISTS {name} ON {table} ({column})"))

    # Existing rows predate the timestamp column; fill them so serializers never
    # receive NULL. New rows are written by the ORM. SQLite cannot add a column
    # with a non-constant default, so the backfill is a separate statement.
    for table in ("campus_files", "campus_requests"):
        if table in tables:
            bind.execute(text(f"UPDATE {table} SET created_at = CURRENT_TIMESTAMP WHERE created_at IS NULL"))


def downgrade():
    raise RuntimeError("Destructive downgrade disabled; restore a verified backup.")
