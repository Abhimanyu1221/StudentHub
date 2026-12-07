"""Fresh-install, repeatable and legacy (RC5) Alembic upgrade checks."""
import os
import sqlite3
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

LEGACY_SCHEMA = """
CREATE TABLE alembic_version (version_num VARCHAR(32) NOT NULL PRIMARY KEY);
INSERT INTO alembic_version (version_num) VALUES ('003');
CREATE TABLE users (
    id INTEGER PRIMARY KEY, username VARCHAR(50) NOT NULL UNIQUE, email VARCHAR(255),
    password_hash VARCHAR(255) NOT NULL, role VARCHAR(20) NOT NULL,
    full_name VARCHAR(255), is_active BOOLEAN NOT NULL DEFAULT TRUE,
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE spaces (
    id INTEGER PRIMARY KEY, name VARCHAR(200) NOT NULL, description TEXT NOT NULL,
    college VARCHAR(200) NOT NULL, type VARCHAR(30) NOT NULL,
    is_active BOOLEAN NOT NULL DEFAULT TRUE, created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE notices (
    id INTEGER PRIMARY KEY, space_id INTEGER NOT NULL, author_id INTEGER NOT NULL,
    title VARCHAR(200) NOT NULL, description TEXT NOT NULL, category VARCHAR(30) NOT NULL,
    is_important BOOLEAN NOT NULL DEFAULT FALSE, attachment_url VARCHAR(500),
    expires_at TIMESTAMP, is_hidden BOOLEAN NOT NULL DEFAULT FALSE,
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE space_requests (
    id INTEGER PRIMARY KEY, name VARCHAR(100) NOT NULL, description TEXT NOT NULL,
    email VARCHAR(254) NOT NULL, status VARCHAR(20) NOT NULL DEFAULT 'pending',
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE audit_events (
    id INTEGER PRIMARY KEY, actor_id INTEGER, action VARCHAR(100) NOT NULL,
    target VARCHAR(200) NOT NULL, created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE campus_listings (
    id INTEGER PRIMARY KEY, space_id INTEGER NOT NULL, owner_id INTEGER NOT NULL,
    kind VARCHAR(30) NOT NULL, title VARCHAR(160) NOT NULL, description TEXT NOT NULL,
    details JSON NOT NULL, files JSON NOT NULL, moderation VARCHAR(20) NOT NULL,
    status VARCHAR(30) NOT NULL, reason TEXT NOT NULL DEFAULT '',
    expires_at TIMESTAMP, created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE campus_files (
    name VARCHAR(80) NOT NULL PRIMARY KEY, owner_id INTEGER NOT NULL, size INTEGER NOT NULL
);
CREATE TABLE campus_requests (
    id INTEGER PRIMARY KEY, listing_id INTEGER NOT NULL, user_id INTEGER NOT NULL,
    kind VARCHAR(20) NOT NULL, message VARCHAR(1000) NOT NULL,
    status VARCHAR(20) NOT NULL DEFAULT 'pending'
);
INSERT INTO users (id, username, password_hash, role) VALUES (1, 'legacy_user', 'x', 'STUDENT');
INSERT INTO spaces (id, name, description, college, type) VALUES (1, 'Legacy Space', 'kept', 'College', 'DEPARTMENT');
INSERT INTO notices (id, space_id, author_id, title, description, category) VALUES (1, 1, 1, 'Legacy notice', 'kept', 'GENERAL');
INSERT INTO campus_listings (id, space_id, owner_id, kind, title, description, details, files, moderation, status) VALUES (1, 1, 1, 'lost', 'Legacy listing', 'kept', '{}', '[]', 'approved', 'Lost');
INSERT INTO campus_requests (id, listing_id, user_id, kind, message) VALUES (1, 1, 1, 'report', 'kept');
INSERT INTO campus_files (name, owner_id, size) VALUES ('abc.png', 1, 10);
INSERT INTO audit_events (id, actor_id, action, target) VALUES (1, 1, 'legacy.action', '1');
INSERT INTO space_requests (id, name, description, email) VALUES (1, 'Legacy request', 'kept', 'legacy@example.invalid');
"""


def _run_upgrade(database_url):
    env = os.environ.copy()
    env["DATABASE_URL"] = database_url
    env["ENVIRONMENT"] = "development"
    env["DEMO_SEED"] = "false"
    result = subprocess.run(
        [sys.executable, "-m", "alembic", "upgrade", "head"],
        cwd=ROOT,
        env=env,
        capture_output=True,
        text=True,
        timeout=120,
    )
    assert result.returncode == 0, result.stdout + result.stderr


def test_fresh_install_and_repeat_upgrade():
    directory = Path(tempfile.mkdtemp(prefix="studenthub-migration-"))
    database = directory / "fresh.db"
    url = "sqlite:///" + str(database)

    _run_upgrade(url)
    _run_upgrade(url)  # upgrades must be safe to re-run

    with sqlite3.connect(database) as connection:
        tables = {row[0] for row in connection.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        expected = {
            "users", "spaces", "notices", "notice_saves", "space_requests", "audit_events",
            "campus_listings", "campus_files", "campus_saves", "campus_requests",
            "auth_tokens", "notice_files",
        }
        assert expected <= tables, expected - tables
        user_columns = {row[1] for row in connection.execute("PRAGMA table_info(users)")}
        assert {"email_verified", "session_version", "must_change_password"} <= user_columns
        listing_columns = {row[1] for row in connection.execute("PRAGMA table_info(campus_listings)")}
        assert "demo" in listing_columns
        request_columns = {row[1] for row in connection.execute("PRAGMA table_info(campus_requests)")}
        assert {"claimant_name", "claimant_roll_no", "claimant_email", "proof", "identity_verified"} <= request_columns
        version = connection.execute("SELECT version_num FROM alembic_version").fetchone()[0]
        assert version == "005"


def test_legacy_rc5_database_upgrades_without_losing_records():
    directory = Path(tempfile.mkdtemp(prefix="studenthub-legacy-"))
    database = directory / "rc5.db"
    with sqlite3.connect(database) as connection:
        connection.executescript(LEGACY_SCHEMA)
    before = database.stat().st_size

    _run_upgrade("sqlite:///" + str(database))

    with sqlite3.connect(database) as connection:
        assert connection.execute("SELECT version_num FROM alembic_version").fetchone()[0] == "005"
        # Existing records survive untouched.
        assert connection.execute("SELECT username FROM users WHERE id=1").fetchone()[0] == "legacy_user"
        assert connection.execute("SELECT title FROM notices WHERE id=1").fetchone()[0] == "Legacy notice"
        assert connection.execute("SELECT title FROM campus_listings WHERE id=1").fetchone()[0] == "Legacy listing"
        assert connection.execute("SELECT message FROM campus_requests WHERE id=1").fetchone()[0] == "kept"
        assert connection.execute("SELECT name FROM campus_files WHERE name='abc.png'").fetchone()[0] == "abc.png"
        # Missing columns are added with safe defaults.
        notice_columns = {row[1] for row in connection.execute("PRAGMA table_info(notices)")}
        assert {"is_draft", "is_demo"} <= notice_columns
        assert connection.execute("SELECT is_draft, is_demo FROM notices WHERE id=1").fetchone() == (0, 0)
        assert connection.execute("SELECT kind FROM space_requests WHERE id=1").fetchone()[0] == "space"
        audit_columns = {row[1] for row in connection.execute("PRAGMA table_info(audit_events)")}
        assert "detail" in audit_columns
        file_columns = {row[1] for row in connection.execute("PRAGMA table_info(campus_files)")}
        assert {"original_name", "content_type", "created_at"} <= file_columns
        request_columns = {row[1] for row in connection.execute("PRAGMA table_info(campus_requests)")}
        assert "created_at" in request_columns
        assert connection.execute("SELECT created_at FROM campus_requests WHERE id=1").fetchone()[0] is not None
        # New tables are created for the account features.
        tables = {row[0] for row in connection.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        assert {"auth_tokens", "notice_files"} <= tables
        assert database.stat().st_size >= before
