"""Regression tests for the RC5 defects fixed in this release.

These tests exercise the security-relevant behaviours directly: private
contact leakage, draft visibility, claims, status transitions, validation,
mail token single-use, uploads, role boundaries and safe demo refresh.
"""
import re
import socket
import threading
from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient

from backend.auth import get_password_hash
from backend.campus_seed import demo_png
from backend.config import settings
from backend.database import SessionLocal
from backend.main import app
from backend.models import CampusFile, CampusListing, Notice, User, UserRole, get_utc_now
from backend.routers.auth_router import attempts

TOKEN_RE = re.compile(r"token=([A-Za-z0-9_\-]+)")


def email_tokens(message):
    """Decode a captured MIME message (quoted-printable) and return action tokens."""
    import email
    from email import policy

    parsed = email.message_from_string(message, policy=policy.default)
    body = parsed.get_body(preferencelist=("plain",))
    text = body.get_content() if body is not None else message
    return TOKEN_RE.findall(text)


def login(client, username, password=None):
    attempts.clear()
    response = client.post("/api/auth/login", json={"username": username, "password": password or "StudentPassword123!"})
    assert response.status_code == 200, response.text
    return {"Authorization": "Bearer " + response.json()["access_token"]}


def make_user(username, password="StudentPassword123!", verified=True):
    with SessionLocal() as db:
        user = User(
            username=username,
            password_hash=get_password_hash(password),
            role=UserRole.STUDENT,
            full_name=username.replace("_", " ").title(),
            email=f"{username}@example.invalid",
            is_active=True,
            email_verified=verified,
        )
        db.add(user)
        db.commit()
        return user.id


def upload_image(client, headers, color=(30, 60, 90)):
    response = client.post(
        "/api/campus/files",
        files={"file": ("item.png", demo_png(color))},
        headers=headers,
    )
    assert response.status_code == 200, response.text
    return response.json()["name"]


def space_for(client, kind):
    return client.get(f"/api/campus/spaces/{kind}").json()[0]["id"]


def create_listing(client, headers, kind, title, details, files, status, space_id=None):
    return client.post(
        "/api/campus/listings",
        json={
            "kind": kind,
            "space_id": space_id or space_for(client, kind),
            "title": title,
            "description": "Regression test listing created by the automated suite.",
            "details": details,
            "files": files,
            "status": status,
        },
        headers=headers,
    )


# ---------------------------------------------------------------------------
# Private contact, unified search and files
# ---------------------------------------------------------------------------

def test_private_contact_is_never_searchable_or_public():
    with TestClient(app) as client:
        student = login(client, "demo_student", "DemoStudent123!")
        admin = login(client, "admin", "admin123")
        name = upload_image(client, student)
        secret = "secret-contact-7f3a@example.invalid"
        response = create_listing(
            client, student, "lost", "Umbrella with private contact",
            {"item_category": "Other", "location": "Library", "date": "2026-12-01", "contact": secret},
            [name], "Found",
        )
        assert response.status_code == 201, response.text
        listing_id = response.json()["id"]
        assert client.patch(f"/api/campus/review/{listing_id}", json={"decision": "approved"}, headers=admin).status_code == 200

        assert client.get("/api/campus/listings", params={"q": secret}).json()["total"] == 0
        assert client.get("/api/search", params={"q": secret}).json()["listings"] == []
        assert client.get(f"/api/campus/listings/{listing_id}").json()["details"].get("contact") is None
        assert client.get("/api/campus/listings", params={"kind": "lost", "field": "contact", "value": secret}).status_code == 400
        # Public attachment works only while the listing is published.
        assert client.get(f"/api/campus/files/{name}").status_code == 200


def test_unified_search_returns_notices_and_listings():
    with TestClient(app) as client:
        payload = client.get("/api/search", params={"q": "demo", "limit": 50}).json()
        assert payload["notices"], payload
        assert payload["listings"], payload
        assert payload["total"] == len(payload["notices"]) + len(payload["listings"])


# ---------------------------------------------------------------------------
# Drafts, publication and expiry
# ---------------------------------------------------------------------------

def test_draft_is_private_until_published_and_approved():
    with TestClient(app) as client:
        student = login(client, "demo_student", "DemoStudent123!")
        admin = login(client, "admin", "admin123")
        manager = login(client, "cse_manager", "manager123")
        name = upload_image(client, student, (80, 20, 40))
        response = client.post(
            "/api/campus/listings",
            json={
                "kind": "lost", "space_id": space_for(client, "lost"),
                "title": "Draft laptop sleeve", "description": "Still writing this draft.",
                "details": {"item_category": "Other", "location": "Gate 1", "date": "2026-12-02"},
                "files": [name], "status": "Found", "draft": True,
            },
            headers=student,
        )
        assert response.status_code == 201, response.text
        listing_id = response.json()["id"]
        assert response.json()["moderation"] == "draft"
        assert client.get(f"/api/campus/listings/{listing_id}").status_code == 404
        assert client.get(f"/api/campus/files/{name}").status_code == 404
        assert client.get("/api/campus/mine", params={"fields": "draft"}, headers=student).json()[0]["id"] == listing_id

        # A draft with the same space cannot be published by another manager.
        assert client.patch(f"/api/campus/listings/{listing_id}/publish", headers=manager).status_code == 403
        assert client.patch(f"/api/campus/listings/{listing_id}/publish", headers=student).status_code == 200
        assert client.get(f"/api/campus/listings/{listing_id}").status_code == 404  # pending moderation
        assert client.patch(f"/api/campus/review/{listing_id}", json={"decision": "approved"}, headers=admin).status_code == 200
        assert client.get(f"/api/campus/listings/{listing_id}").status_code == 200
        assert client.get(f"/api/campus/files/{name}").status_code == 200


def test_expired_listing_requires_renewal_before_publishing():
    with TestClient(app) as client:
        student = login(client, "demo_student", "DemoStudent123!")
        admin = login(client, "admin", "admin123")
        name = upload_image(client, student, (10, 90, 40))
        response = create_listing(
            client, student, "market", "Expired calculator",
            {"price": "450", "condition": "Used", "item_category": "Electronics", "negotiable": "Yes"},
            [name], "Available",
        )
        listing_id = response.json()["id"]
        with SessionLocal() as db:
            row = db.get(CampusListing, listing_id)
            row.moderation = "draft"
            row.expires_at = get_utc_now() - timedelta(days=3)
            db.commit()

        assert client.patch(f"/api/campus/listings/{listing_id}/publish", headers=student).status_code == 400
        past = (get_utc_now() - timedelta(days=1)).isoformat()
        assert client.patch(f"/api/campus/listings/{listing_id}/renew", json={"expires_at": past}, headers=student).status_code == 422
        future = (get_utc_now() + timedelta(days=20)).isoformat()
        assert client.patch(f"/api/campus/listings/{listing_id}/renew", json={"expires_at": future}, headers=student).status_code == 200
        assert client.patch(f"/api/campus/listings/{listing_id}/publish", headers=student).status_code == 200
        assert client.patch(f"/api/campus/review/{listing_id}", json={"decision": "approved"}, headers=admin).status_code == 200
        assert client.get(f"/api/campus/listings/{listing_id}").status_code == 200


# ---------------------------------------------------------------------------
# Claims
# ---------------------------------------------------------------------------

def test_claim_requires_identity_and_rejects_competing_claims():
    with TestClient(app) as client:
        make_user("claimant_one")
        make_user("claimant_two")
        claimant_one = login(client, "claimant_one")
        claimant_two = login(client, "claimant_two")
        admin = login(client, "admin", "admin123")
        name = upload_image(client, claimant_one, (40, 40, 100))
        found = create_listing(
            client, claimant_one, "lost", "Found headphones with mark",
            {"item_category": "Electronics", "location": "CS lab", "date": "2026-12-03"},
            [name], "Found",
        )
        listing_id = found.json()["id"]
        assert client.patch(f"/api/campus/review/{listing_id}", json={"decision": "approved"}, headers=admin).status_code == 200

        incomplete = {"kind": "claim", "message": "It is mine, I lost it yesterday."}
        assert client.post(f"/api/campus/listings/{listing_id}/requests", json=incomplete, headers=claimant_two).status_code == 400

        claim = {
            "kind": "claim", "message": "It is mine, I lost it yesterday.",
            "claimant_name": "Claimant Two", "claimant_roll_no": "FC-002",
            "claimant_email": "claimant_two@example.invalid",
            "proof": "There is a blue sticker under the left ear cup.",
        }
        assert client.post(f"/api/campus/listings/{listing_id}/requests", json=claim, headers=claimant_two).status_code == 200
        # Another claimant cannot see the first claimant's private identity fields.
        other_requests = client.get("/api/campus/requests", headers=claimant_one).json()
        assert all(item["claimant_name"] is None for item in other_requests)

        request_row = next(item for item in client.get("/api/campus/requests", headers=admin).json() if item["listing_id"] == listing_id)
        assert client.patch(f"/api/campus/requests/{request_row['id']}", json={"decision": "approved"}, headers=admin).status_code == 400
        assert client.patch(
            f"/api/campus/requests/{request_row['id']}",
            json={"decision": "approved", "identity_verified": True, "resolution_note": "ID checked"},
            headers=admin,
        ).status_code == 200
        assert client.get(f"/api/campus/listings/{listing_id}").json()["status"] == "Claimed"
        assert client.post(f"/api/campus/listings/{listing_id}/requests", json=claim, headers=claimant_two).status_code == 400


# ---------------------------------------------------------------------------
# Status transitions and authorisation
# ---------------------------------------------------------------------------

def test_status_transitions_and_cross_space_authorisation():
    with TestClient(app) as client:
        cse = login(client, "security_desk", "manager123")
        admin = login(client, "admin", "admin123")
        name = upload_image(client, cse)
        created = client.post(
            "/api/campus/listings",
            json={
                "kind": "lost", "space_id": space_for(client, "lost"),
                "title": "Transition test item", "description": "Status transition fixture.",
                "details": {"item_category": "Other", "location": "Gate", "date": "2026-12-04"},
                "files": [name], "status": "Lost",
            },
            headers=cse,
        )
        assert created.status_code == 201, created.text
        listing_id = created.json()["id"]
        assert client.patch(f"/api/campus/listings/{listing_id}/status", json={"status": "Returned"}, headers=cse).status_code == 400
        assert client.patch(f"/api/campus/listings/{listing_id}/status", json={"status": "Found"}, headers=cse).status_code == 200
        # The lost-and-found manager cannot moderate a CSE-space listing.
        cse_manager = login(client, "cse_manager", "manager123")
        assert client.patch(f"/api/campus/review/{listing_id}", json={"decision": "approved"}, headers=cse_manager).status_code == 403
        assert client.patch(f"/api/campus/review/{listing_id}", json={"decision": "approved"}, headers=admin).status_code == 200

        student = login(client, "demo_student", "DemoStudent123!")
        assert client.patch(f"/api/campus/listings/{listing_id}/status", json={"status": "Claimed"}, headers=student).status_code == 403
        assert client.get("/api/campus/review", headers=student).status_code == 403


def test_student_cannot_edit_or_view_another_students_private_file():
    with TestClient(app) as client:
        make_user("owner_student")
        make_user("intruder_student")
        owner = login(client, "owner_student")
        intruder = login(client, "intruder_student")
        name = upload_image(client, owner, (120, 30, 30))
        created = create_listing(
            client, owner, "market", "Owner-only listing",
            {"price": "100", "condition": "Used", "item_category": "Books", "negotiable": "No"},
            [name], "Available",
        )
        listing_id = created.json()["id"]
        payload = {
            "kind": "market", "space_id": space_for(client, "market"),
            "title": "Hijacked listing", "description": "Attempted hijack.",
            "details": {"price": "1", "condition": "Used", "item_category": "Books", "negotiable": "No"},
            "files": [name], "status": "Available",
        }
        assert client.put(f"/api/campus/listings/{listing_id}", json=payload, headers=intruder).status_code == 403
        assert client.get(f"/api/campus/private-files/{name}", headers=intruder).status_code == 403
        assert client.get(f"/api/campus/private-files/{name}", headers=owner).status_code == 200


# ---------------------------------------------------------------------------
# Input validation
# ---------------------------------------------------------------------------

def test_date_url_numeric_and_choice_validation():
    with TestClient(app) as client:
        student = login(client, "demo_student", "DemoStudent123!")
        manager = login(client, "admin", "admin123")
        name = upload_image(client, student, (70, 70, 70))

        bad_rent = create_listing(
            client, student, "housing", "Negative rent",
            {"rent": "-5", "deposit": "1000", "address": "Pune", "housing_type": "PG", "occupancy": "Boys", "facilities": "Wi-Fi", "distance": "1"},
            [name], "Available",
        )
        assert bad_rent.status_code == 400

        bad_semester = create_listing(
            client, student, "materials", "Bad semester",
            {"department": "CS", "course": "MSc", "semester": "14", "subject": "DBMS", "material_type": "Notes"},
            [name], "Available",
        )
        assert bad_semester.status_code == 400

        bad_event = create_listing(
            client, manager, "events", "Backwards event",
            {"start": "2027-01-02T12:00", "end": "2027-01-02T10:00", "venue": "Hall", "deadline": "2027-01-01", "fee": "0", "organizer": "Club"},
            [], "Scheduled",
        )
        assert bad_event.status_code == 400

        late_deadline = create_listing(
            client, manager, "events", "Late registration",
            {"start": "2027-01-02T10:00", "end": "2027-01-02T12:00", "venue": "Hall", "deadline": "2027-01-03", "fee": "0", "organizer": "Club"},
            [], "Scheduled",
        )
        assert late_deadline.status_code == 400

        past_job = create_listing(
            client, manager, "jobs", "Past deadline job",
            {"company": "Demo", "qualifications": "Any", "skills": "Python", "salary": "1000", "deadline": "2020-01-01", "location": "Pune", "work_mode": "Remote", "job_type": "Internship", "apply_url": "https://example.com/apply"},
            [], "Open",
        )
        assert past_job.status_code == 400

        insecure_url = create_listing(
            client, manager, "jobs", "Insecure link job",
            {"company": "Demo", "qualifications": "Any", "skills": "Python", "salary": "1000", "deadline": "2027-01-01", "location": "Pune", "work_mode": "Remote", "job_type": "Internship", "apply_url": "http://example.com/apply"},
            [], "Open",
        )
        assert insecure_url.status_code == 400

        bad_choice = create_listing(
            client, student, "market", "Bad choice",
            {"price": "100", "condition": "Broken", "item_category": "Books", "negotiable": "Yes"},
            [name], "Available",
        )
        assert bad_choice.status_code == 400


# ---------------------------------------------------------------------------
# Upload validation
# ---------------------------------------------------------------------------

def test_upload_validation_and_quota_errors():
    with TestClient(app) as client:
        student = login(client, "demo_student", "DemoStudent123!")
        assert client.post("/api/campus/files", files={"file": ("evil.exe", b"MZ")}, headers=student).status_code == 400
        assert client.post("/api/campus/files", files={"file": ("fake.png", b"not really a png")}, headers=student).status_code == 400
        huge = b"\x89PNG\r\n\x1a\n" + b"0" * (settings.MAX_UPLOAD_BYTES + 10)
        assert client.post("/api/campus/files", files={"file": ("huge.png", huge)}, headers=student).status_code == 400
        active_pdf = b"%PDF-1.4\n1 0 obj\n<< /OpenAction /JavaScript >>\nendobj\n%%EOF"
        assert client.post("/api/campus/files", files={"file": ("active.pdf", active_pdf)}, headers=student).status_code == 400


# ---------------------------------------------------------------------------
# Local SMTP: verification and reset tokens
# ---------------------------------------------------------------------------

class CaptureSMTP(threading.Thread):
    """Tiny single-threaded SMTP server that records message bodies."""

    def __init__(self):
        super().__init__(daemon=True)
        self.messages = []
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.sock.bind(("127.0.0.1", 0))
        self.port = self.sock.getsockname()[1]
        self.sock.listen(5)

    def run(self):
        while True:
            try:
                conn, _ = self.sock.accept()
            except OSError:
                return
            with conn:
                conn.sendall(b"220 localhost StudentHub test SMTP\r\n")
                buffer = b""
                data_mode = False
                body = b""
                while True:
                    chunk = conn.recv(4096)
                    if not chunk:
                        break
                    buffer += chunk
                    while b"\r\n" in buffer:
                        line, buffer = buffer.split(b"\r\n", 1)
                        if data_mode:
                            if line == b".":
                                data_mode = False
                                self.messages.append(body.decode("utf-8", "replace"))
                                body = b""
                                conn.sendall(b"250 OK\r\n")
                            else:
                                body += line + b"\r\n"
                            continue
                        command = line.upper()
                        if command.startswith(b"EHLO") or command.startswith(b"HELO"):
                            conn.sendall(b"250-localhost\r\n250 OK\r\n")
                        elif command.startswith(b"MAIL FROM") or command.startswith(b"RCPT TO"):
                            conn.sendall(b"250 OK\r\n")
                        elif command.startswith(b"DATA"):
                            data_mode = True
                            conn.sendall(b"354 End data with <CR><LF>.<CR><LF>\r\n")
                        elif command.startswith(b"QUIT"):
                            conn.sendall(b"221 Bye\r\n")
                            break
                        else:
                            conn.sendall(b"250 OK\r\n")

    def close(self):
        try:
            self.sock.close()
        except OSError:
            pass


def test_email_verification_and_password_reset_with_local_smtp():
    server = CaptureSMTP()
    server.start()
    original = (settings.SMTP_HOST, settings.SMTP_PORT, settings.SMTP_STARTTLS, settings.SMTP_SSL, settings.SMTP_USERNAME)
    settings.SMTP_HOST = "127.0.0.1"
    settings.SMTP_PORT = server.port
    settings.SMTP_STARTTLS = False
    settings.SMTP_SSL = False
    settings.SMTP_USERNAME = ""
    try:
        with TestClient(app) as client:
            attempts.clear()
            payload = {
                "username": "smtp_student", "password": "SmtpPassword123!",
                "full_name": "SMTP Student", "email": "smtp_student@example.invalid",
            }
            response = client.post("/api/campus/register", json=payload)
            assert response.status_code == 201, response.text
            assert response.json()["email_status"] == "sent"
            deadline = datetime.now() + timedelta(seconds=5)
            while not server.messages and datetime.now() < deadline:
                threading.Event().wait(0.05)
            assert server.messages, "verification email was not captured"
            token = email_tokens(server.messages[-1])[-1]
            assert len(token) > 20
            assert client.post("/api/auth/login", json={k: payload[k] for k in ("username", "password")}).status_code == 403
            assert client.get("/api/auth/verify-email", params={"token": token}).status_code == 200
            assert client.get("/api/auth/verify-email", params={"token": token}).status_code == 400
            assert client.post("/api/auth/login", json={k: payload[k] for k in ("username", "password")}).status_code == 200

            before = len(server.messages)
            assert client.post("/api/auth/forgot-password", json={"username": payload["username"]}).json()["email_status"] == "sent"
            deadline = datetime.now() + timedelta(seconds=5)
            while len(server.messages) == before and datetime.now() < deadline:
                threading.Event().wait(0.05)
            reset_token = email_tokens(server.messages[-1])[-1]
            new_password = "NewSmtpPassword456!"
            assert client.post("/api/auth/reset-password", json={"token": reset_token, "new_password": new_password}).status_code == 200
            assert client.post("/api/auth/reset-password", json={"token": reset_token, "new_password": "AnotherPassword789!"}).status_code == 400
            assert client.post("/api/auth/login", json={"username": payload["username"], "password": payload["password"]}).status_code == 401
            assert client.post("/api/auth/login", json={"username": payload["username"], "password": new_password}).status_code == 200
    finally:
        settings.SMTP_HOST, settings.SMTP_PORT, settings.SMTP_STARTTLS, settings.SMTP_SSL, settings.SMTP_USERNAME = original
        server.close()


def test_missing_smtp_is_reported_honestly():
    original = settings.SMTP_HOST
    settings.SMTP_HOST = ""
    try:
        with TestClient(app) as client:
            attempts.clear()
            response = client.post("/api/campus/register", json={
                "username": "nosmtp_student", "password": "NoSmtpPassword123!",
                "full_name": "No SMTP Student", "email": "nosmtp_student@example.invalid",
            })
            assert response.status_code == 201
            assert response.json()["email_status"] == "not_configured"
            assert "not configured" in response.json()["message"].lower()
            forgot = client.post("/api/auth/forgot-password", json={"username": "nosmtp_student"})
            assert forgot.status_code == 200
            assert forgot.json()["email_status"] == "not_configured"
    finally:
        settings.SMTP_HOST = original


# ---------------------------------------------------------------------------
# Account lifecycle, exports and demo safety
# ---------------------------------------------------------------------------

def test_suspension_revokes_session_and_exports_are_role_limited():
    with TestClient(app) as client:
        user_id = make_user("lifecycle_student")
        student = login(client, "lifecycle_student")
        assert client.get("/api/campus/profile", headers=student).status_code == 200
        admin = login(client, "admin", "admin123")
        assert client.patch(f"/api/campus/students/{user_id}", json={"active": False}, headers=admin).status_code == 200
        assert client.get("/api/campus/profile", headers=student).status_code == 401
        assert client.patch(f"/api/campus/students/{user_id}", json={"active": True}, headers=admin).status_code == 200

        # Suspension revoked the old session; sign in again before checking exports.
        student = login(client, "lifecycle_student")
        assert client.get("/api/campus/export", headers=student).status_code == 403
        assert client.get("/api/admin/export/notices", headers=student).status_code == 403
        export = client.get("/api/admin/export/notices", headers=admin)
        assert export.status_code == 200
        assert "text/csv" in export.headers["content-type"]
        assert "attachment" in export.headers["content-disposition"]


def test_demo_refresh_never_deletes_real_records():
    with TestClient(app) as client:
        student = login(client, "demo_student", "DemoStudent123!")
        admin = login(client, "admin", "admin123")
        name = upload_image(client, student, (15, 15, 90))
        created = create_listing(
            client, student, "market", "Real record that must survive refresh",
            {"price": "999", "condition": "Used", "item_category": "Books", "negotiable": "No"},
            [name], "Available",
        )
        real_id = created.json()["id"]
        refreshed = client.post("/api/campus/demo/refresh", headers=admin)
        assert refreshed.status_code == 200
        assert refreshed.json()["refreshed"] >= 32
        mine = client.get("/api/campus/mine", headers=student).json()
        assert any(row["id"] == real_id for row in mine)
        with SessionLocal() as db:
            assert db.get(CampusListing, real_id) is not None
        for kind in ("lost", "housing", "events", "jobs", "materials", "academic", "market", "community"):
            assert client.get("/api/campus/listings", params={"kind": kind}).json()["total"] >= 4


def test_manager_notice_drafts_are_not_public():
    with TestClient(app) as client:
        manager = login(client, "cse_manager", "manager123")
        created = client.post(
            "/api/manager/notices",
            json={"title": "Draft-only notice", "description": "Not public until published.", "category": "GENERAL", "is_draft": True},
            headers=manager,
        )
        assert created.status_code == 201, created.text
        notice_id = created.json()["id"]
        assert client.get(f"/api/notices/{notice_id}").status_code == 404
        assert client.get(f"/api/notices/search", params={"q": "Draft-only notice"}).json() == []
        assert client.get(f"/api/manager/notices/{notice_id}", headers=manager).status_code == 200
        assert client.patch(f"/api/manager/notices/{notice_id}/publish", headers=manager).status_code == 200
        assert client.get(f"/api/notices/{notice_id}").status_code == 200
        assert client.patch(f"/api/manager/notices/{notice_id}/draft", headers=manager).status_code == 200
        assert client.get(f"/api/notices/{notice_id}").status_code == 404
