# StudentHub Deployment Guide

StudentHub — Fergusson College (Autonomous), Pune.
Release: RC6 (deployment-ready remediation of RC5).

This guide covers:
1. Single-server Docker / VPS deployment (recommended baseline)
2. Split deployment (backend API + frontend + PostgreSQL on separate hosts)
3. Migrations, health checks, persistence, backups and restore
4. HTTPS / reverse proxy (Caddy example included)
5. CI and update / rollback procedure

---

## 1. Prerequisites

- Docker + Docker Compose (single-server), or
- Python 3.11+ and Node 22+ (manual/source deployment), or
- A PostgreSQL 15+ server (split deployment)

Verify locally before relying on any step:

```bash
docker --version
docker compose version
python --version   # 3.11+
node --version     # 22+
```

> In this release's validation environment Docker and a live PostgreSQL server
> were unavailable, so Docker-based steps below are configuration-verified but
> not runtime-executed here. They are marked accordingly.

---

## 2. Configuration (`.env`)

Copy the template and fill every value. Never commit `.env`.

```bash
cp .env.example .env
```

`.env.example`:

```ini
# Local defaults: omit this file to use SQLite and generated dev secret.
# For Docker, fill in all five values below and copy to .env.
POSTGRES_USER=studenthub
POSTGRES_DB=studenthub
POSTGRES_PASSWORD=
DATABASE_URL=
JWT_SECRET=
```

Generate a strong secret:

```bash
python -c "import secrets; print(secrets.token_urlsafe(48))"
```

For SMTP (verification / password recovery), add:

```ini
SMTP_HOST=smtp.college.example
SMTP_PORT=587
SMTP_STARTTLS=true
SMTP_SSL=false
SMTP_USERNAME=
SMTP_PASSWORD=
SMTP_FROM=noreply@college.example
APP_BASE_URL=https://studenthub.college.example
```

When `SMTP_HOST` is empty, registration and password recovery still work but
report `email_status: "not_configured"` honestly — no email is pretended to be sent.

Production flags:
- `ENVIRONMENT=production` (enables Secure/SameSite cookies, HSTS, CSP)
- `DEMO_SEED=false` in production (never seed demo accounts on a live service)
- `REQUIRE_EMAIL_VERIFICATION=true` (registration creates inactive accounts pending admin activation)
- `MALWARE_SCAN_ENABLED=true` + `CLAMAV_HOST`/`CLAMAV_PORT` to fail closed on uploads (scanner must be reachable)

---

## 3. Option A — Single-server Docker / VPS (baseline)

This is the intended deployment: one host runs PostgreSQL + backend + built
frontend, with persistent named volumes for the database and uploads.

### 3.1 Files involved

- `docker-compose.yml` — PostgreSQL + backend services, named volumes
- `backend/Dockerfile` — multistage: builds Vite frontend, installs Python deps,
  runs `alembic upgrade head`, then uvicorn as a non-root user
- `deploy/Caddyfile` — HTTPS reverse proxy template
- `scripts/backup.sh` — database + uploads backup with checksums

### 3.2 Start

```bash
# 1. Fill .env (see section 2)
# 2. Build and start
docker compose up --build -d

# 3. Run migrations inside the backend container (Dockerfile also does this on start)
docker compose exec backend python -m alembic upgrade head

# 4. Create the first administrator interactively
docker compose exec backend python -m backend.bootstrap

# 5. Verify
curl -fsS http://127.0.0.1:8000/health   # {"status":"healthy",...}
```

The backend binds to `127.0.0.1:8000` only. Expose it through the reverse proxy
(Caddy) with TLS; do not expose port 8000 directly to the internet.

### 3.3 Reverse proxy / HTTPS (Caddy)

```caddy
{$DOMAIN} {
    encode gzip
    reverse_proxy 127.0.0.1:8000
}
```

Replace `{$DOMAIN}` with a real domain and point DNS at the host. Caddy manages
TLS certificates automatically. Add an edge request-body limit and rate limiter
ahead of Caddy for production traffic.

### 3.4 Backups

```bash
bash scripts/backup.sh
# produces backups/<timestamp>/ with database.dump, uploads.tar.gz, SHA256SUMS
```

Back up both the PostgreSQL volume and the uploads volume. Test restore before
production. Never run `docker compose down -v` on live data (it destroys the
database volume).

---

## 4. Option B — Split deployment

Separate hosts for PostgreSQL, the FastAPI backend, and the built frontend.

### 4.1 PostgreSQL host

Provision PostgreSQL 15+, create the `studenthub` database and user, and allow
connections from the backend host only (firewall / `pg_hba.conf`).

### 4.2 Backend host

```bash
python -m venv .venv
# Linux/macOS: source .venv/bin/activate
# Windows: .venv\Scripts\activate
pip install -r backend/requirements.txt
export DATABASE_URL="postgresql://studenthub:PASSWORD@dbhost:5432/studenthub"
export JWT_SECRET="<strong secret>"
export ENVIRONMENT=production
export DEMO_SEED=false
python -m alembic upgrade head
python -m backend.bootstrap
python run.py   # or serve with gunicorn/uvicorn behind a reverse proxy
```

### 4.3 Frontend host

```bash
cd frontend
npm ci
API_PROXY_TARGET=https://api.studenthub.example npm run build
# Serve dist/ with nginx or any static host, proxying /api to the backend.
```

### 4.4 Reverse proxy

Frontend static host proxies `/api` (and `/static`) to the backend. Backend
serves `frontend/dist` for SPA routes; all other paths return the fallback
`NotFound` page.

---

## 5. Migrations

Alembic manages schema changes. Revisions:

- `001` — initial schema + legacy user columns
- `002` — campus listings, files, requests, saves; `STUDENT` role
- `003` — notice saves
- `004` — account tokens, attachment ownership, claim/community metadata, `demo` flag
- `005` — legacy column reconciliation (safe on fresh and RC5 databases)

Run before production startup:

```bash
python -m alembic upgrade head
```

Docker image runs this automatically (`CMD ["sh","-c","alembic upgrade head && ..."]`).
Avoid concurrent migration processes. Downgrades are disabled (destructive);
restore from a verified backup instead.

### Fresh install vs RC5 upgrade

Tests cover both:
- `backend/tests/test_migrations.py::test_fresh_install_and_repeat_upgrade` —
  SQLite fresh install, repeat upgrade, asserts all expected tables/columns and
  revision `005`.
- `backend/tests/test_migrations.py::test_legacy_rc5_database_upgrades_without_losing_records` —
  an RC5-shaped database upgrades to `005` while preserving existing rows and
  gaining new columns/tables.

---

## 6. Updates, rollback and backup-restore

### Update

```bash
docker compose pull            # or rebuild from source
docker compose up --build -d
docker compose exec backend python -m alembic upgrade head
curl -fsS http://127.0.0.1:8000/health
```

### Rollback

Rollback means restoring the previous database + uploads backup and redeploying
the previous image/commit:

```bash
# stop current
docker compose down            # do NOT use -v
# restore database.dump into postgres_data volume and uploads.tar.gz into uploads
# redeploy previous image/tag
docker compose up --build -d
```

Always back up before upgrading. Verify backup integrity (`sha256sum -c`).

### Restore drill

1. Take a backup (`scripts/backup.sh`).
2. Restore `database.dump` and `uploads.tar.gz` to a staging host.
3. Run migrations and health check.
4. Confirm login, listings, uploads and exports work.

Document the drill result before admitting real students.

---

## 7. CI

`.github/workflows/ci.yml` runs on push/pull_request:
- setup Python 3.11, install backend requirements, run `pytest`
- setup Node 22, `npm ci` + `npm run build` in `frontend`

Add Docker build and a PostgreSQL service container to CI before declaring the
image build verified.

---

## 8. Security checklist (production)

- [ ] `ENVIRONMENT=production`, `DEMO_SEED=false`
- [ ] Unique `JWT_SECRET` (not the example value)
- [ ] Strong `POSTGRES_PASSWORD`, not committed
- [ ] HTTPS reverse proxy with valid certificate (Caddy example provided)
- [ ] Backend port 8000 bound to loopback only (`127.0.0.1:8000`)
- [ ] SMTP credentials only if email verification/recovery is required
- [ ] `MALWARE_SCAN_ENABLED` + reachable ClamAV host if uploads must be scanned
- [ ] Backups scheduled and restore drill completed
- [ ] No hardcoded production secrets in source
- [ ] First administrator created interactively via `backend.bootstrap`
- [ ] Demo accounts never exposed publicly

---

## 9. What is NOT included (intentional scope)

- No notifications or email delivery subsystem (SMTP only for verification / recovery links)
- No live map distance service, antivirus scanner, or real-world listing verification
- No cloud object storage; uploads are local files
- Docker and PostgreSQL runtime validation require the target environment
