# StudentHub RC6 Test Report

Validation date: 7 December 2026
Project: StudentHub — Fergusson College (Autonomous), Pune
Environment: Windows, Python 3.13.5, Node v24.11.1, npm 11.6.2

------------------------------------------------------------------------------
1. BACKEND TESTS
------------------------------------------------------------------------------

Command: `python -m pytest backend/tests -q`
Result: 33 passed, 0 failed, exit code 0
Duration: ~23 seconds

Test suites:
  backend/tests/test_api.py         Public API and notice board (8 tests)
  backend/tests/test_campus.py      Campus moderation, claims, accounts (7 tests)
  backend/tests/test_security.py    CSRF, revocation, IDOR, upload validation (3 tests)
  backend/tests/test_migrations.py  Fresh install + repeat upgrade, legacy RC5 upgrade (2 tests)
  backend/tests/test_rc6_regressions.py Regression tests for all RC5 defects fixed (13 tests)

All 33 tests passed. Warnings only (pytest-asyncio loop scope, jwt utcnow deprecation).

Coverage verified:
- Health check, public spaces, public space notices, public notice search
- Manager login and notice creation, cross-space authorization, super admin override
- Admin create notice and stats
- Demo categories and assets, student moderation and private upload
- Registration, activation, reset; SPA routes; claim and contact flow
- Account notice saves
- Fresh install and repeat Alembic upgrade; legacy RC5 database upgrade without data loss
- Private contact never searchable or public; unified search returns notices + listings
- Draft private until published and approved; expired listing requires renewal
- Claim requires identity and rejects competing claims
- Status transitions and cross-space authorisation
- Student cannot edit/view another student's private file
- Date, URL, numeric and choice validation
- Upload validation and quota errors
- Email verification and password reset with local SMTP capture
- Missing SMTP reported honestly
- Suspension revokes session; exports role-limited
- Demo refresh never deletes real records; manager notice drafts not public
- Browser session CSRF and revocation; requests and password rotation; bad upload

------------------------------------------------------------------------------
2. FRONTEND BUILD
------------------------------------------------------------------------------

Command: `npm run build` (in frontend/)
Result: SUCCESS, exit code 0
Vite v5.4.21, built in ~2.6 seconds
Output:
  dist/index.html                 0.50 kB (gzip: 0.33 kB)
  dist/assets/index-DkHUEWaV.css  22.84 kB (gzip: 5.48 kB)
  dist/assets/index-69HfbTbi.js   403.19 kB (gzip: 115.88 kB)
Modules transformed: 1851

------------------------------------------------------------------------------
3. BACKEND STARTUP AND DATABASE CONNECTIVITY
------------------------------------------------------------------------------

Command: `python run.py` then `curl http://127.0.0.1:8000/health`
Result: PASS
Response: {"status":"healthy","service":"StudentHub — Fergusson College
(Autonomous), Pune","version":"1.1.0"}

Database connectivity verified via SQLAlchemy `SELECT 1` in /health endpoint.

------------------------------------------------------------------------------
4. PLAYWRIGHT E2E TESTS
------------------------------------------------------------------------------

Command: `npx playwright test` (against live backend on port 8100)
Result: 6 passed, 0 failed, ~22.5 seconds

E2E tests:
  1. Public campus pages, direct URLs and 404 work without console errors — PASS
  2. Unified search returns both notices and campus services — PASS
  3. Student creates a draft, publishes it and a manager approves it — PASS
  4. Student submits identity-verified claim and manager approves it — PASS
  5. Recovery pages report honest behaviour without SMTP and reject missing tokens — PASS
  6. Navigation and forms do not overflow at 320/375/768/desktop widths — PASS

Browser: Chromium (headless), 1 worker
Viewport sizes tested: 320x900, 375x900, 768x900, 1280x900, plus 375x812 mobile

------------------------------------------------------------------------------
5. MIGRATION TESTS
------------------------------------------------------------------------------

Included in backend test suite (test_migrations.py):
  - test_fresh_install_and_repeat_upgrade: PASS
    Fresh SQLite database, alembic upgrade head, repeat upgrade (idempotent),
    asserts revision 005, all expected tables and columns present.
  - test_legacy_rc5_database_upgrades_without_losing_records: PASS
    Legacy RC5-shaped database upgraded to 005; existing rows preserved;
    new columns (is_draft, is_demo, detail, original_name, content_type,
    created_at) and tables (auth_tokens, notice_files) added.

------------------------------------------------------------------------------
6. CHECKS THAT COULD NOT BE PERFORMED
------------------------------------------------------------------------------

The following are BLOCKED because the required runtimes are not installed
on this workstation:

  - Docker runtime: `docker` command not found
    -> docker-compose.yml, backend/Dockerfile configuration reviewed but
       not executed.
  - Live PostgreSQL server: `psql` command not found
    -> PostgreSQL build/start, migrations against PostgreSQL not executed.
       Only SQLite tested locally.
  - CI pipeline (GitHub Actions): Not executed locally.
    -> .github/workflows/ci.yml reviewed but not run.
  - Playwright Chromium: Installed via `npx playwright install chromium`
    and E2E tests passed. Confirmed available.
  - SMTP live server: Not configured; local capture-SMTP test used in
    test_rc6_regressions.py to verify verification + reset flows.
  - ClamAV malware scanner: Not installed; MALWARE_SCAN_ENABLED defaults
    to false; upload path includes scan hook but scanner unreachable in
    test environment (fail-closed behavior documented but not exercised).

------------------------------------------------------------------------------
7. TEST SUMMARY
------------------------------------------------------------------------------

| Check                              | Result  | Evidence                                  |
|------------------------------------|---------|-------------------------------------------|
| Backend tests (33)                 | PASS    | 33 passed, exit 0                         |
| Frontend production build          | PASS    | vite build, 1851 modules, ~2.6s           |
| Backend startup /health            | PASS    | healthy JSON response                     |
| Playwright E2E (6 tests)           | PASS    | 6 passed, Chromium                        |
| Migration fresh install + upgrade  | PASS    | revision 005, all tables/columns present  |
| Migration legacy RC5 upgrade       | PASS    | data preserved, new columns added         |
| Docker / PostgreSQL runtime        | BLOCKED | Not installed locally; config reviewed    |
| CI pipeline execution              | BLOCKED | Not executed locally; workflow reviewed   |
| Live SMTP / ClamAV                 | BLOCKED | Not installed; honest fallback tested     |
