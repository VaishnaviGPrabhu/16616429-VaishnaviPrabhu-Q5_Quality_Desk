# DESIGN.md — Quality Inspection & Scrap Containment Desk

## 1. Architecture and Stack
- Local **Python / FastAPI** app on port **8080** serving a static **HTML/CSS/vanilla JS** desk UI and JSON API; no external services.
- **SQLite** is the source of truth (foreign keys ON, WAL mode, busy timeout). Writes use one `BEGIN IMMEDIATE` transaction; the dispatch check is read-only.
- Modules: PIN/API-key auth, exact-decimal classification, lot inventory/genealogy, containment/quarantine/propagation/sort approval, audited void, read-only dispatch gate.

## 2. Users and Authorization
| User | Role / Credential | Permissions |
|---|---|---|
| Deepa | Inspector, PIN `1111` | Create lots; record readings/final inspections; split/rework; record/complete 100% sorts; void **own** readings (reason required). Cannot approve sorts, void others' readings, pack, manage holds, record release, or use dispatch check. |
| Sanjay | Production Lead, PIN `2222` | Create lots; split/rework; pack `GOOD_PACKED`; record external release. Cannot inspect, sort, void, or manage holds/quarantine. |
| Vikram | Quality Head, PIN `3333` | Record readings/final inspections; pack; record/complete/approve/reject sorts (approval requires reason and clears quarantine); void any reading (reason required); place holds/quarantine; release non-quarantine `ON_HOLD`; resolve reviews. Cannot record external release. |
| Dispatch Scanner | API key (read-only) | Only `GET /dispatch/check/{lot_id}`; not a PIN user or Dispatcher account. |

- PINs hashed/server-verified; HTTP-only sessions; roles server-side. Scanner uses `X-API-Key`; no other endpoint accepts it.
- **Void:** Deepa may void only her recorded readings; Vikram any; Sanjay cannot. Mandatory reason; original retained; actor/reason/timestamp audited. Voiding **never clears `QUARANTINED`** or replaces sort approval.
- **Rework ceiling:** no role creates a cycle-3 child or overrides/defers terminal SCRAP.

## 3. Part Specifications and Classification
Exact decimal millimetres against the lot's `part_number`; listed intervals are inclusive.

| Part | Nominal | PASS | REWORK | SCRAP | Review-required (no invented disposition) |
|---|---|---|---|---|---|
| PN-20417 | 25.000 ± 0.015 | 24.985–25.015 | 24.960–24.984 | < 24.960 or > 25.015 | Unmatched/invalid/implausible (e.g., `250.04`) |
| PN-20533 | 42.000 ± 0.020 | 41.980–42.020 | 42.021–42.080 | < 41.980 (Auto-SCRAP) | > 42.080, gaps, invalid/implausible |
| PN-20901 | Not stated | 0.000–0.030 | 0.031–0.060 | > 0.060 | < 0.000, unmatched/invalid, or flagged suspicious |

- **Precedence:** validity/plausibility guard (`ASSUMPTIONS.md §3`) → listed band → unlisted region (`REVIEW_REQUIRED`: `SUSPICIOUS` or `UNSPECIFIED_REGION`). `REVIEW_REQUIRED` moves no quantity, sets `ON_HOLD`, and blocks processing until resolved.
- Readings consume the inspectable input (`uninspected_qty` for `INCOMING`, `rework_qty` for a `REWORK` child). `PASS` → `available_pass_qty`; `REWORK` → `rework_qty` (cycle 0) or remains `rework_qty` (cycle 1); `SCRAP` → `scrap_qty`.
- On a lot at `rework_cycle >= 2`, a REWORK-band result is automatically **terminal SCRAP** (`is_terminal_scrap = true`, `MAX_REWORK_CYCLES_EXCEEDED`) → `scrap_qty`; it counts as a valid SCRAP and is never dispatchable.

## 4. Data Entities and Relationships
- `users` (seeded Deepa/Sanjay/Vikram, hashed PINs), `api_clients` (scanner `dispatch:check` key), `part_specs`.
- `lots`: `parent_lot_id`/`root_lot_id`, `part_number`, `lot_type` (`INCOMING`/`REWORK`/`GOOD_PACKED`), `rework_cycle` 0–2, `quality_status` (`OPEN`/`ON_HOLD`/`QUARANTINED`/`CLOSED`), `quarantine_reason`, six quantity buckets.
- `inspection_readings` (immutable; sequence, exact value, classification, review/terminal-scrap flags, quantity) with 0..1 `reading_voids` (original values, actor, mandatory reason, timestamp); `final_inspections` (`PASS`/`FAIL`, performer, reason/notes on FAIL, timestamp); `containment_sorts` (lot, `affected_qty`, `inspected_qty`, outcome, performer, status, approver/timestamp/reason); append-only `lot_events` audit.
- Relationships: self-referential `lots` tree; lots have many readings/final inspections/sorts/events; reading has 0..1 void. No dispatch-request table. Detailed fields: `ASSUMPTIONS.md §11`.

## 5. Workflows and Business Rules
- **Inspection/splits:** create `OPEN` lot (cycle 0, `uninspected_qty = total_qty`); capture reading/final inspection; classify/move quantity; split REWORK or pack PASS into `GOOD_PACKED`. First REWORK may create cycle-1 child; later REWORK after cycle 1 may create cycle-2; never cycle 3. Child inherits `root_lot_id`/`rework_cycle` (only rework child increments); transfer `q` from parent `total_qty`/source bucket to child. Only `OPEN` lots split/pack; no child from `ON_HOLD`/`QUARANTINED`; audited.
- **Quantity conservation:** `total_qty = uninspected_qty + available_pass_qty + packed_good_qty + released_good_qty + rework_qty + scrap_qty` (non-negative integers; only new incoming lots add system quantity). Example: 100 → 3 REWORK + 97 PASS → rework child 3 (parent 97 PASS, child 3 rework), total 100; packing 97 into `GOOD_PACKED` preserves 100. Every mutation rechecks the invariant transactionally; release moves `packed_good_qty → released_good_qty`.
- **Quarantine triggers (automatic):** (1) last two valid, non-voided, classified readings both SCRAP (PASS/REWORK breaks; REVIEW never counts; per lot; terminal SCRAP counts), in the reading transaction; or (2) explicit final-inspection `FAIL` by Deepa/Vikram with reason/notes and auditable `FINAL_INSPECTION_FAILED`—no invented criteria; PASS does not clear quarantine. Either sets `QUARANTINED`, blocks normal operations, and propagates only to affected descendants (`uninspected_qty > 0 OR available_pass_qty > 0 OR rework_qty > 0`). `GOOD_PACKED` children are **not** quarantined by parent propagation.
- **100% containment-sort approval (clears any quarantine):** record `containment_sorts` with `affected_qty` = current blocked on-hand quantity (`uninspected + available_pass + packed_good + rework`; excludes scrap/released), `inspected_qty = affected_qty` (100%), outcome, performer (Deepa/Vikram), timestamp. Only Vikram approves/rejects with actor, timestamp and mandatory reason in sort and audit trail. Quantities stay blocked until approval; approval revalidates blocked quantity and clears quarantine only if no other review/hold remains (else `ON_HOLD`). Rejection leaves `QUARANTINED`; each affected descendant needs its own approved sort. Manual quarantine clears only this way. **Voiding is separate and never clears quarantine.**
- **Packed-good exception:** previously verified/packed `GOOD_PACKED` sub-lots (e.g., 40 packed good parts while remaining 60 are later quarantined) stay independently dispatch-eligible if `OPEN` and without direct quarantine, final-inspection failure, unresolved review, or independent issue. Direct issues/direct quarantine still block that child. `released_good_qty` is never re-quarantined/recalled; genealogy and quantities remain conserved.
- **Audited void:** safe reversal only; reject 409 if affected quantity moved onward to another bucket/child/packing/release or cannot safely be reversed. Original retained; actor/reason/timestamp audited; reading sequence recomputed.
- **Dispatch gate — `GET /dispatch/check/{lot_id}`:** Scanner API key only; read-only (no writes, inventory/shipment changes, or lot mutation); <50 ms p95, no cached allow. **Fail closed: only `200` with `allowed: true` permits.** Required: valid key/scope; unique lot/spec; lot's own status `OPEN`; `lot_type = GOOD_PACKED`, `packed_good_qty > 0`, `uninspected = available_pass = rework = scrap = 0`; no unresolved review or direct quarantine/independent issue; valid conservation/lineage. Ancestor quarantine alone is **not** a denial. Missing, ambiguous, held, quarantined, unverified, integrity/DB error or timeout denies (codes: `ASSUMPTIONS.md §11`); any non-200/timeout/malformed response means deny. `released_good_qty` is separate history, never dispatchable. Release recording is a separate audited Sanjay action.
- **Concurrency:** split/pack, propagation, quarantine triggers, sort approval/clearance and audit events commit atomically or roll back; concurrent modification returns 409.

## 6. 90-Minute Implementation Priorities
- **Must:** schema + seeded accounts/specs; auth/permissions; exact classification with review + terminal SCRAP; reading buckets + conservation; both quarantine triggers + affected-only propagation + packed-good preservation; 100% sort approval; Deepa-own/Vikram-any audited void; read-only fail-closed dispatch gate.
- **Should:** core desk UI (inspection/final inspection, review/void, split/rework/pack, sort approval, genealogy); manual holds/non-quarantine `ON_HOLD` release; release recording; invariant tests.
- **Deferred:** SSO, released-part recall, WMS/shipping, spec editor, measurement-derived final-inspection criteria. Full scope, edge cases and unresolved assumptions: `ASSUMPTIONS.md`.
