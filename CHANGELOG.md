# StudentHub CHANGELOG

All notable changes to StudentHub are documented in this file.

## RC6 — Deployment-Ready Remediation (7 December 2026)

### Backend
- Rewrote `config.py`: SMTP settings, upload limits, malware scan toggle,
  rate-limit windows, production validation (rejects SQLite in production,
  requires explicit strong JWT_SECRET, disables DEMO_SEED, explicit CORS
  origins only).
- Rewrote `models.py`: Added `AuthToken` (SHA-256 hashed single-use tokens),
  `NoticeFile` (owned notice attachments), claim identity fields on
  `CampusRequest`, community metadata on `Space`, `sha256` and `demo`
  columns.
- Rewrote `auth.py`: bcrypt password hashing, JWT with `ver` session
  revocation claim, CSRF protection, HttpOnly/SameSite=Strict session
  cookies, role-based access dependencies, email verification gate.
- Rewrote `database.py`: SQLAlchemy engine with pool_pre_ping, SQLite
  pragmas (foreign_keys=ON, WAL mode), session cleanup on exceptions.
- Rewrote `emailer.py`: SMTP delivery returning explicit
  `sent`/`not_configured`/`failed` status; no credentials or message bodies
  logged.
- Rewrote `tokens.py`: SHA-256 token hashes, `issue_token` invalidates
  older unused tokens of same kind, `consume_token` uses row lock
  (`SELECT ... FOR UPDATE`) for single-use enforcement.
- Rewrote `uploader.py`: Extension whitelist (PDF/PNG/JPG/JPEG), magic-byte
  signature check, 10 MB limit, PIL image decode + re-encode (metadata
  stripped, pixel bound), PDF `%%EOF` and active-content scan, optional
  ClamAV INSTREAM (fail closed).
- Rewrote `ratelimit.py`: Process-local sliding-window limiter with memory
  bounds.
- Rewrote `campus_router.py`: All 8 campus modules with RULES/TRANSITIONS,
  draft/publish/renew/status workflows, private contact stripping from
  public payloads, safe search (excludes `contact`), ownership checks,
  claim identity validation, request resolution with row locks, CSV
  exports, non-destructive demo refresh, account lifecycle
  (activate/suspend/reset-password).
- Rewrote `auth_router.py`: Login/logout with cookie/CSRF, verification
  gate, forgot/reset password with honest SMTP status, profile update
  with re-verification on email change.
- Rewrote `public_router.py`: Public spaces/notices, unified
  `/api/search` across notices and campus listings, manager directory,
  space requests.
- Rewrote `manager_router.py`: Manager notice CRUD with draft/publish/
  archive, attachment ownership validation, expiry validation.
- Rewrote `admin_router.py`: Super admin stats, spaces/managers/students
  management, exports (CSV, audit-logged), audit history.
- Rewrote `upload_router.py`: Owned notice attachments, rate limit,
  upload validation.
- Rewrote `main.py`: Security headers (CSP, HSTS in production,
  X-Content-Type-Options, X-Frame-Options, Referrer-Policy,
  Permissions-Policy), TrustedHost, CORS, draft-safe static attachments,
  SPA serving with path traversal guard.
- Added migration `005_legacy_column_reconciliation.py`: Adds missing
  columns (`is_draft`, `is_demo`, `kind`, `detail`, `original_name`,
  `content_type`, `created_at`) on older RC5 databases; no-op on fresh
  installs; safe to re-run.

### Frontend
- Rewrote `frontend/src/pages/Campus.jsx`: Complete campus browse
  (filters, pagination, sort), detail (gallery, PDF preview, calendar,
  claims, contact, reports), form (uploads, draft/publish, renewal,
  status), account/moderation/student-admin/audit/export pages.
- Added `frontend/src/pages/ForgotPassword.jsx`,
  `ResetPassword.jsx`, `VerifyEmail.jsx`, `NotFound.jsx`.
- Updated `frontend/src/App.jsx`: Added forgot/reset/verify routes and
  `*` fallback to NotFound.
- Updated `frontend/src/pages/SearchNotices.jsx`: Integrated unified
  `/api/search` endpoint.
- Updated manager/admin dashboards: campus stats, moderation links,
  draft/publish toggles, expired notice indicators.
- Added `frontend/src/index.css`: Campus styles, responsive breakpoints
  (320/375/768/desktop), focus-visible states.
- Added `frontend/e2e/studenthub.spec.js`: 6 Playwright E2E tests
  (pages, search, draft/publish/approve, claim, recovery, mobile
  overflow).
- Added `frontend/playwright.config.js`: Chromium configuration.
- Production Vite build verified (1851 modules, ~2.6s).

### Migrations
- New `005_legacy_column_reconciliation.py` for older RC5 database
  reconciliation.
- All migrations (001–005) verified: fresh install, repeat upgrade, and
  legacy RC5 upgrade without data loss.

### Testing
- New `backend/tests/test_rc6_regressions.py`: Regression tests for all
  RC5 defects (private contact search exclusion, draft privacy, expired
  listing renewal, claim identity + competing claims, status transitions,
  cross-space authorization, date/URL/numeric validation, upload
  validation, local SMTP verify+reset, missing-SMTP honesty, session
  revocation on suspension, export role limits, demo refresh safety).
- New `backend/tests/test_migrations.py`: Fresh install and legacy
  upgrade tests.
- All 33 backend tests pass.
- 6 Playwright E2E tests pass.
- Frontend production build passes.

### Documentation
- New `DEPLOYMENT.md`: Single Docker/VPS + split deployment, HTTPS/Caddy,
  backups, rollback, CI, security checklist.
- New `ARCHITECTURE.md`: Security model, data model, 8 modules, topology.
- New `RC6_VALIDATION.md`: PASS/FAIL/BLOCKED matrix with real outputs.
- Updated `README.md`: Windows/Linux setup, Docker, production,
  credentials, limitations.
- Updated `CHANGELOG.md`: This entry.

### Bugs Fixed (RC5 defects)
- Private contact details excluded from public search and public listing
  payloads.
- Unauthorized lost/found status transitions prevented (students limited
  to student-allowed statuses; managers limited to their space).
- Expired listing editing requires renewal before publishing.
- Duplicate/invalid claims rejected (identity required, competing pending
  claims auto-rejected).
- Contact disclosure without authorization prevented (private-files only
  owner/manager/admin).
- Dates, deadlines, URLs, and numerics validated.
- Drafts created without temporarily publishing (moderation=draft, 404
  publicly until approved).
- Unified search across notices and campus services added.
- Expired demo records handled safely (refresh deletes only `demo=True`).
- Transaction rollback and IntegrityError conflict handling added.
- Audit bug: session_version increments on suspension/logout/password
  change to revoke sessions.

## RC5
- Structured campus service listings, category-specific forms, images and
  PDF links.
- Student account registration, administrator verification and password
  reset, account-scoped saved notices, moderation and private
  claims/contact/report requests.
- Demo-only seed with 32 labelled sample listings and sample attachments.
- Alembic revisions 002 and 003; cleanup script protects new campus
  attachments.
- Notifications excluded.

## RC4 — Consistent Campus Portal UI
- All 19 page components reviewed for typography and styling.
- Replaced serif/editorial typography with Segoe UI/Arial, compact
  headings, factual homepage overview, subdued slate-blue palette,
  standardized controls.
- Manager and admin dashboards use shared role-specific navigation.
- Production frontend build verified.

## RC3 UI Update
- New editorial homepage, original architectural line illustration,
  responsive navigation, shared navy/maroon academic palette, notice rows
  with bookmarks, saved notices route, date/deadline section.
- React production bundle rebuilt.

## RC2
- Browser HttpOnly JWT cookies with SameSite=Strict and CSRF header.
- Logout and password-change revocation via session version.
- Mandatory first-login rotation for new managers.
- Admin reset endpoint, removed demo login display.
- Public space-request submission and admin review UI.
- Transactional approval, explicit Alembic initial migration.
- Archive/restore via visibility flag.
- Audit records for admin/manager mutations and successful logins.
- Additional API regression tests, npm lockfile, public search
  pagination controls, backup script and HTTPS proxy template.
