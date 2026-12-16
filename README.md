# Quality Inspection & Scrap Containment Desk

> **Status: complete full-stack application implemented (Foundation, Auth/RBAC, Lot Management, Phases 1–5 Backend APIs, and Phase 6 HTML/CSS/Vanilla JS Desk UI).** The FastAPI app starts on port 8080, initializes and safely migrates the SQLite schema and seed data, serves the responsive static HTML5/CSS3/vanilla JS desk UI at `/`, exposes `GET /health`, provides HTTP-only session cookie login/logout/current-user lookup, enforces backend role permissions, and implements all documented quality, containment, void, genealogy, scanner key administration, and read-only fail-closed dispatch workflows.

## What the Application Will Do

A local quality-desk application for inspecting manufactured lots against part-specific specifications, recording PASS/REWORK/SCRAP/review outcomes, splitting and tracking lots through rework cycles, enforcing quarantine and containment-sort approval, preserving audited voids, and providing a read-only, fail-closed dispatch check for a scanner.

## Main Features

### Implemented
- Python/FastAPI entry point (`app.main:app`) with lifespan-managed SQLite initialization.
- SQLite database at `data/quality_desk.db` (override with `QUALITY_DESK_DB`) with WAL mode, foreign keys, busy timeout, and `CHECK` constraints including the six-bucket conservation equation.
- Documented schema tables: `users`, `sessions`, `api_clients`, `part_specs`, `lots`, `inspection_readings`, `reading_voids`, `final_inspections`, `lot_events`, `containment_sorts`.
- Idempotent seed data: Deepa, Sanjay, and Vikram with PBKDF2-hashed demo PINs, and exact part specs for PN-20417, PN-20533, and PN-20901.
- `GET /health` health check (read-only, returns HTTP 503 if SQLite is unavailable).
- **Backend authentication and role authorization:**
  - `POST /auth/login` verifies name + PIN against the existing PBKDF2 helpers and creates a server-side session.
  - Session token is random and stored only as a SHA-256 hash in the `sessions` table; the browser receives it in an HTTP-only, `SameSite=Lax` cookie (`quality_desk_session`, 8-hour lifetime, `Path=/`).
  - `GET /auth/me` returns the authenticated user's safe public fields and granted permissions; PIN hashes are never exposed.
  - `POST /auth/logout` revokes the server-side session and clears the cookie.
  - Backend permission catalog (`app/permissions.py`) and FastAPI dependency `require_permission(...)` enforce documented role permissions server-side (401 unauthenticated, 403 unauthorized role).
  - Tests in `tests/test_auth.py` cover valid logins for all three demo users, invalid PIN/unknown user, logout/session revocation, and unauthorized role access.
- **Lot Management API (backend only; no frontend screen yet):**
  - `POST /api/lots` (`create_lot`: Deepa/Inspector and Sanjay/Production Lead; 403 for Vikram/Quality Head) creates an `INCOMING`, cycle-0, `OPEN` production lot with a trimmed unique `lot_code`, valid `part_number` from `part_specs`, and strictly positive integer `total_qty`. It initializes `total_qty = uninspected_qty` and all other five buckets to 0, sets `parent_lot_id = NULL` and `root_lot_id = id` for future genealogy, writes a `CREATED` audit event, checks conservation, and commits all rows in one `BEGIN IMMEDIATE` transaction. Duplicate lot code returns 409; unknown part number returns 400; invalid input returns 422.
  - `GET /api/lots` (`view_all`: all three human roles) lists lots ordered by `id`, with optional filters `lot_id` (exact numeric id), `lot_code` (case-insensitive substring search), `part_number` (exact), and `status` (`OPEN`/`ON_HOLD`/`QUARANTINED`/`CLOSED`).
  - `GET /api/lots/{lot_id}` (`view_all`) returns one lot's full details and quantity buckets; missing lot returns 404.
  - `app/lots.py` preserves existing database `lots` schema and the six-bucket conservation `CHECK`; no schema change was required for this module.
  - Tests in `tests/test_lots.py` cover creation/buckets/genealogy/audit, invalid inputs, duplicate IDs, role authorization, conservation rejection, and list/filter/detail behavior.
- **Exact Classification & Inspection Engine (Phase 1, backend only):**
  - Exact `Decimal` classification (`app/classification.py`) against `part_specs` (`PN-20417`, `PN-20533`, `PN-20901`) with inclusive bounds, `[0.5x, 2x]` nominal plausibility guard (`250.04` -> `REVIEW_REQUIRED` / `SUSPICIOUS`), operator `is_suspicious` flag, malformed/non-finite handling, and `UNSPECIFIED_REGION` review for gaps, `PN-20533 > 42.080`, and `PN-20901 < 0.000`.
  - `POST /api/lots/{lot_id}/readings` (`record_reading`: Deepa/Inspector and Vikram/Quality Head; 403 for Sanjay/Production Lead) validates `OPEN` `INCOMING`/`REWORK` lots, rejects JSON floats (`422`), atomically transfers `quantity` from `uninspected_qty` (`INCOMING`) or `rework_qty` (`REWORK`) inside `BEGIN IMMEDIATE`, preserves buckets and sets `ON_HOLD` on `REVIEW_REQUIRED`, forces mandatory terminal `SCRAP` (`MAX_REWORK_CYCLES_EXCEEDED`) on cycle-2 `REWORK`-band results, triggers `QUARANTINED` (`TWO_CONSECUTIVE_SCRAP`) when the last two valid classified readings on the lot are `SCRAP`, rechecks conservation, and writes audit events (`INSPECTED`, `TERMINAL_SCRAP`, `REVIEW_REQUIRED`, `QUARANTINED`).
  - `GET /api/lots/{lot_id}/readings` (`view_all`) returns inspection readings in `sequence_no` order; `GET /api/lots/{lot_id}/events` (`view_all`) returns the append-only `lot_events` audit log.
  - Tests in `tests/test_inspections.py` (40 test cases) cover all part spec boundaries, `250.04` and unspecified-region reviews, bucket transfers, cycle-2 terminal SCRAP, consecutive-SCRAP quarantine and streak breaking, role authorization, and conservation.
- **Lot Splitting, Rework Children, Packing, External Release & Genealogy (Phase 2, backend only):**
  - `POST /api/lots/{lot_id}/split-rework` (`split_lot`: Deepa and Sanjay; 403 for Vikram) atomically splits `rework_qty` from an `OPEN` `INCOMING` or `REWORK` lot into a `REWORK` child (`rework_cycle` incremented to 1 or 2; cycle-3 creation rejected with 409), preserving `root_lot_id`, `part_number`, parent-child genealogy, and global conservation (`CLOSED` if parent `total_qty` reaches 0), and auditing `SPLIT` / `CREATED`.
  - `POST /api/lots/{lot_id}/pack` (`pack_good_sub_lot`: Sanjay and Vikram; 403 for Deepa) atomically packs `available_pass_qty` from an `OPEN` lot into a `GOOD_PACKED` child lot inheriting `root_lot_id` and `rework_cycle`, auditing `PACKED` / `CREATED`.
  - `POST /api/lots/{lot_id}/release` (`record_external_release`: Sanjay only; 403 for Deepa and Vikram) atomically transfers `packed_good_qty -> released_good_qty` on clean `OPEN` `GOOD_PACKED` lots (rejecting non-packed, held, quarantined, or unresolved-review lots with 409) and writes `RELEASE_RECORDED`.
  - `GET /api/lots/{lot_id}/genealogy` (`view_all`) returns the lot, `parent`, `root`, `ancestors`, direct `children`, full `family`, and `family_total_qty`.
  - Tests in `tests/test_lot_operations.py` (4 comprehensive workflow suites) verify the 100 → 97 PASS + 3 REWORK → pack → release scenario, cycle-1/cycle-2 creation, cycle-3 rejection, role authorization, duplicate/invalid/blocked transfers, multi-generation genealogy, and family-wide conservation.
- **Final Inspection, Quarantine Propagation & Hold Management (Phase 3, backend only):**
  - `POST /api/lots/{lot_id}/final-inspections` (`record_final_inspection`: Deepa, Vikram; 403 for Sanjay) and `GET /api/lots/{lot_id}/final-inspections` (`view_all`) record explicit `PASS` or `FAIL` outcomes (mandatory reason on `FAIL`). `FAIL` audits `FINAL_INSPECTION_FAILED`, sets `QUARANTINED`, and propagates downward; `PASS` audits `FINAL_INSPECTION_PASSED` without clearing existing quarantine, unresolved review, or holds; duplicate final inspections in the active cycle return 409.
  - Affected-only quarantine propagation (`app/containment.py`) runs atomically inside `BEGIN IMMEDIATE` for `TWO_CONSECUTIVE_SCRAP`, `FINAL_INSPECTION_FAILED`, and manual quarantine, traversing descendants holding `uninspected_qty > 0`, `available_pass_qty > 0`, or `rework_qty > 0` while excluding `GOOD_PACKED`, released-only, and scrap-only descendants, preserving existing direct quarantines, and preventing duplicate events.
  - `POST /api/lots/{lot_id}/hold` (`place_manual_hold`: Vikram), `POST /api/lots/{lot_id}/release-hold` (`release_on_hold`: Vikram), `POST /api/lots/{lot_id}/quarantine` (`place_manual_quarantine`: Vikram), and `GET /api/lots/{lot_id}/holds` (`view_all`) manage manual holds and quarantines with mandatory reasons, recalculating status across multiple hold/review/quarantine obligations and rejecting quarantine clearance via hold release (`409`).
  - Tests in `tests/test_containment.py` (8 comprehensive test suites) verify final inspections, propagation, `GOOD_PACKED` and released preservation, multi-hold status recalculation, quarantine precedence, duplicate prevention, and transaction rollback on propagation failure.
- **100% Containment Sort, Quality Approval & Audited Reading Voids (Phase 4, backend only):**
  - `POST /api/lots/{lot_id}/containment-sorts` (`record_containment_sort`: Deepa, Vikram; 403 for Sanjay), `GET /api/lots/{lot_id}/containment-sorts` (`view_all`), `POST /api/containment-sorts/{sort_id}/complete` (`record_containment_sort`), `POST /api/containment-sorts/{sort_id}/approve` (`approve_containment_sort`: Vikram only), and `POST /api/containment-sorts/{sort_id}/reject` (`approve_containment_sort`: Vikram only) implement the 100% containment-sort lifecycle inside `BEGIN IMMEDIATE` transactions. Approval revalidates current blocked on-hand quantity (`uninspected + available_pass + packed_good + rework`) and newer quarantine events, rejects partial/stale/duplicate approvals with 409, leaves independent manual holds/unresolved reviews as `ON_HOLD` (not `OPEN`), keeps propagated descendants quarantined until their own sort is approved, and supports zero-quantity (`affected_qty = 0`) sorts via an idempotent non-destructive table migration (`affected_qty >= 0`).
  - `POST /api/readings/{reading_id}/void` (`void_reading` + `can_void_reading`: Deepa own readings only, Vikram any reading, Sanjay 403) requires a non-empty reason, retains the original `inspection_readings` row (`is_valid = 0`), records `reading_voids` and `VOIDED`, rejects downstream-moved reversals with 409, recomputes the valid sequence / consecutive-SCRAP state, resolves review `ON_HOLD` only when no other obligations remain, and never clears `QUARANTINED` or independent holds.
  - Tests in `tests/test_sorts_and_voids.py` (6 comprehensive test suites) cover 100% and partial sorts, performer/approver permissions, rejection/approval, independent obligations, per-descendant clearance, stale sorts, duplicate approvals, zero-quantity migration & approval, void ownership, safe/unsafe reversals, consecutive-SCRAP recalculation, and rollback safety.
- **Dispatch Scanner API-Key Authentication & Fail-Closed Dispatch Gate (Phase 5, backend only):**
  - `POST /api/api-clients`, `GET /api/api-clients`, `POST /api/api-clients/{client_id}/revoke`, and `GET /api/api-clients/{client_id}/events` (`manage_api_clients`: Vikram only; 403 for Deepa and Sanjay) provision and revoke scanner API clients using `secrets.token_urlsafe(32)`, store only SHA-256 `key_hash` in `api_clients` (plaintext returned once at creation, never stored or logged), and record `PROVISIONED` / `REVOKED` audit events in `api_client_events`. Optional `QUALITY_DESK_SCANNER_KEY` env var bootstraps a hashed scanner client on startup.
  - `GET /dispatch/check/{lot_id}` (`X-API-Key` header + `dispatch:check` scope verified in constant time via `hmac.compare_digest`; 401 missing/invalid/revoked/disabled, 403 wrong scope; human session cookies without `X-API-Key` return 401) opens a SQLite `mode=ro` read-only connection, mutates zero rows, permits dispatch (`allowed: true`) only when the lot is `GOOD_PACKED`, `OPEN`, `packed_good_qty > 0`, all other non-released buckets are 0, conservation and lineage hold, and no unresolved review, direct quarantine, manual hold, or direct quality issue exists (quarantined ancestors alone do NOT block), and fails closed (denies on any ineligibility, missing/ambiguous lot, conservation/lineage failure, or 503 on DB/verification error).
  - Tests in `tests/test_dispatch.py` (4 comprehensive suites) verify API-key auth, hashing, provisioning/revocation, scope enforcement, read-only DB invariance, 40-part ancestor-quarantine exception, all blocking conditions, and fail-closed error handling.
- **Full-Stack Desk UI & Read-View Endpoints (Phase 6):**
  - Static HTML5/CSS3/vanilla JS interface (`app/static/index.html`, `app/static/css/styles.css`, `app/static/js/*.js`) served directly by FastAPI at `/` and `/static/*` with zero Node/React build step and zero browser-stored secrets.
  - Read-only `GET /api/part-specs` and `GET /api/activity` (`app/read_views.py`, `view_all`) back the Dashboard KPIs, Inspection Desk specification bands, and Containment Desk pending queues directly from SQLite.
  - Screens: PIN Login, Dashboard, Lot Management & Detail, Inspection Desk (exact-string measurements + voiding), Rework & Packing (plus Sanjay external release), Containment Desk (final inspections, manual holds/quarantine, 100% sorts, Vikram approval/rejection, voids), Genealogy Tree, Dispatch Verification (ephemeral in-memory `X-API-Key` input), and Vikram-only Administration (one-time API-key provisioning, revocation, and audit events).
  - Tests in `tests/test_frontend.py` (77 total passing tests under Python 3.11) plus live browser verification confirm static asset serving, read-view endpoints, role gating, zero console errors, and desktop/mobile responsiveness.
- Dependency manifests: `requirements.txt` (runtime) and `requirements-dev.txt` (test tools). Database files, `.venv311/`, and `.env` are ignored by `.gitignore`.

### Planned business features (not implemented yet)
- None within initial 90-minute scope; deferred items remain listed under **Deferred features** below.

## Technology Stack

- Python 3.11+ (verified locally with Python 3.11.3)
- FastAPI `0.168.1` and Uvicorn `0.57.0` (declared in `requirements.txt`)
- SQLite (Python standard library `sqlite3`; local database; no external database server)
- HTML5, CSS3, and vanilla JavaScript (`app/static/`, served directly by FastAPI)
- Local application on port `8080`; no external services

## Project Structure (Current)

```text
Quality-Desk/
├── .env.example        # Empty placeholder for local environment variables
├── .gitignore          # Ignores .env, caches, virtualenvs, data/, and SQLite database files
├── APPROACH.md         # Existing assessment working file (no application code)
├── ASSUMPTIONS.md      # Detailed assumptions, edge cases, and unresolved questions
├── DECISIONS.md        # Decision log
├── DESIGN.md           # Concise architecture and business-rule design
├── PROMPTS.md          # Assessment prompt and attempt log
├── README.md           # This file
├── requirements.txt    # Pinned runtime dependencies (FastAPI, Uvicorn)
├── requirements-dev.txt# Pinned test dependencies (pytest, httpx)
├── app/
│   ├── __init__.py     # Application package marker
│   ├── auth.py         # Login/logout/me routes, session cookies, permission dependencies
│   ├── classification.py # Exact Decimal part-spec classification & plausibility guard
│   ├── config.py       # Project root, port 8080, SQLite path, session/cookie settings
│   ├── containment.py  # Final inspections, quarantine propagation, manual holds, 100% sorts
│   ├── db.py           # Connection pragmas, schema initialization, migrations, seeding
│   ├── dispatch.py     # API-key provisioning/revocation and fail-closed GET /dispatch/check
│   ├── inspections.py  # Inspection reading capture, history, events, audited voids
│   ├── lot_operations.py # Rework splitting, GOOD_PACKED packing, external release, genealogy
│   ├── lots.py         # Lot creation/list/detail endpoints and validation
│   ├── main.py         # FastAPI app factory/entry point, static UI mount, and GET /health
│   ├── permissions.py  # Documented role-to-permission catalog and void ownership rule
│   ├── read_views.py   # Read-only GET /api/part-specs and GET /api/activity endpoints
│   ├── schema.sql      # SQLite entities, constraints, sessions table, indexes
│   ├── security.py     # PBKDF2 PIN and SHA-256 API-key helpers
│   └── static/         # HTML5/CSS3/vanilla JS desk UI (index.html, css/, js/)
├── tests/
│   ├── test_auth.py    # Login, invalid PIN, logout, and role-access tests
│   ├── test_containment.py # Final inspection, propagation, holds, rollback tests
│   ├── test_dispatch.py # Scanner API-key auth, provisioning/revocation, fail-closed dispatch tests
│   ├── test_frontend.py # Static UI serving, secret-hygiene, and read-view API tests
│   ├── test_inspections.py # Classification, inspection buckets, terminal SCRAP, quarantine tests
│   ├── test_lot_operations.py # Splitting, cycle limits, packing, release, genealogy tests
│   ├── test_lots.py    # Lot creation, validation, permissions, filters, conservation tests
│   └── test_sorts_and_voids.py # 100% containment-sort, approval, zero-qty migration, void tests
└── data/
    └── quality_desk.db # Generated locally on first startup; ignored by Git
```

## Prerequisites

- Windows with PowerShell
- Python 3.11+ with `pip` and the `venv` module (local verification used Python 3.11.3)
- No Node.js build step and no external database server

## Setup and Run (Windows PowerShell)

Run these commands from the project root:

```powershell
Set-Location "C:\Users\vaish\Quality-Desk"
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
```

If PowerShell blocks script activation for the current session only:

```powershell
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
.\.venv\Scripts\Activate.ps1
```

If `python` is not on `PATH`, use the Python launcher (for example `py -3.11 -m venv .venv`) and run the remaining commands with `.\.venv\Scripts\python.exe` in place of `python`.

### Run on port 8080

With the virtual environment activated:

```powershell
python -m uvicorn app.main:app --host 127.0.0.1 --port 8080
```

The app and web UI are served at `http://127.0.0.1:8080/` (also `http://localhost:8080/`). Open that URL in a browser to access the login screen and Quality Desk UI. Stop the server with `Ctrl+C`. FastAPI's interactive API docs are available at `http://127.0.0.1:8080/docs` while the server runs.

On startup the app creates `data/quality_desk.db` if missing, applies `app/schema.sql` (including adding the `sessions` table to an existing foundation database), and idempotently seeds the three demo users and part specifications.

### Verify it works

In a second PowerShell window while the server is running:

```powershell
Invoke-WebRequest -Uri "http://127.0.0.1:8080/health" -UseBasicParsing
```

Expected: HTTP `200` with `{"status":"ok","database":"ok"}`.

Verify login, current user, and logout with an HTTP-only session cookie:

```powershell
$login = @{ name = "Deepa"; pin = "1111" } | ConvertTo-Json
Invoke-RestMethod -Uri "http://127.0.0.1:8080/auth/login" -Method Post -ContentType "application/json" -Body $login -SessionVariable qd
Invoke-RestMethod -Uri "http://127.0.0.1:8080/auth/me" -WebSession $qd
Invoke-RestMethod -Uri "http://127.0.0.1:8080/auth/logout" -Method Post -WebSession $qd
```

Expected: login returns Deepa's `id`, `name`, `role: INSPECTOR`, and `permissions`; `/auth/me` returns the same; logout returns `{"status":"logged_out"}`. A PowerShell `Invoke-RestMethod` error after logout on `/auth/me` (HTTP 401) confirms the session was revoked. Cookies are HTTP-only, so they are not readable from JavaScript.

Optional session cookie settings: local HTTP uses `Secure` off; set `QUALITY_DESK_COOKIE_SECURE=true` only when serving over HTTPS.

### Verify Lot Management manually

Keep the same authenticated PowerShell session (re-login if you logged out):

```powershell
$login = @{ name = "Deepa"; pin = "1111" } | ConvertTo-Json
Invoke-RestMethod -Uri "http://127.0.0.1:8080/auth/login" -Method Post -ContentType "application/json" -Body $login -SessionVariable qd

$lot = @{ lot_code = "L-DEMO-100"; part_number = "PN-20417"; total_qty = 100 } | ConvertTo-Json
$created = Invoke-RestMethod -Uri "http://127.0.0.1:8080/api/lots" -Method Post -ContentType "application/json" -Body $lot -WebSession $qd
$created

Invoke-RestMethod -Uri "http://127.0.0.1:8080/api/lots?part_number=PN-20417&status=OPEN" -WebSession $qd
Invoke-RestMethod -Uri "http://127.0.0.1:8080/api/lots/$($created.id)" -WebSession $qd
```

Expected: `POST /api/lots` returns HTTP 201 with `lot_code`, `lot_type: INCOMING`, `rework_cycle: 0`, `quality_status: OPEN`, `total_qty: 100`, `uninspected_qty: 100`, all other buckets `0`, `parent_lot_id: null`, and `root_lot_id` equal to the new `id`. Repeating the same `lot_code` returns HTTP 409; an unknown part number returns HTTP 400. Logging in as Vikram and attempting `POST /api/lots` returns HTTP 403.

### Verify Inspections manually

Using Deepa's authenticated PowerShell session (`$qd`) and the created lot (`$created.id`):

```powershell
$passReading = @{ measured_value = "25.000"; quantity = 97 } | ConvertTo-Json
Invoke-RestMethod -Uri "http://127.0.0.1:8080/api/lots/$($created.id)/readings" -Method Post -ContentType "application/json" -Body $passReading -WebSession $qd

$reworkReading = @{ measured_value = "24.970"; quantity = 3 } | ConvertTo-Json
Invoke-RestMethod -Uri "http://127.0.0.1:8080/api/lots/$($created.id)/readings" -Method Post -ContentType "application/json" -Body $reworkReading -WebSession $qd

Invoke-RestMethod -Uri "http://127.0.0.1:8080/api/lots/$($created.id)/readings" -WebSession $qd
Invoke-RestMethod -Uri "http://127.0.0.1:8080/api/lots/$($created.id)/events" -WebSession $qd
```

### Verify Splitting, Packing, Release, and Genealogy manually

After inspecting 97 PASS and 3 REWORK on `$created.id` as Deepa, split rework as Deepa and pack/release as Sanjay:

```powershell
$split = @{ lot_code = "L-P1-100-RW1"; quantity = 3 } | ConvertTo-Json
Invoke-RestMethod -Uri "http://127.0.0.1:8080/api/lots/$($created.id)/split-rework" -Method Post -ContentType "application/json" -Body $split -WebSession $qd

$sanjayLogin = @{ name = "Sanjay"; pin = "2222" } | ConvertTo-Json
Invoke-RestMethod -Uri "http://127.0.0.1:8080/auth/login" -Method Post -ContentType "application/json" -Body $sanjayLogin -SessionVariable sanjaySession

$pack = @{ lot_code = "L-P1-100-G1"; quantity = 97 } | ConvertTo-Json
$packed = Invoke-RestMethod -Uri "http://127.0.0.1:8080/api/lots/$($created.id)/pack" -Method Post -ContentType "application/json" -Body $pack -WebSession $sanjaySession

Invoke-RestMethod -Uri "http://127.0.0.1:8080/api/lots/$($packed.child.id)/release" -Method Post -ContentType "application/json" -Body "{}" -WebSession $sanjaySession
Invoke-RestMethod -Uri "http://127.0.0.1:8080/api/lots/$($packed.child.id)/genealogy" -WebSession $sanjaySession
```

## Lot, Inspection & Transfer API Summary

| Method | Path | Permission | Notes |
|---|---|---|---|
| POST | `/api/lots` | `create_lot` (Deepa, Sanjay) | JSON `{ "lot_code", "part_number", "total_qty" }`; returns 201, 400 unknown part, 409 duplicate code, 422 validation error. |
| GET | `/api/lots` | `view_all` (all human roles) | Optional query filters: `lot_id`, `lot_code` substring, `part_number`, `status`. |
| GET | `/api/lots/{lot_id}` | `view_all` | Full lot details and buckets; 404 if missing. |
| POST | `/api/lots/{lot_id}/readings` | `record_reading` (Deepa, Vikram) | JSON `{ "measured_value", "quantity", "is_suspicious", "notes" }`; returns 201 with reading, updated lot, and `quarantine_triggered`. |
| GET | `/api/lots/{lot_id}/readings` | `view_all` | Lot inspection readings ordered by `sequence_no`. |
| GET | `/api/lots/{lot_id}/events` | `view_all` | Append-only `lot_events` audit history for the lot. |
| POST | `/api/lots/{lot_id}/split-rework` | `split_lot` (Deepa, Sanjay) | JSON `{ "lot_code", "quantity" }`; splits `rework_qty` into cycle-1/2 `REWORK` child (201; 409 on cycle >= 2, held/quarantined, duplicate code, or insufficient qty). |
| POST | `/api/lots/{lot_id}/pack` | `pack_good_sub_lot` (Sanjay, Vikram) | JSON `{ "lot_code", "quantity" }`; packs `available_pass_qty` into `GOOD_PACKED` child (201). |
| POST | `/api/lots/{lot_id}/release` | `record_external_release` (Sanjay) | Optional JSON `{ "quantity", "reference", "notes" }`; transfers `packed_good_qty -> released_good_qty` with `RELEASE_RECORDED`. |
| GET | `/api/lots/{lot_id}/genealogy` | `view_all` | Returns `lot`, `parent`, `root`, `ancestors`, `children`, `family`, and `family_total_qty`. |
| POST | `/api/lots/{lot_id}/final-inspections` | `record_final_inspection` (Deepa, Vikram) | JSON `{ "result": "PASS"|"FAIL", "reason" }`; `FAIL` requires reason, triggers quarantine + propagation, and audits `FINAL_INSPECTION_FAILED`. |
| GET | `/api/lots/{lot_id}/final-inspections` | `view_all` | Lists final inspections for the lot. |
| POST | `/api/lots/{lot_id}/hold` | `place_manual_hold` (Vikram) | JSON `{ "reason" }`; adds `HELD` event and sets `ON_HOLD` (or keeps `QUARANTINED`). |
| POST | `/api/lots/{lot_id}/release-hold` | `release_on_hold` (Vikram) | JSON `{ "reason", "hold_event_id" }`; releases manual hold and recalculates status (409 on quarantine-only/review-only). |
| POST | `/api/lots/{lot_id}/quarantine` | `place_manual_quarantine` (Vikram) | JSON `{ "reason" }`; sets `QUARANTINED`, audits `QUARANTINED`, and propagates to affected descendants. |
| GET | `/api/lots/{lot_id}/holds` | `view_all` | Returns active manual holds, unresolved review count, and quarantine state. |
| POST | `/api/lots/{lot_id}/containment-sorts` | `record_containment_sort` (Deepa, Vikram) | JSON `{ "inspected_qty", "affected_qty", "outcome", "complete" }`; records `IN_PROGRESS` or `COMPLETED_PENDING_APPROVAL` (supports `affected_qty = 0`). |
| GET | `/api/lots/{lot_id}/containment-sorts` | `view_all` | Lists containment-sort history for the lot. |
| POST | `/api/containment-sorts/{sort_id}/complete` | `record_containment_sort` (Deepa, Vikram) | JSON `{ "inspected_qty", "outcome" }`; updates an in-progress or stale sort to 100% current blocked coverage. |
| POST | `/api/containment-sorts/{sort_id}/approve` | `approve_containment_sort` (Vikram) | JSON `{ "reason" }`; revalidates 100% coverage & clears quarantine (to `OPEN`, or `ON_HOLD` if holds/reviews remain). |
| POST | `/api/containment-sorts/{sort_id}/reject` | `approve_containment_sort` (Vikram) | JSON `{ "reason" }`; marks sort `REJECTED`, audits `CONTAINMENT_SORT_REJECTED`, keeps lot `QUARANTINED`. |
| POST | `/api/readings/{reading_id}/void` | `void_reading` (Deepa own, Vikram any) | JSON `{ "reason" }`; retains original reading (`is_valid = 0`), safely reverses bucket or rejects 409, never clears quarantine. |
| POST | `/api/api-clients` | `manage_api_clients` (Vikram) | JSON `{ "name", "scope" }`; stores SHA-256 `key_hash`, returns plaintext `api_key` once, audits `PROVISIONED`. |
| GET | `/api/api-clients` | `manage_api_clients` (Vikram) | Lists API clients without exposing plaintext keys or `key_hash`. |
| POST | `/api/api-clients/{client_id}/revoke` | `manage_api_clients` (Vikram) | Optional JSON `{ "reason" }`; revokes/disables key and audits `REVOKED`. |
| GET | `/api/api-clients/{client_id}/events` | `manage_api_clients` (Vikram) | Lists API-client provisioning and revocation audit events. |
| GET | `/dispatch/check/{lot_id}` | `X-API-Key` (`dispatch:check` scope) | Strictly read-only (`mode=ro`), fail-closed dispatch eligibility check (`allowed: true/false`, `blocking_conditions`). |
| GET | `/api/part-specs` | `view_all` | Returns seeded `part_specs` from SQLite for UI spec display and lot creation. |
| GET | `/api/activity` | `view_all` | Returns read-only recent readings, recent events, pending sorts, and recent final inspections. |
| GET | `/` | Public HTML shell | Serves `app/static/index.html` and static JS/CSS assets under `/static/*`. |

## Demo Login

The browser login page at `http://127.0.0.1:8080/` calls `POST /auth/login` with HTTP-only session cookies (`quality_desk_session`).

| User | Role | Demo PIN | Backend permissions summary |
|---|---|---|---|
| Deepa | Inspector | `1111` | `view_all`, `create_lot`, `record_reading`, `record_final_inspection`, `split_lot`, `record_containment_sort`, `void_reading` (own readings only; ownership check helper in `app/permissions.py`). Cannot approve sorts, pack, manage holds, record release, manage scanner keys, or use dispatch check. |
| Sanjay | Production Lead | `2222` | `view_all`, `create_lot`, `split_lot`, `pack_good_sub_lot`, `record_external_release`. Cannot inspect, sort, void, manage holds/quarantine, or manage scanner keys. |
| Vikram | Quality Head | `3333` | All `view_all` operations plus `record_reading`, `record_final_inspection`, `pack_good_sub_lot`, `record_containment_sort`, `approve_containment_sort`, `void_reading` (any reading), `place_manual_hold`, `place_manual_quarantine`, `release_on_hold`, `manage_api_clients`. Cannot record external release. |
| Dispatch Scanner | API client (read-only) | `X-API-Key` (`dispatch:check`) | API-key authenticated (`api_clients` SHA-256 hash); only `GET /dispatch/check/{lot_id}`. Not a PIN user or Dispatcher account. |

- Endpoint: `POST /auth/login`, JSON body `{"name":"Deepa","pin":"1111"}`.
- Session cookie: `quality_desk_session`, HTTP-only, `SameSite=Lax`, `Path=/`, 8-hour lifetime; server stores only the token's SHA-256 hash. Logout revokes the session.
- Invalid credentials return HTTP 401 with `{"detail":"Invalid name or PIN"}`; no PIN hashes or session token values are returned in JSON. The demo PINs above are local assessment values; only PBKDF2 hashes are stored in SQLite.

## Dispatch Scanner API Key & Usage

- Provision a scanner key as Vikram (`QUALITY_HEAD`) via `POST /api/api-clients` (`{ "name": "Dock-Scanner-1", "scope": "dispatch:check" }`). The plaintext key is returned **once** in the response and only its SHA-256 hash is stored in `api_clients`.
- Optionally set `QUALITY_DESK_SCANNER_KEY` in `.env` (copied from `.env.example`) or process environment to bootstrap a hashed `env-dispatch-scanner` client on startup.
- **Never commit a real key.** `.gitignore` excludes `.env` and `.env.*` (except `.env.example`). Do not place real keys in `README.md`, `PROMPTS.md`, source files, screenshots, or commits.
- Call the read-only check endpoint with the `X-API-Key` header:

```powershell
# Example after provisioning $scanKey as Vikram and packing a GOOD_PACKED lot $packedId:
$headers = @{ "X-API-Key" = $scanKey }
Invoke-RestMethod -Uri "http://127.0.0.1:8080/dispatch/check/$packedId" -Headers $headers
```

## How to Run Tests

Run pytest using the Python 3.11 virtual environment from the project root:

```powershell
Set-Location "C:\Users\vaish\Quality-Desk"
.\.venv311\Scripts\python.exe -m pytest -q
```

Current tests cover backend authentication/session/RBAC (`tests/test_auth.py`), lot management (`tests/test_lots.py`), Phase 1 classification/inspection (`tests/test_inspections.py`), Phase 2 splitting/rework/packing/release/genealogy (`tests/test_lot_operations.py`), Phase 3 final inspections/propagation/holds (`tests/test_containment.py`), Phase 4 containment sorts/approvals/zero-qty migration/voids (`tests/test_sorts_and_voids.py`), Phase 5 API-key auth & fail-closed dispatch checks (`tests/test_dispatch.py`), and Phase 6 static UI & read-view integration (`tests/test_frontend.py`, 77 total tests passing).

## Current Limitations and Deferred Features

**Current limitations**
- On the browser Dispatch Verification screen, scanner `X-API-Key` values are never embedded or persisted in browser storage; an operator must paste a key into the ephemeral in-memory field to invoke `GET /dispatch/check/{lot_id}` from the browser.
- Open assumptions requiring stakeholder confirmation remain listed in `ASSUMPTIONS.md §10`.

**Deferred features (per `ASSUMPTIONS.md §9`)**
- Real SSO/password management, PIN rotation/admin UI, user CRUD.
- Recall or retroactive containment of already released parts.
- Shipping/WMS integration, label printing, barcode scanning, or automatic release by the scanner.
- Partial/multi-level void reversal after split, pack, or release (voids are rejected in those cases).
- Spec-editing UI, adding new part numbers, or revising PN-20533 upper limits.
- Manual override of the two-rework-cycle maximum, terminal SCRAP after cycle 2, or quarantine clearance without an approved 100% containment sort.
- Automatic quantity reclassification from containment-sort outcomes (outcomes remain audit evidence).
- Arbitrary reclassification of review-required readings without a void and a new reading.
- Configurable final-inspection checklists or measurement-derived final-inspection criteria.
- Caching of dispatch-check allow decisions, multi-process scaling, and full audit export.
