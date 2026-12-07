from sqlalchemy import create_engine, event
from sqlalchemy.orm import declarative_base, sessionmaker
from backend.config import settings

connect_args = {}
if settings.DATABASE_URL.startswith("sqlite"):
    connect_args = {"check_same_thread": False, "timeout": 30}

engine = create_engine(
    settings.DATABASE_URL,
    connect_args=connect_args,
    pool_pre_ping=True,
)

if settings.DATABASE_URL.startswith("sqlite"):
    @event.listens_for(engine, "connect")
    def _sqlite_pragmas(dbapi_connection, _record):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.execute("PRAGMA journal_mode=WAL")
        cursor.execute("PRAGMA busy_timeout=30000")
        cursor.close()


SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

Base = declarative_base()


def get_db():
    db = SessionLocal()
    try:
        yield db
    except Exception:
        # Every failed request leaves the session clean; handlers may also
        # commit/rollback explicitly for partial workflows.
        db.rollback()
        raise
    finally:
        db.close()


def ensure_table_columns():
    from sqlalchemy import inspect, text
    inspector = inspect(engine)
    if "users" not in inspector.get_table_names():
        return
    columns = {c["name"] for c in inspector.get_columns("users")}
    with engine.begin() as conn:
        for name, kind in {
            "full_name": "VARCHAR(255)",
            "email": "VARCHAR(255)",
            "office_location": "VARCHAR(255)",
            "bio": "TEXT",
            "session_version": "INTEGER NOT NULL DEFAULT 0",
            "must_change_password": "BOOLEAN NOT NULL DEFAULT FALSE",
            "email_verified": "BOOLEAN NOT NULL DEFAULT FALSE",
        }.items():
            if name not in columns:
                conn.execute(text(f"ALTER TABLE users ADD COLUMN {name} {kind}"))
