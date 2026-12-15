# DESIGN.md — Quality Inspection & Scrap Containment Desk (Question 5)

## 1. System Architecture and Components

### Overview
A local, server-rendered-friendly web application (single FastAPI service + static frontend) for recording inspection outcomes, managing lot genealogy, enforcing containment rules, and safely gating dispatch.

### Components
- **FastAPI backend (port 8080)**
  - REST JSON API for lots, inspections, voids, quarantine actions, and dispatch.
  - Business-rule enforcement (classification validation, quarantine triggers, rework limits, quantity conservation, fail-closed dispatch).
  - Transactional service layer (SQLite) with explicit domain errors.
- **SQLite database (local file, e.g., `app.db`)**
  - Source of truth for lots, inspection readings, quantity ledger/events, void audits, and dispatch records.
  - Foreign keys enabled (`PRAGMA foreign_keys=ON`).
- **Frontend (HTML/CSS/vanilla JS)**
  - Single-page desk UI served by FastAPI static files.
  - Screens/sections: lot queue & details, record inspection, split/genealogy view, quarantine/void actions (role-gated), dispatch request/result.
  - Uses fetch() against API; displays server-side validation and rule failures.
- **Audit/logging (application-level)**
  - Immutable audit rows for voids, quarantine state changes, dispatch decisions, and lot splits.
  - Server logs for operational errors (no sensitive mutation without DB record).

### Runtime / Deployment
- Local process: `uvicorn` serving API + static frontend on `http://localhost:8080`.
- No external services. SQLite chosen for assessment realism and transactional integrity.

## 2. Database Entities and Relationships

### Core entities
1. **users** (minimal local auth stub / selectable actor for assessment)
   - `id` (PK), `name`, `role` (`INSPECTOR`, `QUALITY_SUPERVISOR`, `DISPATCHER`), `active`.
   - Used for attribution and permission checks (simple header/session stub; see Assumptions).

2. **lots**
   - `id` (PK), `lot_code` (unique), `parent_lot_id` (FK -> lots.id, nullable), `root_lot_id` (FK -> lots.id), `source_type` (`INCOMING`/`REWORK`/`SPLIT`), `rework_cycle` (int, 0-2), `status` (`OPEN`, `ON_HOLD`, `QUARANTINED`, `CLOSED`), `total_qty` (int), `available_pass_qty` (int, unreleased verified good), `released_pass_qty` (int, previously dispatched verified good), `rework_qty` (int), `scrap_qty` (int), `uninspected_qty` (int), `quarantine_reason` (nullable), `created_at`, `updated_at`.
   - Represents a physical quantity container. Parent-child links form genealogy.

3. **inspection_readings**
   - `id` (PK), `lot_id` (FK), `inspector_user_id` (FK), `sequence_no` (per-lot monotonic), `measured_value` (numeric), `classification` (`PASS`, `REWORK`, `SCRAP`, `SUSPICIOUS`), `is_valid` (bool; false when voided/superseded), `is_suspicious` (bool), `quantity` (int, default 1), `notes` (nullable), `created_at`.
   - Immutable measurement record; classification drives quantity movement. `SUSPICIOUS` readings do not move quantity to pass/rework/scrap until resolved.

4. **reading_voids** (audit)
   - `id` (PK), `reading_id` (FK, unique), `voided_by_user_id` (FK), `reason` (required text), `original_measured_value`, `original_classification`, `original_quantity`, `created_at`.
   - Preserves original reading data and reason; the reading row remains (marked invalid/voided) for traceability.

5. **lot_events** (quantity/audit ledger)
   - `id` (PK), `lot_id` (FK), `event_type` (`CREATED`, `INSPECTED`, `SPLIT`, `QUARANTINED`, `QUARANTINE_PROPAGATED`, `VOIDED`, `DISPATCH_APPROVED`, `DISPATCH_DENIED`), `actor_user_id` (FK nullable), `details_json`, `created_at`.
   - Append-only trace of business-significant actions.

6. **dispatch_requests**
   - `id` (PK), `lot_id` (FK), `requested_qty` (int), `requested_by_user_id` (FK), `status` (`APPROVED`, `DENIED`), `denial_reason` (nullable), `created_at`.
   - Records fail-closed dispatch decisions.

### Relationships
- `lots.parent_lot_id -> lots.id` (self-referential genealogy; one parent, many children).
- `lots` 1-to-many `inspection_readings`.
- `inspection_readings` 1-to-0..1 `reading_voids`.
- `lots` 1-to-many `lot_events` and `dispatch_requests`.
- `users` 1-to-many readings/voids/dispatches/events.

### Quantity conservation invariant (schema + service)
For every lot at all times:
`total_qty = uninspected_qty + available_pass_qty + released_pass_qty + rework_qty + scrap_qty`.
- All quantities are non-negative integers.
- Splits move quantities from parent to child lots; parent totals are reduced by the moved amount (or parent is closed) so global physical quantity is conserved across the genealogy.
- Dispatch moves quantity only from `available_pass_qty` to `released_pass_qty` (no quantity creation/destruction).

## 3. User Roles and Permissions

| Capability | Inspector | Quality Supervisor | Dispatcher |
|---|---:|---:|---:|
| View lots, readings, genealogy, audit trail | Yes | Yes | Yes |
| Create lot / register incoming lot | Yes | Yes | No |
| Record inspection reading (PASS/REWORK/SCRAP) | Yes | Yes | No |
| Flag/record suspicious measurement | Yes | Yes | No |
| Resolve suspicious reading (confirm/void) | No | Yes | No |
| Void a reading (with reason) | No | Yes | No |
| Create rework/split child lot | Yes | Yes | No |
| Place/release quarantine (manual release only with justification) | No | Yes | No |
| Request/execute dispatch | No | No | Yes |
| View dispatch decisions | Yes | Yes | Yes |

**Permission enforcement:** API checks role per endpoint (role provided by a simple dev auth selector/header for the assessment). UI hides unauthorized actions but server is authoritative.

## 4. Inspection Workflow

1. **Lot intake**: Inspector creates a lot with `lot_code` and `total_qty`; quantities start as `uninspected_qty = total_qty`.
2. **Measurement capture**: Inspector records a reading (measured value + quantity, default 1). System evaluates plausibility and classification rules.
3. **Classification outcome**:
   - Valid PASS/REWORK/SCRAP: system records reading, decrements `uninspected_qty`, increments the matching bucket.
   - Suspicious reading: system records as `SUSPICIOUS` (invalid for disposition), does not move quantity; supervisor must resolve.
4. **Containment checks (after each valid reading)**: system evaluates consecutive-valid-SCRAP rule; if triggered, lot is quarantined automatically.
5. **Disposition / split**:
   - PASS quantity remains in lot as `available_pass_qty` (eligible for dispatch only if lot not quarantined and rules pass).
   - REWORK quantity may be moved to a rework child lot (consuming parent's `rework_qty`) subject to rework-cycle limit.
   - SCRAP quantity remains recorded as scrap (non-dispatchable); physical segregation is represented by status/bucket.
6. **Void (supervisor only)**: erroneous reading is voided with reason; original reading retained. Quantity effects of a previously valid reading are reversed by a compensating ledger transaction and counters are recalculated/adjusted atomically.
7. **Dispatch**: Dispatcher requests dispatch of available pass quantity; API performs fail-closed checks and records approval/denial.

## 5. PASS, REWORK and SCRAP Classification

### Measurement bands (configurable constants)
- **Spec PASS range:** `99.50 – 100.50 mm` (inclusive) for the nominal 100 mm dimension used in the scenario.
- **REWORK range:** measurable but out of PASS, within repairable bounds `99.00–99.49` or `100.51–101.00`.
- **SCRAP range:** outside repairable bounds but within plausible measurement envelope `>= 90.00 and < 99.00` or `> 101.00 and <= 110.00`.
- **SUSPICIOUS:** outside plausible envelope (e.g., `250.04`), non-numeric/absurd, or flagged by operator; cannot be auto-applied as PASS/REWORK/SCRAP.

### Rules
- PASS: quantity becomes verified good (`available_pass_qty`) but **not released** until dispatched.
- REWORK: quantity becomes `rework_qty`; may only be processed via a rework child lot within cycle limits.
- SCRAP: quantity becomes `scrap_qty`; never dispatchable.
- Classification is stored on the reading; only **valid, non-voided, non-suspicious** readings affect inventory and quarantine counters.

## 6. Lot Splitting and Parent-Child Genealogy

- A lot may be split when it contains mixed outcomes (common case: some PASS, some REWORK/SCRAP, or rework sub-batch).
- **Split operation** creates a child `lots` row with `parent_lot_id` set, `root_lot_id` inherited, and an explicit `source_type`/`rework_cycle`.
- The quantity moved to the child is deducted from the corresponding parent bucket and from parent `total_qty` (parent becomes a lineage/container record). The child receives `total_qty = moved_qty` and the matching bucket populated.
- Genealogy is queryable as a tree from `root_lot_id` / `parent_lot_id`.
- Constraints:
  - Cannot split more than available bucket quantity.
  - Cannot create a REWORK child if it would exceed max rework cycles.
  - Cannot split or create a child lot from a `QUARANTINED` or `ON_HOLD` parent (prevents bypassing containment).
  - Splits inherit the parent's `rework_cycle`; only converting REWORK quantity into a rework child increments it.
  - Every split writes a `lot_events` record with before/after quantities.

## 7. Quantity Conservation

Conservation is enforced at three levels:
1. **Domain validation**: every mutation computes new bucket values and rejects any operation that would make totals negative or inconsistent.
2. **Transactional check**: mutation + audit/event rows commit in one SQLite transaction; on failure, rollback.
3. **Invariant assertion**: service re-reads/writes the lot row and verifies `total_qty == sum(buckets)` before commit.

**Global conservation across split:** when moving `q` from parent to child, perform `parent.total_qty -= q; parent.bucket -= q; child.total_qty += q; child.bucket += q` in the same transaction. No dispatch or scrap operation deletes physical quantity from the record; it only changes state/bucket.

## 8. Rework Cycle Restrictions

- `rework_cycle` starts at 0 for incoming lots.
- Creating a REWORK child lot increments cycle: `child.rework_cycle = parent.rework_cycle + 1`.
- **Maximum 2 rework cycles permitted**: a lot with `rework_cycle >= 2` cannot produce another REWORK child lot (rework quantity must be scrapped or held for disposition per supervisor process; the system blocks further rework creation).
- Cycle count is tracked on the lot and inherited through lineage (`root_lot_id`), preventing reset by splitting.
- Re-inspection after rework is recorded on the child lot; PASS on a rework child becomes `available_pass_qty` only if not quarantined.

## 9. Automatic Quarantine Rules

- Trigger: **two consecutive valid SCRAP readings** for the same lot (by `sequence_no`).
- "Valid" means: `is_valid = true`, not voided, not suspicious/unresolved, and classification is `SCRAP`.
- Evaluation runs inside the same transaction as reading insertion.
- On trigger:
  - Set lot `status = QUARANTINED`, record `quarantine_reason` (e.g., `TWO_CONSECUTIVE_VALID_SCRAP_READINGS`).
  - Write `QUARANTINED` lot event with triggering reading IDs.
  - Block dispatch of all unreleased quantities on the lot.
- Clearing quarantine:
  - **Automatic two-SCRAP quarantine:** only cleared when a supervisor voids a triggering SCRAP reading (with audited reason), after which the consecutive-SCRAP rule is recomputed and the lot returns to `OPEN` only if the trigger no longer holds. There is no free-form "release anyway" override.
  - **Manual quarantine:** placed by a supervisor; may be released by a supervisor with a mandatory reason.
  - **Propagated quarantine:** remains until a supervisor releases each affected descendant with a mandatory reason, even if the parent's quarantine is later lifted.
  - Every hold/release writes a `lot_events` record with actor and reason.

## 10. Handling of Suspicious Measurements and Audited Void Operations

### Suspicious measurements (e.g., 250.04)
- On input, the API validates the measurement against the plausible envelope.
- A value like `250.04` for a 100 mm nominal feature is classified as **SUSPICIOUS** (out of plausible range), not as SCRAP.
- System behavior:
  - Stores the reading with `is_suspicious=true`, `classification='SUSPICIOUS'`, `is_valid=false` for disposition.
  - Does **not** move `uninspected_qty` to scrap/rework/pass.
  - Marks lot `ON_HOLD` (or keeps existing stricter hold) pending supervisor review; creates an audit event.
  - Supervisor may: (a) **Void** the reading with reason (e.g., transposed decimal / sensor error), or (b) **Confirm and reclassify** with reason if truly measured (rare) — confirmation requires supervisor and creates an auditable correction event; only then may it affect disposition/quarantine counters.
- Suspicious readings are never counted as "valid SCRAP readings" for the auto-quarantine trigger.

### Audited void operations
- Only QUALITY_SUPERVISOR may void.
- Void requires non-empty `reason`.
- Void action:
  - Creates `reading_voids` row capturing original value/classification/quantity, actor, timestamp.
  - Marks reading `is_valid=false`, `voided_at`/status indicator set (reading row retained).
  - Atomically reverses any quantity effects previously applied by that reading (moves quantity back to `uninspected_qty`).
  - Void is rejected (409, no changes) if the affected quantity is no longer in that lot's bucket because it was split to a child, reworked, or released by dispatch. This prevents negative buckets and retroactive recall.
  - Recomputes consecutive-valid-SCRAP state from remaining valid readings; automatic quarantine is cleared only if the trigger no longer holds.
- Original reading is never deleted or overwritten.

## 11. Quarantine Propagation to Child Lots

- When a lot becomes quarantined, propagation applies to **existing child lots that contain unreleased/unverified on-hand quantity** and to any future children.
- Propagation rule (transactional):
  - Find descendant lots (`parent_lot_id` chain / `root_lot_id`) where `available_pass_qty > 0 OR rework_qty > 0 OR uninspected_qty > 0`.
  - Mark those descendants `QUARANTINED` with reason `PROPAGATED_FROM_PARENT:<lot_code>` unless already quarantined/closed-scrap.
  - Do **not** alter `released_pass_qty` (already dispatched good parts) or `scrap_qty`; these remain recorded for traceability.
- Rationale: previously released good parts are physically gone but must remain distinguishable; unreleased quantities are fail-closed.
- If a child lot has only `released_pass_qty` and/or `scrap_qty` and no on-hand quantity (`uninspected_qty = available_pass_qty = rework_qty = 0`), its status is not changed: nothing in it is dispatchable because dispatch can only consume `available_pass_qty`, and its release history is preserved.
- Propagation is downward only (descendants), never to a parent or sibling. No new child lots can be created from a held or quarantined lot.

## 12. Dispatch API and Fail-Closed Behaviour

### Endpoint
`POST /api/dispatch`
Request: `{ "lot_id": "...", "quantity": <int>, "actor_user_id": "..." }`

### Fail-closed checks (all must pass inside a transaction)
1. Actor exists and has `DISPATCHER` role.
2. Lot exists and is locked for update (transaction).
3. Lot status is `OPEN` (not `ON_HOLD`, not `QUARANTINED`, not `CLOSED`).
4. Requested quantity > 0 and <= `available_pass_qty`.
5. No unresolved suspicious readings for the lot.
6. No ancestor (root or parent chain) is `QUARANTINED`; quarantined descendants are already caught by the status check in step 3.
7. Recomputed invariant holds (`total_qty == sum(buckets)`).
8. DB read/write succeeds; any ambiguity, missing data, or failed check => deny.

### Behavior
- **Pass:** atomically decrement `available_pass_qty`, increment `released_pass_qty`, write `dispatch_requests` APPROVED and `lot_events` DISPATCH_APPROVED, commit.
- **Fail:** do not mutate quantities. Write `dispatch_requests` DENIED with reason when possible; if the DB cannot safely record the denial, return 503/500 and log. API response indicates denial and reason. Default is **deny**.
- Idempotency key (optional, included if time allows) prevents double-dispatch on retry.

## 13. Concurrency and Transaction Handling

- **SQLite configuration:** `foreign_keys=ON`, `WAL` mode for better read concurrency, `busy_timeout` set.
- **Transaction boundary:** each business command (record reading, void, split, quarantine, dispatch) runs in a single service-layer transaction (`BEGIN IMMEDIATE` for write commands) to avoid write-write races.
- **Row locking pattern:** read lot row at transaction start and revalidate before commit; for SQLite this is serialized by write transaction. Service uses `SELECT ...` followed by guarded update in same transaction.
- **Optimistic guard:** updates include `WHERE id=? AND updated_at=?` (or status/quantity preconditions) to detect concurrent mutation; on conflict return 409.
- **Idempotency:** dispatch accepts an optional client idempotency key; unique constraint prevents duplicate approval.
- **Atomic side effects:** reading insert, quantity mutation, quarantine trigger, and audit/event rows commit together or not at all.
- **Fail-closed on concurrency errors:** lock timeout / serialization failure results in no dispatch/quantity change and a clear retryable error.

## 14. Priorities for a Realistic 90-Minute Implementation

### Must-have (first 60 minutes)
1. **DB schema + seed roles**: lots, readings, voids, dispatch_requests, lot_events; FK on.
2. **Lot creation and listing/detail API + basic UI**.
3. **Record inspection reading** with PASS/REWORK/SCRAP classification and quantity bucket updates.
4. **Quantity conservation checks** on every mutation.
5. **Suspicious measurement detection** (250.04-style out-of-envelope) -> hold, no auto-SCRAP.
6. **Auto-quarantine** on two consecutive valid SCRAP readings.
7. **Dispatch API with fail-closed checks** (role, status, quantity, quarantine).
8. **Minimal audit trail** for readings/dispatch/quarantine.

### Should-have (next 20 minutes)
9. **Supervisor void with reason** and quantity reversal (original preserved).
10. **Lot split/genealogy** for rework child lots + rework cycle limit (max 2).
11. **Quarantine propagation** to existing child lots (unreleased qty only).
12. **Role-gated UI controls** and clear error messages.

### Nice-to-have (last 10 minutes / defer if needed)
13. Idempotency key for dispatch.
14. Manual quarantine release workflow with supervisor justification.
15. Richer genealogy visualization and filtering.
16. Automated tests for invariants (conservation, quarantine trigger, fail-closed dispatch).

### Explicit deferrals
- Real authentication/SSO; use role selector/dev header.
- Multi-station concurrency beyond SQLite transaction safety.
- Complex measurement specs per product/feature; use configured constants.
- Full recall/physical warehouse integration.
