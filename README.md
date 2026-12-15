# Quality Inspection & Scrap Containment Desk

> **Status: foundation plus backend login/role authorization implemented.** The FastAPI app starts on port 8080, initializes the SQLite schema and seed data, exposes `GET /health`, and provides PIN login, logout, current-user lookup, and backend permission enforcement. Business workflows (lots, inspections, voids, containment sorts, quarantine propagation, dispatch gate, and the HTML/CSS/JS UI) are still planned and not yet implemented.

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
- Dependency manifests: `requirements.txt` (runtime) and `requirements-dev.txt` (test tools). Database files and `.env` are ignored by `.gitignore`.

### Planned business features (not implemented yet)
- Exact-decimal classification and review-required handling for suspicious/implausible or unspecified values.
- Lot intake, inspection readings, final-inspection results, parent/child genealogy, rework child lots (cycles 1 and 2 only), and mandatory terminal SCRAP after cycle 2.
- Six-bucket quantity conservation enforcement across inspections, splits, packing, release recording, voids, and scrap.
- Automatic quarantine on two consecutive valid SCRAP readings or final-inspection failure, with affected-only propagation.
- Preserved eligibility for previously verified and packed `GOOD_PACKED` sub-lots.
- 100% containment-sort workflow with Quality Head approval and audit trail.
- Audited voiding with preserved original readings, mandatory reasons, and safe-reversal restrictions.
- Dispatch Scanner API-key authentication and `GET /dispatch/check/{lot_id}`, plus the HTML/CSS/vanilla JS desk UI (including a browser login screen).

## Technology Stack

- Python 3.11+ (verified locally with Python 3.11.3)
- FastAPI `0.168.1` and Uvicorn `0.57.0` (declared in `requirements.txt`)
- SQLite (Python standard library `sqlite3`; local database; no external database server)
- HTML, CSS, and vanilla JavaScript (frontend not yet created)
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
│   ├── config.py       # Project root, port 8080, SQLite path, session/cookie settings
│   ├── db.py           # Connection pragmas, schema initialization, reference seeding
│   ├── main.py         # FastAPI app factory/entry point and GET /health
│   ├── permissions.py  # Documented role-to-permission catalog and void ownership rule
│   ├── schema.sql      # SQLite entities, constraints, sessions table, indexes
│   └── security.py     # PBKDF2 PIN hashing/verification helpers
├── tests/
│   └── test_auth.py    # Login, invalid PIN, logout, and role-access tests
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

The app is served at `http://127.0.0.1:8080` (also `http://localhost:8080`). Stop it with `Ctrl+C`. FastAPI's interactive API docs are available at `http://127.0.0.1:8080/docs` while the server runs.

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

## Demo Login

Backend login is implemented; there is no HTML login page yet. Later UI will call these JSON endpoints.

| User | Role | Demo PIN | Backend permissions summary |
|---|---|---|---|
| Deepa | Inspector | `1111` | `view_all`, `create_lot`, `record_reading`, `record_final_inspection`, `split_lot`, `record_containment_sort`, `void_reading` (own readings only; ownership check helper in `app/permissions.py`). Cannot approve sorts, pack, manage holds, record release, or use dispatch check. |
| Sanjay | Production Lead | `2222` | `view_all`, `create_lot`, `split_lot`, `pack_good_sub_lot`, `record_external_release`. Cannot inspect, sort, void, or manage holds/quarantine. |
| Vikram | Quality Head | `3333` | All `view_all` operations plus `record_reading`, `record_final_inspection`, `pack_good_sub_lot`, `record_containment_sort`, `approve_containment_sort`, `void_reading` (any reading), `place_manual_hold`, `place_manual_quarantine`, `release_on_hold`. Cannot record external release. |
| Dispatch Scanner | API client (read-only) | Not a PIN user | Not implemented yet; API-key authenticated; only `GET /dispatch/check/{lot_id}`. Not a Dispatcher account. |

- Endpoint: `POST /auth/login`, JSON body `{"name":"Deepa","pin":"1111"}`.
- Session cookie: `quality_desk_session`, HTTP-only, `SameSite=Lax`, `Path=/`, 8-hour lifetime; server stores only the token's SHA-256 hash. Logout revokes the session.
- Invalid credentials return HTTP 401 with `{"detail":"Invalid name or PIN"}`; no PIN hashes or session token values are returned in JSON. The demo PINs above are local assessment values; only PBKDF2 hashes are stored in SQLite.

## Dispatch Scanner API Key (Planned — Not Yet Implemented)

- The Dispatch Scanner will authenticate with a read-only API key in the `X-API-Key` header and scope `dispatch:check`, limited to `GET /dispatch/check/{lot_id}`. It will not use a PIN login and cannot call write endpoints.
- No scanner key or authentication endpoint is implemented yet. The `api_clients` table exists in the schema for a future hashed `dispatch:check` client record; the exact configuration variable/loading mechanism is pending implementation.
- **Never commit a real key.** `.gitignore` excludes `.env` and `.env.*` (except `.env.example`), so `.env` is the private local file and `.env.example` is the tracked, empty placeholder. A local setup step is:

```powershell
Copy-Item .env.example .env
```

Set any future scanner key only in `.env` (using the variable name defined during implementation) or in a process-scoped environment variable. Do not place real keys in `README.md`, `PROMPTS.md`, source files, screenshots, or commits, and do not expose the check endpoint publicly.

## How to Run Tests

Install the development test dependencies once and run pytest from the project root:

```powershell
Set-Location "C:\Users\vaish\Quality-Desk"
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements-dev.txt
python -m pytest -q
```

Current tests (`tests/test_auth.py`) cover valid login for Deepa/Sanjay/Vikram, invalid PIN/unknown-user rejection, logout/session revocation, and backend unauthorized-role access. Future tests will cover conservation, classification boundaries, review-required/`250.04` handling, rework cycles and terminal SCRAP, both quarantine triggers, packed-good preservation, containment-sort approval, audited voids, and fail-closed dispatch checks.

## Current Limitations and Deferred Features

**Current limitations**
- Backend authentication and permission enforcement are implemented; there is no HTML/CSS/JS login or desk UI yet.
- Business workflows and endpoints are not implemented: lots, inspections, splits/rework/packing, final inspections, voids, containment sorts, holds/quarantine, release recording, and dispatch check.
- Dispatch Scanner API-key authentication is not implemented yet.
- Only authentication tests exist; business invariant tests are pending.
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
