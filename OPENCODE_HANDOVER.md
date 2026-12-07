# StudentHub — OpenCode Technical Handover

Release: RC6 (deployment-ready remediation of RC5)
Project: StudentHub — Fergusson College (Autonomous), Pune
Handover date: 7 December 2026
Prepared for: Next AI assistant / developer / reviewer

------------------------------------------------------------------------------
1. PROJECT OVERVIEW
------------------------------------------------------------------------------

StudentHub is a campus notice board and student services portal for Fergusson
College (Autonomous), Pune. It provides eight structured campus service
modules (lost & found, accommodation, events, jobs, study materials,
academics, buy & sell, communities) plus official notices, user management
(Super Admin / Space Manager / Student), dashboards, security, and
deployment configuration.

Stack: React 18 + Vite frontend; FastAPI + SQLAlchemy + Alembic backend;
SQLite (development) / PostgreSQL (production); Alembic migrations.

Status: Functionally complete and internally validated. 33 backend tests
pass, frontend production build passes, 6 Playwright E2E tests pass.
Docker / live PostgreSQL runtime validation was BLOCKED (not installed on
this workstation); deployment configuration is reviewed but not executed.

Not a production-certified release. Requires target-host smoke test,
backup/restore drill, and HTTPS test before admitting real students.

------------------------------------------------------------------------------
2. PROJECT STRUCTURE
------------------------------------------------------------------------------

See PROJECT_STRUCTURE.txt for the complete directory tree with every file's
purpose.

Key entry points:
- Backend:  backend/main.py (FastAPI app `app`), run.py (uvicorn :8000)
- Frontend: frontend/src/main.jsx (React entry), frontend/src/App.jsx (router)

Top-level:
  backend/            FastAPI source (auth, models, routers, config, migrations, tests)
  frontend/           React Vite source (src/, dist/, e2e/)
  deploy/             Caddyfile reverse proxy template
  scripts/            backup.sh, cleanup_uploads.py, etc.
  alembic.ini         Alembic configuration
  docker-compose.yml  PostgreSQL + backend services
  .env.example        Environment variable template
  DEPLOYMENT.md       Deployment guide
  ARCHITECTURE.md     Architecture documentation
  README.md           Local setup, production, credentials
  CHANGELOG.md        Version history
  RC6_VALIDATION.md   PASS/FAIL/BLOCKED matrix with real outputs

------------------------------------------------------------------------------
3. CHANGES MADE (PREVIOUS SESSIONS)
------------------------------------------------------------------------------

All changes below are verified from the project history. No changes are
invented.

Backend (rewritten):
- config.py — SMTP, uploads, malware scan, rate limits, production guards
- models.py — AuthToken, NoticeFile, claim/community fields, sha256, demo
- database.py — SQLAlchemy engine, SQLite pragmas, session cleanup
- auth.py — bcrypt hashing, JWT with session_version revocation, CSRF,
  HttpOnly/SameSite cookies, role dependencies
- emailer.py — SMTP delivery with explicit sent/not_configured/failed status
- tokens.py — SHA-256 token hashes, single-use enforcement with row lock
- uploader.py — Extension/magic-byte/size/PIL/PDF/ClamAV upload validation
- ratelimit.py — Process-local sliding-window limiter
- campus_router.py — All 8 campus modules, RULES/TRANSITIONS, drafts/
  publish/renew/status, private contact stripping, safe search, ownership,
  claims, exports, demo refresh, account lifecycle
- auth_router.py — Login/logout/cookies/CSRF, verification gate, forgot/
  reset/resend, profile
- public_router.py — Public spaces/notices, unified /api/search, manager
  directory, space requests
- manager_router.py — Manager notice draft/publish/archive, attachment
  ownership, expiry validation
- admin_router.py — Super admin stats, spaces/managers/students, exports,
  audit
- upload_router.py — Owned notice attachments, rate limit
- main.py — Security headers/CSP/HSTS, TrustedHost, CORS, SPA serving

New migrations:
- backend/migrations/versions/005_legacy_column_reconciliation.py

New tests:
- backend/tests/test_rc6_regressions.py — Regression tests for all RC5 defects
- backend/tests/test_migrations.py — Fresh install + legacy upgrade

New frontend:
- frontend/src/pages/Campus.jsx — Complete browse/detail/form/account/moderation/admin
- frontend/src/pages/ForgotPassword.jsx, ResetPassword.jsx, VerifyEmail.jsx, NotFound.jsx
- frontend/src/pages/SearchNotices.jsx — Unified search integration
- frontend/e2e/studenthub.spec.js — 6 Playwright E2E tests
- frontend/playwright.config.js

Updated frontend:
- frontend/src/App.jsx — Added forgot/reset/verify routes, * -> NotFound fallback
- Manager/admin dashboards — campus stats, moderation links, draft/publish toggles
- frontend/src/index.css — Campus styles, responsive breakpoints

New documentation:
- DEPLOYMENT.md, ARCHITECTURE.md, RC6_VALIDATION.md

Updated documentation:
- README.md, CHANGELOG.md

Bugs fixed (RC5 defects):
- Private contact excluded from public search and public listing payloads
- Unauthorized lost/found status transitions prevented
- Expired listing editing requires renewal before publishing
- Duplicate/invalid claims rejected (identity required, competing claims auto-rejected)
- Contact disclosure without authorization prevented
- Dates, deadlines, URLs, numerics validated
- Drafts created without publishing (moderation=draft, 404 publicly)
- Unified search across notices and campus services
- Expired demo records handled safely (non-destructive refresh)
- Transaction rollback and IntegrityError handling
- Session revocation on suspension/logout/password change

Previous functionality replaced:
- None — existing working functionality preserved; no notifications or
  unrelated features added.

------------------------------------------------------------------------------
4. TECHNOLOGY STACK AND DEPENDENCIES
------------------------------------------------------------------------------

See ENVIRONMENT_REPORT.md for complete versions.

Runtime:
- Python 3.13.5 (backend)
- Node.js v24.11.1, npm 11.6.2 (frontend)
- SQLite (development database)
- PostgreSQL 15+ (production, via docker-compose)

Python packages (13): fastapi, uvicorn, sqlalchemy, pydantic,
pydantic-settings, python-jose, passlib[bcrypt], bcrypt, python-multipart,
alembic, psycopg2-binary, pytest, httpx, Pillow

npm packages: react, react-dom, react-router-dom, axios, lucide-react,
date-fns; dev: vite, @vitejs/plugin-react, @playwright/test, @types/*

System requirements:
- Python 3.11+ with pip
- Node 22+ with npm
- (Production) Docker + Docker Compose or PostgreSQL 15+ server
- (Production) HTTPS reverse proxy (Caddy template in deploy/Caddyfile)

------------------------------------------------------------------------------
5. APPLICATION ARCHITECTURE
------------------------------------------------------------------------------

See ARCHITECTURE.md for full details.

Backend-to-frontend communication:
- Frontend axios client (baseURL=/api, withCredentials=true) auto-injects
  X-CSRF-Token from studenthub_csrf cookie and X-StudentHub-Client header
- Browser login sets HttpOnly, SameSite=Strict JWT cookie +
  studenthub_csrf cookie; script clients receive Bearer JWT in response
- Logout increments session_version, revoking all existing tokens/cookies
- Backend serves built frontend (frontend/dist) as static files; SPA
  fallback returns index.html for non-API routes

Authentication and authorization:
- Passwords: bcrypt-hashed (passlib), 12–72 UTF-8 bytes
- JWT: HS256, 30-minute expiry, includes `ver` (session_version) claim
- CSRF: X-CSRF-Token header required for state-changing browser requests
- Roles: SUPER_ADMIN (full platform), SPACE_MANAGER (own space),
  STUDENT (own submissions, saved, claims)
- Authorization: ownership or owns_space() checks on all mutating campus
  endpoints; cross-space moderation returns 403
- Email verification gate: unverified students cannot log in when
  REQUIRE_EMAIL_VERIFICATION=true
- Single-use tokens: SHA-256 hashes stored, row-locked consumption

Database connectivity:
- SQLAlchemy engine with pool_pre_ping; session per request with rollback
  on exception
- SQLite: foreign_keys=ON, WAL mode, busy_timeout=30s
- PostgreSQL: via DATABASE_URL connection string (production)

Major modules and relationships:
- Users (roles) → Spaces (managed by) → Notices (authored by users)
- CampusListings (8 modules: lost/housing/events/jobs/materials/academic/
  market/community) owned by users, in spaces
- CampusRequests (claim/report/contact) linked to listings and users
- CampusFiles / NoticeFiles (owned attachments)
- CampusSaves / NoticeSaves (user bookmarks)
- AuthTokens (verification/reset), AuditEvents (action log)

------------------------------------------------------------------------------
6. DATABASE
------------------------------------------------------------------------------

See DATABASE_SCHEMA.md for complete schema.

12 tables: users, auth_tokens, spaces, notices, notice_files,
space_requests, audit_events, campus_listings, campus_files,
campus_requests, campus_saves, notice_saves

Migrations (Alembic): 001 → 005. All upgrade-safe, downgrades disabled.
Fresh install and legacy RC5 upgrade both verified without data loss.

Seed data:
- seed.py: 13 spaces, 1 super admin (via bootstrap.py), 11 managers, ~14
  notices (Fergusson College, Pune)
- campus_seed.py: demo_student account + 32 fictional listings (4 per
  category × 8 modules), idempotent and non-destructive

Demo credentials (development only):
- admin / admin123 (Super Admin)
- cse_manager / manager123 (Space Manager)
- demo_student / DemoStudent123! (Student)

Recreate database on another machine:
  1. python -m venv .venv && activate
  2. pip install -r backend/requirements.txt
  3. Copy .env.example to .env; set DATABASE_URL, JWT_SECRET, ENVIRONMENT,
     DEMO_SEED=true
  4. python -m alembic upgrade head
  5. python -m backend.bootstrap  (create first admin interactively)
  6. DEMO_SEED=true python run.py  (seeds demo data on startup)
  7. curl http://127.0.0.1:8000/health

------------------------------------------------------------------------------
7. API DOCUMENTATION
------------------------------------------------------------------------------

See API_DOCUMENTATION.md for complete endpoint documentation.

Endpoint groups:
- /api/auth — login, logout, me, change-password, verify-email,
  resend-verification, forgot-password, reset-password, profile
- /api — spaces, spaces/{id}/notices, notices/search, notices/{id},
  search (unified), managers/directory, space-requests,
  admin/space-requests, upload
- /api/manager — me, notices, notices/{id}
- /api/campus — listings, listings/{id}, listings/{id}/requests, review,
  stats, mine, spaces/{kind}, files, private-files/{name}, students,
  demo/refresh, export
- /api/admin — stats, spaces, managers, notices, audit, export/{entity}

------------------------------------------------------------------------------
8. INSTALLATION AND EXECUTION
------------------------------------------------------------------------------

Prerequisites (Windows or Linux):
- Python 3.11+
- Node.js 22+ and npm
- (Production) Docker + Docker Compose or PostgreSQL 15+

Windows setup:
  1. python -m venv .venv
  2. .venv\Scripts\activate
  3. pip install -r backend/requirements.txt
  4. cd frontend && npm ci && npm run build && cd ..
  5. Copy .env.example to .env; edit values (JWT_SECRET required)
  6. $env:DEMO_SEED = "true"   (PowerShell) or set DEMO_SEED=true (CMD)
  7. python -m alembic upgrade head
  8. python -m backend.bootstrap  (create admin interactively)
  9. python run.py
  10. Open http://127.0.0.1:8000

Linux/macOS setup:
  1. python3 -m venv .venv && source .venv/bin/activate
  2. pip install -r backend/requirements.txt
  3. cd frontend && npm ci && npm run build && cd ..
  4. cp .env.example .env; edit values
  5. DEMO_SEED=true python -m alembic upgrade head
  6. python -m backend.bootstrap
  7. DEMO_SEED=true python run.py
  8. Open http://127.0.0.1:8000

Docker:
  1. cp .env.example .env; fill POSTGRES_PASSWORD, DATABASE_URL, JWT_SECRET
  2. docker compose up --build -d
  3. docker compose exec backend python -m alembic upgrade head
  4. docker compose exec backend python -m backend.bootstrap
  5. Open http://127.0.0.1:8000 (via reverse proxy with HTTPS in production)

Production build (frontend):
  cd frontend && npm run build  (outputs to frontend/dist, served by backend)

------------------------------------------------------------------------------
9. TESTING AND VALIDATION
------------------------------------------------------------------------------

See TEST_REPORT.md for actual results.

Backend tests: python -m pytest backend/tests -q
  Result: 33 passed, 0 failed (exit 0)

Frontend build: npm run build (in frontend/)
  Result: SUCCESS, 1851 modules, ~2.6s

Backend startup: curl http://127.0.0.1:8000/health
  Result: {"status":"healthy", ...}

Playwright E2E: npx playwright test
  Result: 6 passed, 0 failed (Chromium)

BLOCKED (not installed locally): Docker, PostgreSQL, CI pipeline
  Configuration files reviewed but not executed.

------------------------------------------------------------------------------
10. SECURITY REVIEW
------------------------------------------------------------------------------

Password hashing: bcrypt via passlib, 12–72 byte limit, constant-time verify
Authentication: JWT (HS256, 30 min), HttpOnly/SameSite=Strict cookies,
  Bearer token for script clients
Session management: session_version increments on logout/password-change/
  suspension; JWT `ver` claim validated on each request
JWT security: Secret from environment (auto-generated in dev, required in
  prod, min 32 chars); HS256 algorithm
Role-based access control: SUPER_ADMIN / SPACE_MANAGER / STUDENT; dependency
  functions enforce role and space ownership
SQL injection: SQLAlchemy ORM with parameterized queries; no raw SQL with
  user input except Alembic migrations (controlled)
XSS: CSP headers, no innerHTML in React, file served with CSP sandbox
CSRF: X-CSRF-Token header + studenthub_csrf cookie for state-changing
  browser requests; secrets.compare_digest
CORS: Explicit origins only (no wildcard in production); credentials mode
File upload validation: Extension whitelist, magic-byte signature, 10 MB
  limit, PIL decode+re-encode (metadata stripped), PDF %%EOF/active-content
  scan, optional ClamAV (fail closed)
Input validation: Dates/deadlines/URLs/numerics/enums validated in schemas
  and campus_router.validate()
Rate limiting: Process-local sliding window on login, registration, uploads,
  submissions, password reset
Environment management: .env.example template; no secrets in repo;
  production validates JWT_SECRET, disables DEMO_SEED, requires PostgreSQL

Known limitations:
- Rate limiting is process-local (not shared across containers); use edge
  limiter when scaled
- No malware scanner bundled; ClamAV integration is wired but not installed
- No email delivery subsystem; SMTP only for verification/reset links
- Demo credentials present in seed data (development only)

------------------------------------------------------------------------------
11. CURRENT PROJECT STATUS
------------------------------------------------------------------------------

Fully implemented and verified:
- All 8 campus modules (lost & found, accommodation, events, jobs, study
  materials, academics, buy & sell, communities)
- Draft/publish/approve/reject/archive workflows
- Claims with identity verification, single-use tokens
- Private contact stripping and access control
- Unified /api/search
- Email verification and password recovery (SMTP configurable, honest when
  unset)
- Role-based access control (3 roles)
- Dashboard stats, audit history, CSV exports
- Account activation/suspension/recovery
- 33 backend tests, frontend build, 6 E2E tests

Implemented but not verified:
- Docker / PostgreSQL runtime (BLOCKED — not installed locally)
- CI pipeline execution (BLOCKED — not executed locally)
- Live SMTP / ClamAV (not installed; fallback behavior tested)

Partially implemented:
- None — all planned features implemented

Not implemented (intentional scope):
- Notifications / broadcast email
- Cloud object storage (local uploads only)
- Malware scanner bundled (ClamAV hook only)
- Live map distance service

Known bugs:
- None known (all RC5 defects fixed and tested)

Technical debt:
- Process-local rate limiting (not shared across containers)
- bcrypt passlib version warning (utcnow deprecation, non-breaking)

Recommended future improvements:
- Shared rate limiter (Redis) for horizontal scaling
- Live ClamAV deployment for production uploads
- CI pipeline execution with PostgreSQL service container
- Production smoke test and backup/restore drill on target host

------------------------------------------------------------------------------
12. DEPLOYMENT READINESS
------------------------------------------------------------------------------

See DEPLOYMENT.md for full deployment guide.

Current deployment configuration:
- docker-compose.yml: PostgreSQL 15-alpine + backend service, named volumes
  for postgres_data and uploads, healthcheck on db
- backend/Dockerfile: Multi-stage (Node build + Python 3.11-slim),
  runs alembic upgrade head + uvicorn, non-root appuser
- deploy/Caddyfile: Reverse proxy template for HTTPS
- scripts/backup.sh: pg_dump + uploads tar with SHA256 checksums
- .github/workflows/ci.yml: Python tests + Node build on push/PR

Production database requirements:
- PostgreSQL 15+ (DATABASE_URL must be PostgreSQL in production)
- Persistent volume for database and uploads

Hosting requirements:
- Single server: Docker Compose on one host (baseline)
- Split: Separate PostgreSQL, backend, and static frontend hosts

Environment variables:
- Required in production: POSTGRES_PASSWORD, DATABASE_URL (PostgreSQL),
  JWT_SECRET (strong, min 32 chars), ENVIRONMENT=production
- Optional: SMTP_* for email verification/reset

Reverse proxy:
- Caddy template in deploy/Caddyfile; reverse_proxy to 127.0.0.1:8000
- Backend bound to loopback only (127.0.0.1:8000)

Persistent storage:
- PostgreSQL data volume; uploads volume; both must be backed up

Backup and recovery:
- scripts/backup.sh creates timestamped backups with database.dump,
  uploads.tar.gz, SHA256SUMS
- Restore: restore dump + uploads, redeploy previous image/commit

Known deployment blockers:
- Docker not installed locally — runtime not tested
- PostgreSQL not installed locally — production database path not tested
- CI not executed locally
- Must run target-host smoke, backup/restore drill, HTTPS test before
  production use

------------------------------------------------------------------------------
END OF HANDOVER
------------------------------------------------------------------------------
