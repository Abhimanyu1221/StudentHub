from sqlalchemy import create_engine, event, inspect, text
from sqlalchemy.orm import declarative_base, sessionmaker
from backend.config import settings


# ==========================================================
# Database URL Configuration
# ==========================================================

database_url = settings.DATABASE_URL

# Explicitly select psycopg2 for PostgreSQL
# Fixes SQLAlchemy 2.1+ driver compatibility on Render
if database_url.startswith("postgresql://"):
    database_url = database_url.replace(
        "postgresql://",
        "postgresql+psycopg2://",
        1
    )


# ==========================================================
# Database Configuration
# ==========================================================

connect_args = {}

engine_options = {
    "pool_pre_ping": True
}


# SQLite Configuration (Local Development)
if database_url.startswith("sqlite"):

    connect_args = {
        "check_same_thread": False,
        "timeout": 30
    }


# PostgreSQL Configuration (Supabase Cloud)
elif database_url.startswith("postgresql"):

    connect_args = {
        "sslmode": "require",
        "connect_timeout": 10
    }

    engine_options.update({
        "pool_size": 5,
        "max_overflow": 2,
        "pool_timeout": 30,
        "pool_recycle": 1800
    })


# ==========================================================
# Create Database Engine
# ==========================================================

engine = create_engine(
    database_url,
    connect_args=connect_args,
    **engine_options
)


# ==========================================================
# SQLite-Specific Settings
# ==========================================================

if database_url.startswith("sqlite"):

    @event.listens_for(engine, "connect")
    def _sqlite_pragmas(dbapi_connection, _record):

        cursor = dbapi_connection.cursor()

        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.execute("PRAGMA journal_mode=WAL")
        cursor.execute("PRAGMA busy_timeout=30000")

        cursor.close()


# ==========================================================
# Database Session Configuration
# ==========================================================

SessionLocal = sessionmaker(
    autocommit=False,
    autoflush=False,
    bind=engine
)


# Base class for SQLAlchemy models
Base = declarative_base()


# ==========================================================
# Database Dependency for FastAPI
# ==========================================================

def get_db():

    db = SessionLocal()

    try:
        yield db

    except Exception:

        # Roll back failed database transactions
        db.rollback()

        raise

    finally:

        # Return the connection to the connection pool
        db.close()


# ==========================================================
# Legacy Database Column Reconciliation
# ==========================================================

def ensure_table_columns():

    inspector = inspect(engine)

    if "users" not in inspector.get_table_names():
        return

    columns = {
        c["name"]
        for c in inspector.get_columns("users")
    }

    with engine.begin() as conn:

        for name, kind in {

            "full_name": "VARCHAR(255)",

            "email": "VARCHAR(255)",

            "office_location": "VARCHAR(255)",

            "bio": "TEXT",

            "session_version":
                "INTEGER NOT NULL DEFAULT 0",

            "must_change_password":
                "BOOLEAN NOT NULL DEFAULT FALSE",

            "email_verified":
                "BOOLEAN NOT NULL DEFAULT FALSE",

        }.items():

            if name not in columns:

                conn.execute(
                    text(
                        f"ALTER TABLE users "
                        f"ADD COLUMN {name} {kind}"
                    )
                )
