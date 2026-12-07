# StudentHub Architecture

StudentHub — Fergusson College (Autonomous), Pune.
Release: RC6.

## Overview

StudentHub is a campus notice board and student services portal. It consists of:

- **Backend**: FastAPI + SQLAlchemy + SQLite (dev) / PostgreSQL (prod), Alembic migrations, JWT session management, CSRF protection, file upload validation/sanitization, optional SMTP, optional ClamAV malware scan.
- **Frontend**: React 18 + Vite, React Router, lucide-react icons, date-fns. Served as static files by the backend in production.
- **Database**: relational schema with spaces, users (roles), notices, campus listings (8 modules), campus files, requests, saves, audit events, auth tokens.

## Security model

### Roles
- `SUPER_ADMIN` — full platform access, all spaces, student lifecycle, exports, demo refresh.
- `SPACE_MANAGER` — scoped to their assigned space: notice CRUD/draft/publish/archive, campus listing moderation, claims/contact/request resolution.
- `STUDENT` — own submissions, drafts/publish, saved listings, claims/requests, profile, password recovery.

### Authorization
- Every mutating campus endpoint checks ownership or `owns_space(user, space_id)`.
- Cross-space moderation is rejected (403).
- Private contact details are stripped from public search and public listing payloads; only owners/managers/admins can access private attachments.
- Unpublished (draft/pending) listings return 404 publicly.

### Session & auth
- Browser login sets HttpOnly, SameSite=Strict JWT + CSRF cookie (`X-CSRF-Token` header required for state-changing browser requests).
- `session_version` increments on logout, password change, suspension — revoking existing bearer/session tokens.
- `AuthToken` stores SHA-256 hashes of single-use, expiring email-verify and password-reset tokens; consumption uses a row lock (`SELECT ... FOR UPDATE`).
- Passwords are bcrypt-hashed (passlib), 12–72 bytes.

### Input validation
- Uploads: extension whitelist (PDF/PNG/JPG/JPEG), magic-byte signature check, PIL decode + re-encode (metadata stripped), pixel bound, 10 MB max, optional ClamAV INSTREAM (fail closed).
- Dates/deadlines/URLs/numerics validated; event end > start, registration deadline <= event date, future job/academic deadlines, HTTPS-only URLs, enum choices enforced.
- CSRF token on all mutating browser requests; rate limits on login, registration, reset, uploads, submissions.

### Data protection
- `sha256` stored per file; `demo` flag marks fictional records; refresh deletes only `demo=True` rows and their files/requests/saves.
- Audit events record actor, action, target, detail for mutations and logins.
- No secrets or message bodies in logs.

## Data model (key tables)

- `users` — id, username, password_hash, role, space_id, full_name, email, is_active, email_verified, session_version, must_change_password
- `spaces` — id, name, description, college, type, is_active, is_verified, cover_image, coordinator, join_url
- `notices` — id, space_id, author_id, title, description, category, is_important, attachment_url, expires_at, is_hidden, is_draft, is_demo
- `campus_listings` — id, space_id, owner_id, kind (8 modules), title, description, details (JSON), files (JSON), moderation, status, reason, expires_at, demo
- `campus_files` — name, owner_id, size, original_name, content_type, sha256, created_at
- `campus_requests` — id, listing_id, user_id, kind (claim/report/contact), message, status, claimant_*, proof, identity_verified, resolution_note, reviewed_by, reviewed_at, created_at
- `campus_saves` / `notice_saves` — user x listing/notice bookmarks
- `auth_tokens` — user_id, kind, token_hash, expires_at, used_at
- `audit_events` — actor_id, action, target, detail, created_at
- `space_requests` — id, name, description, email, kind, status, created_at

## Eight campus modules

| Module | Kind | Files | Statuses | Notes |
|---|---|---|---|---|
| Lost & Found | `lost` | image | Lost, Found, Claimed, Returned | identity-verified claims, strict transitions |
| Accommodation | `housing` | image | Available, Occupied | rent/deposit/address/maps/facilities, private contact |
| Events | `events` | optional | Scheduled, Cancelled, Completed | dates/venue/poster/registration/fee/calendar |
| Jobs | `jobs` | optional | Open, Closed | qualifications/skills/company/deadline/salary/work mode/employer verify/report |
| Study materials | `materials` | document | Available, Archived | PDF preview/download, semester/subject filters, moderation |
| Academics | `academic` | optional | Active, Archived | exam timetable/assignment/practical/notices, expired mgmt |
| Buy & Sell | `market` | image | Available, Sold | categories/images/price/negotiability/condition/moderation |
| Communities | `community` | image | Active, Inactive | cover/verified/coordinator/announcements/calendar/join links/space requests |

## Deployment topology

- Single-server Docker Compose (baseline): PostgreSQL + backend (serves built frontend) on one host, named volumes for DB + uploads, Caddy HTTPS reverse proxy.
- Split deployment: separate PostgreSQL host, backend host, static frontend host.
- CI: GitHub Actions (Python tests + Node build).

## Release notes

- Backend: 33 tests pass (including regression and migration tests).
- Frontend: production build verified.
- E2E (Playwright Chromium): 6 tests pass (pages, search, draft/publish/approve, claim, recovery, mobile overflow).
- Docker / live PostgreSQL: not executable in the validation environment (BLOCKED locally; config reviewed).
