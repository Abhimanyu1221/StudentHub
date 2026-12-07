# StudentHub API Documentation

Base URL: http://127.0.0.1:8000
API prefix: /api
Authentication: HttpOnly session cookie (browser) or Bearer JWT (script clients)
CSRF: X-CSRF-Token header required for state-changing browser requests

------------------------------------------------------------------------------
AUTHENTICATION ENDPOINTS (/api/auth)
------------------------------------------------------------------------------

POST /api/auth/login
  Purpose: Authenticate user and establish session
  Auth: None
  Roles: Public
  Body: { username: string (1-50), password: string (1-72) }
  Response (browser): HttpOnly cookie studenthub_session + studenthub_csrf;
                      { access_token: null, token_type, role, username, space_id }
  Response (script): { access_token: <JWT>, token_type, role, username, space_id }
  Errors: 401 invalid credentials; 403 account suspended / email not verified;
          429 too many login attempts

GET /api/auth/me
  Purpose: Get current authenticated user profile
  Auth: Required (cookie or Bearer)
  Roles: All authenticated
  Response: User object { id, username, role, space_id, full_name, email,
          is_active, email_verified, must_change_password, created_at }
  Errors: 401 not authenticated; 403 email not verified / session revoked

POST /api/auth/logout
  Purpose: Revoke session and clear cookies
  Auth: Required
  Roles: All authenticated
  Response: { message: "Signed out" }
  Errors: 403 CSRF validation failed (browser)

POST /api/auth/change-password
  Purpose: Change password (increments session_version, revoking old sessions)
  Auth: Required
  Roles: All authenticated
  Body: { old_password: string, new_password: string (12-72 bytes) }
  Response: { message: "Password changed; sign in again" }
  Errors: 400 invalid current/new password; 403 must change temp password first

GET /api/auth/verify-email?token=<token>
  Purpose: Verify email via single-use expiring token
  Auth: None
  Roles: Public
  Query: token (string)
  Response: { message: "Email verified. You can now sign in." }
  Errors: 400 invalid/expired/already-used token

POST /api/auth/resend-verification
  Purpose: Resend email verification link
  Auth: None
  Roles: Public
  Body: { username: string (1-50) }
  Response: { message, email_status: sent/not_configured }
  Errors: None (generic response to prevent user enumeration)

POST /api/auth/forgot-password
  Purpose: Request password reset link
  Auth: None
  Roles: Public
  Body: { username: string (1-50) }
  Response: { message, email_status: sent/not_configured/failed }
  Errors: None (generic response to prevent user enumeration)
  Note: Returns not_configured honestly when SMTP_HOST is unset

POST /api/auth/reset-password
  Purpose: Reset password via single-use expiring token
  Auth: None
  Roles: Public
  Body: { token: string (10-200), new_password: string (12-72 bytes) }
  Response: { message: "Password reset. Sign in with the new password." }
  Errors: 400 invalid/expired token; 400 password length invalid

PATCH /api/auth/profile
  Purpose: Update user profile (full_name, email)
  Auth: Required
  Roles: All authenticated
  Body: { full_name: string (2-100), email?: string (max 254) }
  Response: User object
  Errors: 409 email already registered; 400 invalid email

------------------------------------------------------------------------------
PUBLIC ENDPOINTS (/api)
------------------------------------------------------------------------------

GET /api/spaces?type=<SpaceType>
  Purpose: List active spaces (notice boards)
  Auth: None
  Roles: Public
  Query: type (optional SpaceType enum)
  Response: Array of SpaceResponse { id, name, description, type, is_active,
          is_verified, cover_image, coordinator, join_url, manager info }

GET /api/spaces/{space_id}
  Purpose: Get single space detail
  Auth: None
  Roles: Public
  Path: space_id (integer)
  Response: SpaceResponse
  Errors: 404 space not found or inactive

GET /api/spaces/{space_id}/notices?category=&include_expired=&page=&limit=
  Purpose: List public notices for a space
  Auth: None
  Roles: Public
  Query: category (NoticeCategory), include_expired (bool), page (>=1), limit (1-100)
  Response: Array of NoticeResponse

GET /api/notices/search?q=&category=&space_id=&include_expired=&page=&limit=
  Purpose: Search public notices
  Auth: None
  Roles: Public
  Query: q (search string), category, space_id, include_expired, page, limit
  Response: Array of NoticeResponse

GET /api/notices/{notice_id}
  Purpose: Get single public notice
  Auth: None
  Roles: Public
  Path: notice_id (integer)
  Response: NoticeResponse
  Errors: 404 notice not found, draft, hidden, or inactive space

GET /api/search?q=&limit=&include_expired=
  Purpose: Unified search across notices and campus listings
  Auth: None
  Roles: Public
  Query: q (max 100), limit (1-50), include_expired (bool)
  Response: { query, notices: [...], listings: [...], total: int }
  Note: Private contact values are never searched or returned

GET /api/managers/directory
  Purpose: List all spaces with manager contact info
  Auth: None
  Roles: Public
  Response: Array of ManagerDirectoryItem

POST /api/space-requests
  Purpose: Submit a space/community request
  Auth: None
  Roles: Public
  Body: { name (3-100), description (10-3000), email (valid) }
  Response: { id, status: "pending" }
  Errors: 429 rate limited

GET /api/admin/space-requests
  Purpose: List all space requests (admin)
  Auth: Required (Super Admin)
  Roles: SUPER_ADMIN
  Response: Array of SpaceRequest

PUT /api/admin/space-requests/{request_id}
  Purpose: Approve or reject a space request
  Auth: Required (Super Admin)
  Roles: SUPER_ADMIN
  Path: request_id (integer)
  Body: { status: "approved" | "rejected" }
  Response: { status }
  Errors: 404 not found; 409 already reviewed

------------------------------------------------------------------------------
MANAGER ENDPOINTS (/api/manager)
------------------------------------------------------------------------------

GET /api/manager/me
  Purpose: Manager profile and space stats
  Auth: Required
  Roles: SPACE_MANAGER, SUPER_ADMIN
  Response: { user, space, stats: { total_notices, active_notices,
          expired_notices, draft_notices } }
  Errors: 400 manager not assigned to space

GET /api/manager/notices?draft=<bool>
  Purpose: List manager's space notices (optionally filter by draft)
  Auth: Required
  Roles: SPACE_MANAGER, SUPER_ADMIN
  Query: draft (optional boolean)
  Response: Array of NoticeResponse

GET /api/manager/notices/{notice_id}
  Purpose: Get single notice (manager)
  Auth: Required
  Roles: SPACE_MANAGER, SUPER_ADMIN
  Path: notice_id (integer)
  Response: NoticeResponse
  Errors: 404 not found; 403 wrong space

POST /api/manager/notices
  Purpose: Create notice (draft or publish)
  Auth: Required
  Roles: SPACE_MANAGER, SUPER_ADMIN
  Body: NoticeCreate { title, description, category, is_important,
          attachment_url, expires_at, space_id?, is_draft }
  Response: NoticeResponse, status 201
  Errors: 400 validation; 403 wrong space

PUT /api/manager/notices/{notice_id}
  Purpose: Update notice (draft/publish/archive)
  Auth: Required
  Roles: SPACE_MANAGER, SUPER_ADMIN
  Path: notice_id (integer)
  Body: NoticeUpdate (partial)
  Response: NoticeResponse
  Errors: 404 not found; 400 expiry must be in future; 403 attachment ownership

------------------------------------------------------------------------------
CAMPUS ENDPOINTS (/api/campus)
------------------------------------------------------------------------------

GET /api/campus/listings?kind=&q=&space_id=&page=&sort=&status=&max_price=&field=&value=&date_from=&date_to=
  Purpose: List public campus listings with filters
  Auth: None
  Roles: Public
  Query: kind (lost/housing/events/jobs/materials/academic/market/community),
          q, space_id, page, sort (newest/oldest), status, max_price,
          field (filter by detail field), value, date_from, date_to
  Response: { items: [...], total, page }
  Note: contact field stripped from public response

GET /api/campus/listings/{listing_id}
  Purpose: Get single public listing detail with file metadata
  Auth: None
  Roles: Public
  Path: listing_id (integer)
  Response: Listing with details, files, file_sizes, file_metadata
  Errors: 404 not found (draft/pending/unapproved/inactive)

POST /api/campus/listings
  Purpose: Create listing (draft or submit for review)
  Auth: Required
  Roles: All authenticated (students limited to student kinds)
  Body: ListingIn { kind, space_id, title, description, details, files,
          status, expires_at, draft }
  Response: serialize(row, True), status 201
  Errors: 400 validation; 403 wrong space / student-only kind; 429 rate limit

PUT /api/campus/listings/{listing_id}
  Purpose: Edit listing (owner or space manager)
  Auth: Required
  Roles: Owner or SPACE_MANAGER of space
  Path: listing_id (integer)
  Body: ListingIn (partial updates)
  Response: serialize(row, True)
  Errors: 403 forbidden; 400 validation; 409 conflict

PATCH /api/campus/listings/{listing_id}/draft
  Purpose: Save listing as draft
  Auth: Required
  Roles: Owner or space manager
  Path: listing_id (integer)
  Response: serialize(row, True)

PATCH /api/campus/listings/{listing_id}/publish
  Purpose: Publish listing (students: pending review; managers: approved)
  Auth: Required
  Roles: Owner or space manager
  Path: listing_id (integer)
  Response: serialize(row, True)
  Errors: 400 listing expired; renew first

PATCH /api/campus/listings/{listing_id}/renew
  Purpose: Renew listing expiry (and optional deadline for jobs/academic)
  Auth: Required
  Roles: Owner or space manager
  Path: listing_id (integer)
  Body: { expires_at: datetime (future), deadline?: string }
  Response: serialize(row, True)
  Errors: 400 expiry not in future / deadline in past

PATCH /api/campus/listings/{listing_id}/status
  Purpose: Change listing status (subject to transition rules)
  Auth: Required
  Roles: Owner or space manager
  Path: listing_id (integer)
  Body: { status: string }
  Response: serialize(row, True)
  Errors: 400 invalid transition; 403 claimed/returned items manager-only

GET /api/campus/review?moderation=&kind=&space_id=&q=&expired=&page=
  Purpose: Moderator queue for a space
  Auth: Required
  Roles: SPACE_MANAGER, SUPER_ADMIN
  Query: moderation, kind, space_id (super admin only), q, expired, page
  Response: Array of listings (serialize with private=true)
  Errors: 403 cross-space access

GET /api/campus/stats
  Purpose: Dashboard stats for a space
  Auth: Required
  Roles: SPACE_MANAGER, SUPER_ADMIN
  Response: { listings: { total, approved, pending, draft, rejected,
          archived, expired }, requests: { pending, approved, claims_pending,
          reports_pending, contacts_pending } }

PATCH /api/campus/review/{listing_id}
  Purpose: Approve/reject/archive/draft a listing (moderation)
  Auth: Required
  Roles: SPACE_MANAGER of space, SUPER_ADMIN
  Path: listing_id (integer)
  Body: { decision: "approved"|"rejected"|"archived"|"draft", reason?: string }
  Response: serialize(row, True)
  Errors: 403 wrong space; 400 invalid decision / rejection reason required

GET /api/campus/mine?fields=<moderation>
  Purpose: List current user's own listings
  Auth: Required
  Roles: All authenticated
  Query: fields (optional moderation filter)
  Response: Array of listings (serialize with private=true)

POST /api/campus/listings/{listing_id}/requests
  Purpose: Submit claim/report/contact request
  Auth: Required
  Roles: All authenticated
  Path: listing_id (integer)
  Body: RequestIn { kind: claim/report/contact, message (5-1000),
          claimant_name, claimant_roll_no, claimant_email, proof }
  Response: { message: "Submitted to manager", id }
  Errors: 400 validation; 403 cannot request own listing; 409 duplicate pending

GET /api/campus/requests?status=&kind=
  Purpose: List requests (own for students; space-scoped for managers)
  Auth: Required
  Roles: All authenticated
  Query: status, kind
  Response: Array of requests (claimant fields private for non-owners/non-managers)

PATCH /api/campus/requests/{request_id}
  Purpose: Approve/reject a request (claim requires identity_verified=true)
  Auth: Required
  Roles: SPACE_MANAGER, SUPER_ADMIN
  Path: request_id (integer)
  Body: { decision, identity_verified (bool), resolution_note }
  Response: { message }
  Errors: 400 identity not verified for claim approval

GET /api/campus/spaces/{kind}
  Purpose: List spaces for a campus category
  Auth: None
  Roles: Public
  Path: kind (lost/housing/events/jobs/materials/academic/market/community)
  Response: Array of { id, name, is_verified, cover_image, coordinator }

POST /api/campus/files
  Purpose: Upload campus attachment (image/PDF)
  Auth: Required
  Roles: All authenticated
  Body: multipart file
  Response: { name, size, content_type }
  Errors: 400 unsupported format / invalid content / size; 429 rate limit;
          429 upload quota reached (100 per user)

GET /api/campus/files/{name}
  Purpose: Serve public attachment (only for approved public listings)
  Auth: None
  Roles: Public
  Path: name (32-hex + extension)
  Response: File (inline, CSP sandbox)
  Errors: 404 not found / not public

GET /api/campus/private-files/{name}
  Purpose: Serve private attachment (owner or space manager/admin only)
  Auth: Required
  Roles: Owner or space manager of listing
  Path: name
  Response: File (no-store, CSP sandbox)
  Errors: 403 forbidden; 404 not found

GET /api/campus/students
  Purpose: List student accounts
  Auth: Required
  Roles: SUPER_ADMIN
  Response: Array of { id, username, full_name, email, active, email_verified,
          must_change_password, created_at }

PATCH /api/campus/students/{student_id}
  Purpose: Activate/suspend student (and optionally verify email)
  Auth: Required
  Roles: SUPER_ADMIN
  Path: student_id (integer)
  Body: { active: bool, verify_email?: bool }
  Response: { active, email_verified }

POST /api/campus/students/{student_id}/reset-password
  Purpose: Generate temporary password for student
  Auth: Required
  Roles: SUPER_ADMIN
  Path: student_id (integer)
  Response: { temporary_password: string }

POST /api/campus/demo/refresh
  Purpose: Refresh fictional demo listings (non-destructive to real data)
  Auth: Required
  Roles: SUPER_ADMIN
  Response: { refreshed: count }
  Errors: 403 not super admin

GET /api/campus/export?entity=<notices|requests>
  Purpose: Export listings or requests as CSV
  Auth: Required
  Roles: SPACE_MANAGER (own space) / SUPER_ADMIN
  Query: entity
  Response: text/csv file download

------------------------------------------------------------------------------
ADMIN ENDPOINTS (/api/admin)
------------------------------------------------------------------------------

GET /api/admin/stats
  Purpose: Platform-wide statistics
  Auth: Required
  Roles: SUPER_ADMIN
  Response: { spaces, managers, students, notices, campus }

GET /api/admin/spaces
  Purpose: List all spaces
  Auth: Required
  Roles: SUPER_ADMIN
  Response: Array of SpaceResponse

POST /api/admin/spaces
  Purpose: Create space
  Auth: Required
  Roles: SUPER_ADMIN
  Body: SpaceCreate { name, description, college, type, manager_username? }
  Response: SpaceResponse, status 201

PUT /api/admin/spaces/{space_id}
  Purpose: Update space
  Auth: Required
  Roles: SUPER_ADMIN
  Path: space_id (integer)
  Body: SpaceUpdate (partial)
  Response: SpaceResponse

GET /api/admin/managers
  Purpose: List all space managers
  Auth: Required
  Roles: SUPER_ADMIN
  Response: Array of UserResponse

POST /api/admin/managers
  Purpose: Create manager (with temporary password)
  Auth: Required
  Roles: SUPER_ADMIN
  Body: UserCreate { username, password?, full_name, email, space_id, ... }
  Response: ManagerCredentialResponse { user, temporary_password }, status 201

PUT /api/admin/managers/{manager_id}
  Purpose: Update manager
  Auth: Required
  Roles: SUPER_ADMIN
  Path: manager_id (integer)
  Body: UserUpdate (partial)
  Response: UserResponse

POST /api/admin/managers/{manager_id}/reset-password
  Purpose: Reset manager password (temporary)
  Auth: Required
  Roles: SUPER_ADMIN
  Path: manager_id (integer)
  Response: { temporary_password: string }

GET /api/admin/notices
  Purpose: List all notices (admin)
  Auth: Required
  Roles: SUPER_ADMIN
  Response: Array of NoticeResponse

PUT /api/admin/notices/{notice_id}
  Purpose: Update any notice
  Auth: Required
  Roles: SUPER_ADMIN
  Path: notice_id (integer)
  Body: NoticeUpdate (partial)
  Response: NoticeResponse
  Errors: 400 expiry must be in future; 403 attachment ownership

DELETE /api/admin/notices/{notice_id}
  Purpose: Archive (soft-delete) a notice
  Auth: Required
  Roles: SUPER_ADMIN
  Path: notice_id (integer)
  Response: { message, id }

GET /api/admin/audit
  Purpose: List audit events
  Auth: Required
  Roles: SUPER_ADMIN
  Response: Array of { id, actor_id, action, target, detail, date }

GET /api/admin/export/{entity}
  Purpose: Export records as CSV
  Auth: Required
  Roles: SUPER_ADMIN
  Path: entity (notices|spaces|managers|students|listings|requests|audit)
  Response: text/csv attachment
  Errors: 400 unsupported entity

------------------------------------------------------------------------------
UPLOAD ENDPOINT (/api)
------------------------------------------------------------------------------

POST /api/upload
  Purpose: Upload notice attachment (manager)
  Auth: Required
  Roles: SPACE_MANAGER, SUPER_ADMIN
  Body: multipart file
  Response: { filename, attachment_url, size_bytes, content_type }
  Errors: 400 unsupported format / invalid / size; 429 rate limit

------------------------------------------------------------------------------
SYSTEM ENDPOINT
------------------------------------------------------------------------------

GET /health
  Purpose: Health check (database connectivity)
  Auth: None
  Roles: Public
  Response: { status: "healthy", service, version }
  Errors: 503 database unavailable
