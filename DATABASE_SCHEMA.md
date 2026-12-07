# StudentHub Database Schema

Database: SQLite (development) / PostgreSQL (production)
ORM: SQLAlchemy 2.0.36
Migrations: Alembic (revisions 001–005)

------------------------------------------------------------------------------
1. TABLES AND COLUMNS
------------------------------------------------------------------------------

users
  id              INTEGER PK, index
  username        VARCHAR, unique, index, not null
  password_hash   VARCHAR, not null
  session_version INTEGER not null default 0
  must_change_password BOOLEAN not null default false
  role            ENUM(STUDENT, SUPER_ADMIN, SPACE_MANAGER) not null
  space_id        INTEGER FK -> spaces.id, nullable
  is_active       BOOLEAN not null default true
  email_verified  BOOLEAN not null default false
  created_at      DATETIME not null
  full_name       VARCHAR(255)
  email           VARCHAR(255), index
  office_location VARCHAR(255)
  bio             TEXT

auth_tokens
  id              INTEGER PK
  user_id         INTEGER FK -> users.id, index, not null
  kind            VARCHAR(30), index, not null
  token_hash      VARCHAR(64), unique, index, not null
  expires_at      DATETIME, index, not null
  used_at         DATETIME, nullable
  created_at      DATETIME not null

spaces
  id              INTEGER PK, index
  name            VARCHAR, index, not null
  description     TEXT, not null
  college         VARCHAR not null default 'Fergusson College (Autonomous), Pune'
  type            ENUM(COLLEGE, DEPARTMENT, STUDENT_COMMUNITY, ACADEMIC,
                        ACCOMMODATION, LOST_AND_FOUND, OPPORTUNITIES,
                        EVENTS, GENERAL) not null default DEPARTMENT
  is_active       BOOLEAN not null default true
  created_at      DATETIME not null
  is_verified     BOOLEAN not null default false
  cover_image     VARCHAR(80), nullable
  coordinator     VARCHAR(160), nullable
  join_url        VARCHAR(500), nullable

notices
  id              INTEGER PK, index
  space_id        INTEGER FK -> spaces.id, index, not null
  author_id       INTEGER FK -> users.id, not null
  title           VARCHAR, index, not null
  description     TEXT, not null
  category        ENUM(GENERAL, ACADEMIC, EXAM, ASSIGNMENT, EVENT,
                        OPPORTUNITY, STUDY_MATERIAL, ACCOMMODATION,
                        BUY_SELL, OTHER) not null default GENERAL
  is_important    BOOLEAN not null default false
  attachment_url  VARCHAR, nullable
  expires_at      DATETIME, index, nullable
  is_hidden       BOOLEAN not null default false
  is_draft        BOOLEAN not null default false, index
  is_demo         BOOLEAN not null default false, index
  created_at      DATETIME not null
  updated_at      DATETIME not null

notice_files
  name            VARCHAR(80) PK
  owner_id        INTEGER FK -> users.id, index, not null
  size            INTEGER not null
  original_name   VARCHAR(255), nullable
  content_type    VARCHAR(100), nullable
  sha256          VARCHAR(64), nullable
  created_at      DATETIME not null

space_requests
  id              INTEGER PK
  name            VARCHAR(100) not null
  description     TEXT not null
  email           VARCHAR(254) not null
  status          VARCHAR(20) not null default 'pending'
  kind            VARCHAR(30) not null default 'space'
  created_at      DATETIME not null

audit_events
  id              INTEGER PK
  actor_id        INTEGER, nullable
  action          VARCHAR(100) not null
  target          VARCHAR(200) not null
  detail          VARCHAR(500), nullable
  created_at      DATETIME not null

campus_listings
  id              INTEGER PK
  space_id        INTEGER FK -> spaces.id, index, not null
  owner_id        INTEGER FK -> users.id, index, not null
  kind            VARCHAR(30), index, not null
  title           VARCHAR(160), index, not null
  description     TEXT, not null
  details         JSON, not null default {}
  files           JSON, not null default []
  moderation      VARCHAR(20), index, not null default 'pending'
  status          VARCHAR(30), index, not null
  reason          TEXT not null default ''
  expires_at      DATETIME, index, nullable
  created_at      DATETIME not null
  updated_at      DATETIME not null
  demo            BOOLEAN not null default false, index

campus_files
  name            VARCHAR(80) PK
  owner_id        INTEGER FK -> users.id, index, not null
  size            INTEGER not null
  original_name   VARCHAR(255), nullable
  content_type    VARCHAR(100), nullable
  sha256          VARCHAR(64), nullable
  created_at      DATETIME not null

campus_requests
  id              INTEGER PK
  listing_id      INTEGER FK -> campus_listings.id, index, not null
  user_id         INTEGER FK -> users.id, index, not null
  kind            VARCHAR(20), index, not null
  message         VARCHAR(1000) not null
  status          VARCHAR(20) not null default 'pending', index
  claimant_name   VARCHAR(120), nullable
  claimant_roll_no VARCHAR(60), nullable
  claimant_email  VARCHAR(254), nullable
  proof           VARCHAR(1000), nullable
  identity_verified BOOLEAN not null default false
  resolution_note VARCHAR(1000), nullable
  reviewed_by     INTEGER FK -> users.id, nullable
  reviewed_at     DATETIME, nullable
  created_at      DATETIME not null

campus_saves
  user_id         INTEGER FK -> users.id, part of PK
  listing_id      INTEGER FK -> campus_listings.id, part of PK

notice_saves
  user_id         INTEGER FK -> users.id, part of PK
  notice_id       INTEGER FK -> notices.id, part of PK

------------------------------------------------------------------------------
2. INDEXES
------------------------------------------------------------------------------

campus_listings:
  ix_campus_public_feed    (kind, moderation, status, expires_at)
  ix_campus_owner_moderation (owner_id, moderation)
  ix_campus_listings_demo  (demo)
  ix_campus_listings_kind  (kind)
  ix_campus_listings_moderation (moderation)
  ix_campus_listings_status (status)
  ix_campus_listings_expires_at (expires_at)
  ix_campus_listings_title (title)

campus_requests:
  ix_campus_request_listing_status (listing_id, status)
  ix_campus_requests_listing_id (listing_id)
  ix_campus_requests_user_id (user_id)
  ix_campus_requests_kind (kind)
  ix_campus_requests_status (status)

users: ix_users_email (email)
notices: ix_notices_is_draft (is_draft), ix_notices_is_demo (is_demo)

------------------------------------------------------------------------------
3. RELATIONSHIPS
------------------------------------------------------------------------------

users.spaces          -> spaces (via space_id, many-to-one)
users.created_notices -> notices (one-to-many)
spaces.managers       -> users (via space_id, one-to-many)
spaces.notices        -> notices (one-to-many, cascade delete)
notices.space         -> spaces (many-to-one)
notices.author        -> users (many-to-one)
campus_listings.space -> spaces (many-to-one)
campus_listings.owner -> users (many-to-one)
campus_requests.listing -> campus_listings (many-to-one)
campus_requests.user  -> users (many-to-one)
campus_requests.reviewed_by -> users (many-to-one, nullable)
campus_files.owner    -> users (many-to-one)
auth_tokens.user      -> users (many-to-one)
campus_saves          -> users + campus_listings (many-to-many via PK)
notice_saves          -> users + notices (many-to-many via PK)

------------------------------------------------------------------------------
4. MIGRATIONS
------------------------------------------------------------------------------

001_initial: Base.metadata.create_all() + legacy user columns
             (full_name, email, office_location, bio, session_version,
              must_change_password)
002_campus:    Create campus_listings, campus_files, campus_requests,
               campus_saves tables; add STUDENT to userrole enum (Postgres)
003_notice_saves: Create notice_saves table
004_account_tokens_and_claims:
               Add email_verified to users; is_verified, cover_image,
               coordinator, join_url to spaces; demo to campus_listings;
               sha256 to campus_files; claimant_name/roll_no/email/proof,
               identity_verified, resolution_note, reviewed_by, reviewed_at
               to campus_requests; create auth_tokens, notice_files tables;
               indexes
005_legacy_column_reconciliation:
               Add is_draft, is_demo to notices; kind to space_requests;
               detail to audit_events; original_name, content_type,
               created_at to campus_files; created_at to campus_requests;
               indexes on notices; backfill created_at

All migrations are upgrade-safe (checkfirst=True, conditional ALTER).
Downgrades are disabled (destructive; restore from backup instead).

------------------------------------------------------------------------------
5. SEED DATA
------------------------------------------------------------------------------

seed.py: Official notice seed data for Fergusson College (Autonomous), Pune
  - 13 spaces (departments, academic, accommodation, events, library,
    hostels, placement, sports, cultural, lost & found)
  - 1 super admin (admin) — created via bootstrap.py interactively
  - 11 space managers (cse_manager, physics_manager, chemistry_manager,
    biotech_manager, arts_manager, hostel_manager, placement_manager,
    sports_manager, events_manager, library_manager, security_desk)
  - ~14 notices across categories (exam, academic, event, opportunity,
    study_material, accommodation, lost_and_found, assignment)

campus_seed.py: Fictional campus demo content (DEMO_SEED=true only)
  - demo_student account (demo_student / DemoStudent123!)
  - 8 categories × 4 demo listings = 32 fictional listings
  - Categories: lost, housing, events, jobs, materials, academic, market,
    community
  - Each demo listing has 1–2 fictional attachments (PNG/PDF)
  - Idempotent: skips existing demo titles; never deletes non-demo records
  - refresh_demo_listings(): deletes only demo=True rows and their related
    requests/saves/files, then re-seeds

Demo accounts (development only):
  - admin / admin123          (Super Admin)
  - cse_manager / manager123  (Space Manager)
  - demo_student / DemoStudent123! (Student)

------------------------------------------------------------------------------
6. RECREATE DATABASE ON ANOTHER MACHINE
------------------------------------------------------------------------------

Prerequisites: Python 3.11+, pip, virtualenv

1. Create virtual environment and install dependencies:
   python -m venv .venv
   .venv\Scripts\activate        (Windows)
   source .venv/bin/activate     (Linux/macOS)
   pip install -r backend/requirements.txt

2. Configure environment (.env based on .env.example):
   DATABASE_URL=sqlite:///./studenthub.db   (dev)
   ENVIRONMENT=development
   DEMO_SEED=true                            (to seed demo data)
   JWT_SECRET=<generate with python -c "import secrets; print(secrets.token_urlsafe(48))">

3. Run migrations:
   python -m alembic upgrade head

4. Create first administrator:
   python -m backend.bootstrap
   (Prompts for username and password; no default credentials)

5. Seed demo data:
   DEMO_SEED=true python run.py
   (runs seed_database() then seed_campus() on startup)

6. Verify:
   curl http://127.0.0.1:8000/health

For production, replace DATABASE_URL with PostgreSQL connection string and
set ENVIRONMENT=production with a strong JWT_SECRET.
