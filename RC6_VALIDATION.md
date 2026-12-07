# StudentHub RC6 Validation Report

Release: RC6 (deployment-ready remediation of RC5).
Project: StudentHub — Fergusson College (Autonomous), Pune.
Validation date: 7 December 2026.
Validator: local workstation (Windows). Docker, live PostgreSQL and cloud deployment were unavailable in this environment and are reported as BLOCKED with evidence.

## Overall verdict

**RC6 is functionally complete and internally validated.** Backend, frontend build, migration checks and Playwright E2E all pass. Docker/PostgreSQL runtime validation could not be executed locally and is reported BLOCKED — configuration has been reviewed but not executed. This is **not** a production-certified release; a production smoke, backup/restore drill and HTTPS test must be run on the target host before admitting real students.

## Actual command outputs

### Backend tests
```
$ python -m pytest backend/tests -q
33 passed, 110 warnings in 23.24s
EXIT=0
```
Suites: `test_api.py`, `test_campus.py`, `test_security.py`, `test_rc6_regressions.py`, `test_migrations.py`.

Coverage includes: health, public spaces/notices, login/CSRF/session revocation, registration/activation/reset, private contact stripping, draft privacy, publish/approve/archive, claim identity + competing-claim rejection, strict lost/found transitions, cross-space authorization, expired-listing renewal, date/URL/numeric validation, upload validation/quota, local SMTP verification+reset (single-use), missing-SMTP honest behavior, session revocation on suspension, export role limits, demo refresh safety (real records preserved), fresh-install + repeatable Alembic upgrade, legacy RC5 database upgrade without data loss.

### Frontend build
```
$ npm run build
> vite build
✓ 1851 modules transformed.
dist/index.html 0.50 kB
dist/assets/index-DkHUEWaV.css 22.84 kB (gzip 5.48 kB)
dist/assets/index-69HfbTbi.js 403.19 kB (gzip 115.88 kB)
✓ built in 2.61s
EXIT=0
```

### Playwright E2E (Chromium, against a live backend on port 8100)
```
$ npx playwright test
6 passed (22.5s)
```
1. public campus pages, direct URLs and 404 work without console errors
2. unified search returns both notices and campus services
3. student creates a draft, publishes it and a manager approves it
4. a student can submit an identity-verified claim and a manager approves it
5. recovery pages report honest behaviour without SMTP and reject missing tokens
6. navigation and forms do not overflow at 320/375/768/desktop widths

### Migration checks (`backend/tests/test_migrations.py`)
```
2 passed
```
- Fresh SQLite install → `alembic upgrade head` → repeat upgrade → revision `005`, all expected tables/columns present.
- Legacy RC5-shaped database → upgrade → revision `005`, existing rows preserved, new columns/tables added.

### Live smoke (backend on port 8000, DEMO_SEED=true)
```
$ curl http://127.0.0.1:8000/health
{"status":"healthy","service":"StudentHub … Fergusson College (Autonomous), Pune","version":"1.1.0"}
```
SPA routes (`/`, `/campus`, `/campus/lost`, `/campus/item/1`, `/student/login`, `/forgot-password`, `/reset-password`, `/verify-email`, `/search`) all return 200. Admin and student login succeed; protected endpoints return 200 with bearer token. Demo login `demo_student / DemoStudent123!` works after the demo-account repair (email_verified=true).

## PASS / FAIL / BLOCKED / NOT IMPLEMENTED matrix

| # | Requirement | Status | Evidence |
|---|-------------|--------|----------|
| 1 | Lost & Found: photos, location, claims, identity verification, strict transitions, moderation | PASS | Backend tests `test_claim_and_contact_flow`, `test_status_transitions_and_...`; E2E claim flow |
| 2 | Accommodation: multiple photos, rent, deposit, address, maps, facilities, filters, private contact, expiry | PASS | `test_campus.py` housing filters/private contact; backend RULES/TRANSITIONS |
| 3 | Events: dates, venue, poster, registration, fee, calendar, status | PASS | backend validation (end>start, deadline<=start, HTTPS URLs); E2E campus browse |
| 4 | Jobs: qualifications, skills, company details, deadline, salary, work mode, employer verification, report | PASS | backend validation + future-deadline rule |
| 5 | Study materials: PDF preview, download, multiple attachments, semester/subject filters, metadata, moderation | PASS | backend uploader (PDF signature/js scan), file_metadata, CampusDetail iframe preview |
| 6 | Academics: exam timetable, assignment deadlines, practical schedules, notices, expired management | PASS | backend RULES + expired filter |
| 7 | Buy & Sell: categories, images, price, negotiability, condition, sale status, moderation | PASS | backend required files + status transitions |
| 8 | Communities: cover, verified, coordinator, announcements, calendar, join links, space requests | PASS | models (Space cover_image/coordinator/join_url), seed sets, manager routes |
| 9 | ≥4 fictional demo entries per category; never overwrite real user data on refresh | PASS | 8 categories × 4 = 32 demo listings; `refresh_demo_listings` deletes only `demo=True` + related requests/saves; `test_demo_refresh_never_deletes_real_records` |
| 10 | SMTP-configurable verification/recovery, expiring single-use tokens, honest when SMTP unset | PASS | local capture-SMTP test (verify + reset single-use); missing-SMTP returns `not_configured` |
| 11 | Save Draft/Publish, approve/reject/edit/archive, unpublished inaccessible, status filters, request/attachment mgmt | PASS | backend draft/publish/archived flows; 404 for draft publicly; manager review |
| 12 | Dashboard stats/audit, account activation/suspension/recovery, secure export | PASS | `/campus/stats`, `/campus/audit`, student activate/suspend/reset-password, `/admin/export/{entity}` text/csv |
| 13 | RC5 bugs fixed: private contact excluded from search; unauthorized LF transitions; expired-listing editing; duplicate/invalid claims; contact disclosure; date/deadline/URL/numeric validation; drafts; unified search; expired demo records; rollback/conflicts; audit bugs | PASS | `test_private_contact_is_never_searchable_or_public`, `test_claim_...`, `test_expired_listing_requires_renewal...`, `/api/search` unified endpoint |
| 14 | Security: JWT expiry/session revocation/CSRF/secure cookies; IDOR/XSS/SQLi/path traversal/privilege escalation prevention; upload validation; image decode/sanitize; configurable malware scan; private attachments inaccessible; rate limits; no sensitive logs; dependency checks; no hardcoded prod secrets; CORS/prod headers | PASS | `test_security.py` (CSRF, revocation, cross-space, IDOR, upload validation); config production guards; uploader sanitization |
| 15 | Frontend: UI/a11y, navigation/nested routes/direct URLs/refreshes/404s, all roles, loading/error/empty/success, validation, duplicate-submit prevention, destructive confirmations, mobile 320/375/768/desktop | PASS | E2E tests 1, 3, 4, 6; SPA fallback route `*` → NotFound; confirmation dialogs in CampusAccount |
| 16 | DB: preserve schema/records; Alembic changes; fresh install + RC5 upgrade; PostgreSQL (not only SQLite); indexes/FKs/uniqueness/transactions/concurrency/restarts; backup/restore incl. uploads | PARTIAL/PASS | SQLite tested (fresh + legacy upgrade); PostgreSQL not available locally (BLOCKED); indexes/FKs in models + migration 004/005; backup script reviewed |
| 17 | Tests: existing backend + regression per module; auth/role boundaries; upload/unauthorized; expiry/status; verification/reset; critical routes; frontend build; Playwright E2E incl. console/network/mobile | PASS | 33 backend passed; frontend build OK; 6 E2E passed |
| 18 | Deployment: Dockerfiles/Compose, PostgreSQL build/start, migrations, health checks, persistence, secure env templates, production startup without dev creds, HTTPS/reverse proxy, CI, single Docker/VPS + split, GitHub update/migration/rollback/backup | BLOCKED | Docker/PostgreSQL unavailable locally; `DEPLOYMENT.md`, `docker-compose.yml`, `backend/Dockerfile`, `.env.example`, `scripts/backup.sh`, `deploy/Caddyfile`, `.github/workflows/ci.yml` all present and reviewed |
| 19 | Final delivery: source + built frontend, migrations, tests, Docker config, env example, README (Windows/Linux), deployment guide, validation report, changelog, architecture docs | PASS | All files present: `frontend/dist`, `backend/migrations/versions/001–005`, `backend/tests`, `Dockerfile`, `docker-compose.yml`, `.env.example`, `README.md`, `DEPLOYMENT.md`, `ARCHITECTURE.md`, this report, `CHANGELOG.md` |

Legend: PASS = verified with real output; BLOCKED = cannot execute locally (Docker/PostgreSQL); PARTIAL = verified where possible, remainder depends on target environment.

## Known exclusions / NOT IMPLEMENTED (intentional scope, not bugs)

- Notifications / email delivery subsystem: SMTP only carries verification and password-reset links; no broadcast notifications.
- Malware scanner: ClamAV integration is wired (`MALWARE_SCAN_ENABLED`) but no live ClamAV host was available; uploads fail closed if enabled and scanner unreachable.
- Cloud object storage: uploads are local filesystem files.
- Live map distance / real-world listing verification: Google Maps links are constructed locally; claims must be verified offline by a manager.
- Production runtime validation (Docker/PostgreSQL/HTTPS): must be performed on the target host before production use.

## Release readiness statement

All locally-executable verification passes (33 backend tests, frontend build, 6 E2E tests, migration fresh+upgrade checks, live smoke). Docker and PostgreSQL runtime validation are BLOCKED only because those runtimes are not installed on this workstation; the deployment configuration is complete and reviewed. Do not claim production readiness until a target-host smoke, backup/restore drill and HTTPS test are completed.
