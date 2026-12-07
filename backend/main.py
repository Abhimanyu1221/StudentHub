import os
import re
from pathlib import Path

from fastapi import Depends, FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.trustedhost import TrustedHostMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy.orm import Session

from backend.config import settings
from backend.database import engine, get_db
from backend.models import Notice, Space, get_utc_now
from backend.routers import (
    admin_router, auth_router, campus_router, manager_router,
    public_router, request_router, upload_router,
)
from backend.seed import seed_database

# Ensure the upload directory exists before any request is served.
os.makedirs(settings.UPLOAD_DIR, exist_ok=True)

# Development convenience: keep the SQLite schema in step with Alembic.
if settings.ENVIRONMENT != "production":
    from alembic import command
    from alembic.config import Config
    command.upgrade(Config("alembic.ini"), "head")

# Demo data is idempotent and only enabled explicitly outside production.
if settings.DEMO_SEED:
    seed_database()
    from backend.campus_seed import seed_campus
    seed_campus()

app = FastAPI(
    title=settings.PROJECT_NAME,
    description="StudentHub campus notice board and student services API",
    version="1.1.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.CORS_ORIGINS,
    allow_credentials=settings.CORS_ALLOW_CREDENTIALS,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type", "X-CSRF-Token", "X-StudentHub-Client"],
)

if settings.ENVIRONMENT == "production":
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=settings.TRUSTED_HOSTS)


@app.get("/static/uploads/{filename}")
def public_attachment(filename: str, db: Session = Depends(get_db)):
    """Serve only published notice attachments (drafts stay private)."""
    if not re.fullmatch(r"[a-f0-9]{32}\.(pdf|jpg|jpeg|png)", filename):
        raise HTTPException(404, "File not found")
    notice = (
        db.query(Notice)
        .join(Space)
        .filter(
            Notice.attachment_url == f"/static/uploads/{filename}",
            Notice.is_hidden == False,
            Notice.is_draft == False,
            Space.is_active == True,
            (Notice.expires_at == None) | (Notice.expires_at > get_utc_now()),
        )
        .first()
    )
    path = Path(settings.UPLOAD_DIR) / filename
    if not notice or not path.is_file():
        raise HTTPException(404, "File not found")
    return FileResponse(
        path,
        filename=filename,
        content_disposition_type="inline",
        headers={
            "X-Content-Type-Options": "nosniff",
            "Content-Security-Policy": "sandbox",
            "Cache-Control": "private, max-age=300",
        },
    )


@app.middleware("http")
async def security_headers(request, call_next):
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
    response.headers["Content-Security-Policy"] = (
        "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
        "img-src 'self' data: blob: https:; font-src 'self' data:; "
        "connect-src 'self'; frame-src 'self'; object-src 'none'; base-uri 'self'; "
        "form-action 'self'; frame-ancestors 'none'"
    )
    if settings.ENVIRONMENT == "production":
        response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
    return response


app.include_router(auth_router.router)
app.include_router(public_router.router)
app.include_router(manager_router.router)
app.include_router(admin_router.router)
app.include_router(upload_router.router)
app.include_router(request_router.router)
app.include_router(campus_router.router)


@app.get("/health", tags=["System"])
def health_check():
    from sqlalchemy import text

    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
    except Exception:
        raise HTTPException(503, "Database unavailable")
    return {"status": "healthy", "service": settings.PROJECT_NAME, "version": "1.1.0"}


# Serve the built single-page frontend when present.
frontend_dist = os.path.join(os.path.dirname(os.path.dirname(__file__)), "frontend", "dist")
if os.path.exists(frontend_dist):
    assets_dir = os.path.join(frontend_dist, "assets")
    if os.path.exists(assets_dir):
        app.mount("/assets", StaticFiles(directory=assets_dir), name="assets")

    @app.get("/{full_path:path}", include_in_schema=False)
    async def serve_spa(full_path: str):
        if full_path.startswith("api") or full_path.startswith("static") or full_path in ("docs", "redoc", "openapi.json"):
            raise HTTPException(status_code=404, detail="Not Found")

        file_path = os.path.join(frontend_dist, full_path)
        if os.path.commonpath([os.path.realpath(frontend_dist), os.path.realpath(file_path)]) != os.path.realpath(frontend_dist):
            raise HTTPException(404, "Not Found")
        if os.path.isfile(file_path):
            return FileResponse(file_path)
        return FileResponse(os.path.join(frontend_dist, "index.html"))
