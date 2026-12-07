"""Account tokens, attachment ownership, community and claim metadata.

Upgrade-safe: every object is created only when absent, so the migration can
run on both a fresh database and an existing RC5 database.
"""
from alembic import op
from sqlalchemy import inspect, text

revision = "004"
down_revision = "003"
branch_labels = None
depends_on = None

COLUMNS = {
    "users": {
        "email_verified": "BOOLEAN NOT NULL DEFAULT FALSE",
    },
    "spaces": {
        "is_verified": "BOOLEAN NOT NULL DEFAULT FALSE",
        "cover_image": "VARCHAR(80)",
        "coordinator": "VARCHAR(160)",
        "join_url": "VARCHAR(500)",
    },
    "campus_listings": {
        "demo": "BOOLEAN NOT NULL DEFAULT FALSE",
    },
    "campus_files": {
        "sha256": "VARCHAR(64)",
    },
    "campus_requests": {
        "claimant_name": "VARCHAR(120)",
        "claimant_roll_no": "VARCHAR(60)",
        "claimant_email": "VARCHAR(254)",
        "proof": "VARCHAR(1000)",
        "identity_verified": "BOOLEAN NOT NULL DEFAULT FALSE",
        "resolution_note": "VARCHAR(1000)",
        "reviewed_by": "INTEGER",
        "reviewed_at": "TIMESTAMP",
    },
}

INDEXES = {
    "users": [("ix_users_email", "email")],
    "campus_listings": [
        ("ix_campus_listings_demo", "demo"),
        ("ix_campus_listings_kind", "kind"),
        ("ix_campus_listings_moderation", "moderation"),
        ("ix_campus_listings_status", "status"),
        ("ix_campus_listings_expires_at", "expires_at"),
        ("ix_campus_listings_title", "title"),
    ],
    "campus_requests": [
        ("ix_campus_requests_listing_id", "listing_id"),
        ("ix_campus_requests_user_id", "user_id"),
        ("ix_campus_requests_kind", "kind"),
        ("ix_campus_requests_status", "status"),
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

    # New tables are defined by the current ORM metadata; create only if absent.
    from backend.models import AuthToken, NoticeFile
    for model in (AuthToken, NoticeFile):
        model.__table__.create(bind, checkfirst=True)


def downgrade():
    raise RuntimeError("Destructive downgrade disabled; restore a verified backup.")
