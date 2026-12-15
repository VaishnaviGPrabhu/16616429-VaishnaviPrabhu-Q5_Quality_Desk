# Quality Inspection & Scrap Containment Desk

> **Status: documentation phase only.** No application code, database, frontend, API endpoints, dependency manifest, or tests exist yet. Everything below describes the planned application; setup, run, login, API-key, and test instructions are **not currently executable** end to end.

## What the Application Will Do

A local quality-desk application for inspecting manufactured lots against part-specific specifications, recording PASS/REWORK/SCRAP/review outcomes, splitting and tracking lots through rework cycles, enforcing quarantine and containment-sort approval, preserving audited voids, and providing a read-only, fail-closed dispatch check for a scanner.

## Main Features (Planned)

- Exact-decimal classification for PN-20417, PN-20533, and PN-20901, including review-required handling for suspicious/implausible or unspecified values.
- Lot intake, inspection readings, final-inspection results, parent/child lot genealogy, rework child lots (cycles 1 and 2 only), and mandatory terminal SCRAP after cycle 2.
- Six-bucket quantity tracking with enforced conservation across inspections, splits, packing, release recording, voids, and scrap.
- Automatic quarantine on two consecutive valid SCRAP readings or explicit final-inspection failure, with affected-only propagation to descendants.
- Preserved eligibility for previously verified and packed `GOOD_PACKED` sub-lots even when their parent/root is quarantined.
- 100% containment-sort workflow with Quality Head (Vikram) approval recorded with actor, timestamp, and mandatory reason before quarantine clears.
- Audited voiding with preserved original readings, mandatory reasons, and safe-reversal restrictions.
- Read-only Dispatch Scanner gate: `GET /dispatch/check/{lot_id}`, API-key authenticated, fail-closed, no inventory or lot mutation.
- Role-based demo PIN login for Deepa, Sanjay, and Vikram; append-only audit trail in `lot_events`.
- Core desk UI: lots, inspections, final inspection, reading history, review/void, split/rework/pack, containment-sort approval, holds/quarantine, genealogy, and release recording.

All of the above are planned; none is implemented yet.

## Technology Stack

- Python
- FastAPI
- SQLite (local database; planned WAL mode, foreign keys, and `BEGIN IMMEDIATE` writes)
- HTML, CSS, and vanilla JavaScript (no frontend framework planned)
- Local application on port `8080`; no external services

No application dependencies have been declared yet.

## Project Structure (Current)

Only documentation/configuration files currently exist; there is no application source, database file, frontend, or test suite.

```text
Quality-Desk/
├── .env.example        # Empty placeholder for local environment variables
├── .gitignore          # Ignores .env, .env.* (except .env.example), Python caches, virtualenvs, node_modules
├── APPROACH.md         # Existing assessment working file (no application code)
├── ASSUMPTIONS.md      # Detailed assumptions, edge cases, and unresolved questions
├── DECISIONS.md        # Decision log for this documentation phase
├── DESIGN.md           # Concise architecture and business-rule design
├── PROMPTS.md          # Existing assessment prompt/notes file (no application code)
└── README.md           # This file
```

## Prerequisites

- Windows with PowerShell (for the commands below)
- Python 3 with the `py` launcher (or `python` on `PATH`) and `pip`
- A modern web browser for the planned UI at `http://localhost:8080`
- No Node.js build step is planned (vanilla HTML/CSS/JS frontend)
- No external database server is planned (SQLite is local)

The required Python package manifest and FastAPI entry-point filename have not been created yet; their exact names and install/run commands are pending implementation.

## Setup and Run (Planned — Pending Implementation)

**These instructions are planned and currently incomplete.** No application code or dependency manifest exists, so the FastAPI app cannot be installed or started from this repository yet. The commands below cover the planned local environment; pending steps are marked and use placeholders rather than invented filenames.

### Planned Windows PowerShell setup

```powershell
Set-Location "C:\Users\vaish\Quality-Desk"
py -3 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
```

If the `py` launcher is unavailable, replace `py -3 -m venv .venv` with `python -m venv .venv`.

If PowerShell blocks script activation for the current session only:

```powershell
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
.\.venv\Scripts\Activate.ps1
```

**Pending implementation — dependency installation:** No dependency manifest exists yet. Once implementation declares one, install the declared FastAPI/ASGI dependencies into the activated `.venv` using that manifest. The exact install command and manifest filename will be documented at that point; do not guess undeclared packages.

### Planned run on port 8080

**Pending implementation:** the run command and FastAPI entry-point module/file do not exist yet. The application is planned to listen on `http://localhost:8080`.

Illustrative shape only (angle-bracket placeholders are not real names):

```powershell
python -m <declared-asgi-server> <application-module>:app --host 127.0.0.1 --port 8080
```

Once the app exists, replace the placeholders with the implementation's declared server module and entry point, then open `http://localhost:8080`. Stop the server with `Ctrl+C`. This command has not been verified because the application is not built.

## Demo Login (Planned — Not Yet Implemented)

No login page or session handling exists yet. Once implemented, the planned login flow is: open `http://localhost:8080`, enter the user's name and demo PIN, and receive a server-verified, HTTP-only session. PINs will be stored hashed, and authorization will always be checked server-side.

| User | Role | Demo PIN | Planned access summary |
|---|---|---|---|
| Deepa | Inspector | `1111` | Create lots; record readings/final inspections; split/rework; record/complete 100% sorts; void her own readings with reason. Cannot approve sorts, void others' readings, pack, manage holds, record release, or use the dispatch check. |
| Sanjay | Production Lead | `2222` | Create lots; split/rework; pack `GOOD_PACKED`; record external release. Cannot inspect, sort, void, or manage holds/quarantine. |
| Vikram | Quality Head | `3333` | Record readings/final inspections; pack; record/complete/approve sorts; void any reading with reason; manage holds/quarantine; resolve reviews. Cannot record external release. |
| Dispatch Scanner | API client (read-only) | Not a PIN user | API-key authenticated; only `GET /dispatch/check/{lot_id}`. Not a Dispatcher account. |

These are local assessment demo credentials, not production authentication.

## Dispatch Scanner API Key (Planned — Not Yet Implemented)

- The Dispatch Scanner authenticates with an API key sent in the `X-API-Key` header and has read-only scope limited to `GET /dispatch/check/{lot_id}`. It is not a PIN login and cannot call any write endpoint.
- No key, API client record, or app configuration exists yet. When implemented, the key is planned to be supplied through local configuration/environment or a hashed `api_clients` row (the exact environment variable name and loading mechanism are not yet defined).
- **Never commit a real key.** `.gitignore` already excludes `.env` and `.env.*` (except `.env.example`), so `.env` is the planned private local file and `.env.example` is the tracked, empty placeholder. A planned local setup step is:

```powershell
Copy-Item .env.example .env
```

Then set the scanner API key in `.env` using the variable name defined during implementation, or set an environment variable for the current process only. Do not place the real key in `README.md`, `PROMPTS.md`, source files, screenshots, or commits, and do not expose the check endpoint publicly.

## How to Run Tests (Planned — Pending Implementation)

No test files, test framework, or test command exist yet; nothing can be run or verified. Once implementation adds tests, the exact test command and prerequisites will be documented here. Planned tests cover classification boundaries, review-required/`250.04` handling, quantity conservation, rework cycles and terminal SCRAP, both quarantine triggers, packed-good preservation, containment-sort approval, audited voids, and fail-closed dispatch checks.

## Current Limitations and Deferred Features

**Current limitations**
- Documentation phase only: no FastAPI app, SQLite schema/database, HTML/CSS/JS frontend, API endpoints, dependency manifest, seed data, or tests exist.
- Login, demo PINs, dispatch-check endpoint, and all planned UI/workflows are design-only and not runnable.
- Exact setup-install/run/test commands and entry-point filenames are pending implementation and intentionally not fabricated here.
- Open assumptions requiring stakeholder confirmation are listed in `ASSUMPTIONS.md §10` (including plausibility thresholds, final-inspection criteria, role details, sort-approval scope, and scanner key details).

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
