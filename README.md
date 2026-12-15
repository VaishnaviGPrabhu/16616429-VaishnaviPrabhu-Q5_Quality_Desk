# Quality Inspection & Scrap Containment Desk

> **Status: initial application foundation implemented.** The FastAPI app starts on port 8080, initializes the SQLite schema and seed data, and exposes `GET /health`. All business workflows (authentication, lots, inspections, voids, containment sorts, dispatch gate, and UI) are still planned and not yet implemented.

## What the Application Will Do

A local quality-desk application for inspecting manufactured lots against part-specific specifications, recording PASS/REWORK/SCRAP/review outcomes, splitting and tracking lots through rework cycles, enforcing quarantine and containment-sort approval, preserving audited voids, and providing a read-only, fail-closed dispatch check for a scanner.

## Main Features

### Implemented foundation
- Python/FastAPI entry point (`app.main:app`) with lifespan-managed SQLite initialization.
- SQLite database creation at `data/quality_desk.db` (override with `QUALITY_DESK_DB`) with WAL mode, foreign keys, busy timeout, and `CHECK` constraints including the six-bucket conservation equation.
- Documented schema tables: `users`, `api_clients`, `part_specs`, `lots`, `inspection_readings`, `reading_voids`, `final_inspections`, `lot_events`, `containment_sorts`.
- Idempotent seed data: three demo users (Deepa, Sanjay, Vikram) with PBKDF2-hashed PINs, and exact part specifications for PN-20417, PN-20533, and PN-20901.
- Basic health endpoint: `GET /health` returns HTTP 200 JSON when SQLite is reachable and fails closed with HTTP 503 if it is not.
- Dependency manifest in `requirements.txt` and database files ignored by `.gitignore`.

### Planned business features (not implemented yet)
- Exact-decimal classification and review-required handling for suspicious/implausible or unspecified values.
- Lot intake, inspection readings, final-inspection results, parent/child genealogy, rework child lots (cycles 1 and 2 only), and mandatory terminal SCRAP after cycle 2.
- Six-bucket quantity conservation enforcement across inspections, splits, packing, release recording, voids, and scrap.
- Automatic quarantine on two consecutive valid SCRAP readings or final-inspection failure, with affected-only propagation.
- Preserved eligibility for previously verified and packed `GOOD_PACKED` sub-lots.
- 100% containment-sort workflow with Quality Head approval and audit trail.
- Audited voiding with preserved original readings, mandatory reasons, and safe-reversal restrictions.
- Demo PIN login/sessions, Dispatch Scanner API-key auth and `GET /dispatch/check/{lot_id}`, and the HTML/CSS/vanilla JS desk UI.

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
├── requirements.txt    # Pinned FastAPI/Uvicorn dependencies
├── app/
│   ├── __init__.py     # Application package marker
│   ├── config.py       # Project root, port 8080, and SQLite path configuration
│   ├── db.py           # Connection pragmas, schema initialization, reference seeding
│   ├── main.py         # FastAPI entry point and GET /health endpoint
│   ├── schema.sql      # Documented SQLite entities, constraints, and indexes
│   └── security.py     # PBKDF2 PIN hashing/verification helpers
└── data/
    └── quality_desk.db # Generated locally on first startup; ignored by Git
```

No business endpoints, HTML/CSS/JS frontend, or automated test suite exists yet.

## Prerequisites

- Windows with PowerShell
- Python 3.11+ with `pip` and the `venv` module (local verification used Python 3.11.3)
- A modern web browser if you want to open API docs in a browser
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

If `python` is not on `PATH`, use the Python launcher (for example `py -3.11 -m venv .venv`) and then run the remaining commands with `.\.venv\Scripts\python.exe` in place of `python`.

### Run on port 8080

With the virtual environment activated:

```powershell
python -m uvicorn app.main:app --host 127.0.0.1 --port 8080
```

The app is served at `http://127.0.0.1:8080` (also `http://localhost:8080`). Stop it with `Ctrl+C`. FastAPI's interactive API docs are available at `http://127.0.0.1:8080/docs` while the server runs.

On startup the app creates `data/quality_desk.db` if missing, applies `app/schema.sql`, and idempotently seeds the three demo users and part specifications. Set the optional `QUALITY_DESK_DB` environment variable to point at a different local SQLite file path.

### Verify it works

In a second PowerShell window, while the server is running:

```powershell
Invoke-WebRequest -Uri "http://127.0.0.1:8080/health" -UseBasicParsing
```

Expected result: HTTP `200` with JSON body `{"status":"ok","database":"ok"}`.

You can also verify the generated database exists:

```powershell
Test-Path ".\data\quality_desk.db"
```

Expected result: `True`. The database is created locally and ignored by Git.

## Demo Login (Planned — Not Yet Implemented)

No login page or session handling exists yet. Once implemented, the planned login flow is: open `http://localhost:8080`, enter the user's name and demo PIN, and receive a server-verified, HTTP-only session. PINs are stored hashed in the `users` table; authorization will always be checked server-side.

| User | Role | Demo PIN | Planned access summary |
|---|---|---|---|
| Deepa | Inspector | `1111` | Create lots; record readings/final inspections; split/rework; record/complete 100% sorts; void her own readings with reason. Cannot approve sorts, void others' readings, pack, manage holds, record release, or use the dispatch check. |
| Sanjay | Production Lead | `2222` | Create lots; split/rework; pack `GOOD_PACKED`; record external release. Cannot inspect, sort, void, or manage holds/quarantine. |
| Vikram | Quality Head | `3333` | Record readings/final inspections; pack; record/complete/approve sorts; void any reading with reason; manage holds/quarantine; resolve reviews. Cannot record external release. |
| Dispatch Scanner | API client (read-only) | Not a PIN user | API-key authenticated; only `GET /dispatch/check/{lot_id}`. Not a Dispatcher account. |

These are local assessment demo credentials, not production authentication. The PINs above are the demo values; only hashed values are stored in SQLite.

## Dispatch Scanner API Key (Planned — Not Yet Implemented)

- The Dispatch Scanner will authenticate with an API key sent in the `X-API-Key` header with read-only scope limited to `GET /dispatch/check/{lot_id}`. It will not use a PIN login and cannot call write endpoints.
- No scanner key or authentication endpoint is implemented yet. The `api_clients` table exists in the schema for a future hashed `dispatch:check` client record; the exact configuration variable/loading mechanism is pending implementation.
- **Never commit a real key.** `.gitignore` excludes `.env` and `.env.*` (except `.env.example`), so `.env` is the private local file and `.env.example` is the tracked, empty placeholder. A local setup step is:

```powershell
Copy-Item .env.example .env
```

Set any future scanner key only in `.env` (using the variable name defined during implementation) or in a process-scoped environment variable. Do not place real keys in `README.md`, `PROMPTS.md`, source files, screenshots, or commits, and do not expose the check endpoint publicly.

## How to Run Tests

No automated tests or test framework exist yet; no test command can be run. The foundation was verified manually with the health-check commands above. When automated tests are added, the exact test command and prerequisites will be documented here. Planned tests cover schema/conservation constraints, classification boundaries, review-required/`250.04` handling, rework cycles and terminal SCRAP, both quarantine triggers, packed-good preservation, containment-sort approval, audited voids, and fail-closed dispatch checks.

## Current Limitations and Deferred Features

**Current limitations**
- Only the initial foundation exists: FastAPI app startup, SQLite schema/seed initialization, and `GET /health`. No authentication/sessions, lot/inspection/void/sort/quarantine/dispatch business endpoints, static frontend, or tests exist yet.
- The schema and seed data are ready, but no business-rule validation beyond database constraints is implemented.
- Demo login, scanner API-key authentication, and frontend screens are not runnable yet.
- Open assumptions requiring stakeholder confirmation remain listed in `ASSUMPTIONS.md §10` (plausibility thresholds, final-inspection criteria, role details, sort-approval scope, scanner key details, and others).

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
