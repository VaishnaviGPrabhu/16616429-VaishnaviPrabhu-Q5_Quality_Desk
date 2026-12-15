# ASSUMPTIONS.md — Quality Inspection & Scrap Containment Desk (Question 5)

This document records interpretation decisions where the requirements leave room for ambiguity, plus what is included in the initial 90-minute implementation. All rule constants (measurement bands, max rework cycles) are server-side and configurable.

## 1. Conflicting or Ambiguous Stakeholder Requirements

| # | Tension / ambiguity | Decision |
|---|---|---|
| 1 | "Two consecutive SCRAP readings quarantine" vs. implausible readings such as `250.04` must not be treated as real scrap | Out-of-envelope readings are stored as `SUSPICIOUS`, never counted as SCRAP for the trigger, and place the lot `ON_HOLD` pending supervisor resolution. Only valid SCRAP readings count. |
| 2 | "No quarantined quantity may be dispatched" vs. parts already verified and shipped before quarantine | Previously dispatched parts stay recorded as `released_pass_qty`, are never re-quarantined or recalled by the system, and are reported separately from `available_pass_qty`. Quarantine only blocks on-hand unreleased quantities. |
| 3 | "Void an erroneous reading" vs. "retain the original reading and audit reason" | Void is a **soft void**: the reading row is never deleted or overwritten. It is marked invalid, and a `reading_voids` audit row stores the original value, classification, quantity, actor, timestamp, and mandatory reason. |
| 4 | "Maximum two rework cycles" vs. splitting lots could reset a cycle counter | Rework cycle is a property of the lot's lineage path, inherited from parent on split/rework creation. Splitting never resets the cycle count. |
| 5 | Auto-quarantine must be safe vs. supervisors need a way out of a false trigger | An automatic two-SCRAP quarantine is cleared only by voiding a triggering SCRAP reading with an audited reason so the two-consecutive rule no longer holds. A free-form "release anyway" override is not provided in the initial version. Manually placed holds can be released by a supervisor with a reason. |
| 6 | Voiding may reverse quantity that has already left the lot | A void is rejected if the affected quantity has already been split to a child lot, reworked, or released by dispatch and is no longer in the lot bucket the reading populated. The supervisor must handle the child/dispatch record instead. This prevents negative buckets and retroactive quantity creation. |
| 7 | No numeric tolerance bands or measurement unit were supplied in the available requirements | The 100 mm nominal dimension and bands in `DESIGN.md §5` are assumed defaults. They are centralised constants so real spec limits can replace them without schema changes. |
| 8 | Role-based access vs. no authentication provider | The assessment runs locally; roles come from a seeded user table and a simple role/user selector (header or session). Server-side role checks are authoritative. Real auth is deferred. |

## 2. Previously Verified and Released Good Parts

- A valid PASS reading moves quantity from `uninspected_qty` to **`available_pass_qty`** (verified good, unreleased).
- Only a successful dispatch moves quantity from `available_pass_qty` to **`released_pass_qty`**.
- The two buckets are always stored and displayed separately, satisfying the requirement to distinguish released from unreleased good quantity.
- If a lot is quarantined later, `released_pass_qty` is not decremented, re-quarantined, or recalled by the system. It remains visible as release history tied to the lot and its dispatch record.
- Dispatch can only ever consume `available_pass_qty`; it can never re-dispatch `released_pass_qty`.

## 3. Suspicious Readings (e.g., 250.04)

- Plausible measurement envelope is assumed to be `90.00–110.00 mm` for the nominal 100 mm feature.
- `250.04` is outside the envelope and is therefore classified `SUSPICIOUS`, not SCRAP.
- On capture:
  - The reading is stored with `is_suspicious = true`, `classification = SUSPICIOUS`, and remains invalid for disposition.
  - No quantity moves; `uninspected_qty` is unchanged.
  - The lot status becomes `ON_HOLD` (a stricter `QUARANTINED` status is never downgraded to `ON_HOLD`).
  - An audit event is written.
- Resolution (QUALITY_SUPERVISOR only, reason mandatory):
  - **Void** the reading via the audited void flow (most common: decimal/transcription or sensor error), which clears the hold if no other hold remains; or
  - **Confirm and reclassify** the reading into PASS/REWORK/SCRAP if the measurement is verified as genuine. This applies the quantity movement and quarantine-counter evaluation at confirmation time and writes an audit event preserving the original measured value.
- A suspicious reading is excluded from the "two consecutive valid SCRAP" sequence whether pending, voided, or reclassified. A later confirmed SCRAP counts at the position of its confirmation in the valid sequence.

## 4. Counting Consecutive SCRAP Readings

- Counting is per lot, over that lot's **valid readings in `sequence_no` order**.
- A reading counts only if it is not voided, not suspicious/unresolved, and has `classification = SCRAP`.
- Voided readings are excluded from the sequence (treated as if never recorded). Suspicious/unresolved readings do not count as SCRAP and do not break a streak on their own; however, the lot is `ON_HOLD` while they are unresolved so no further readings or dispatch proceed until resolved.
- A valid **PASS or REWORK** reading resets the consecutive-SCRAP counter to zero because it breaks the run of consecutive SCRAP outcomes.
- **Two consecutive valid SCRAP readings on the same lot** trigger automatic quarantine in the same transaction as the second SCRAP reading.
- Readings are never pooled across sibling lots or across parent/child lots; each lot has its own streak. Quarantine of a parent propagates to children as a separate containment action (Section 5).

## 5. Quarantine Effect on Existing Child Lots

- When any lot is quarantined (automatic, manual, or inherited), the service walks its descendant lots and quarantines every descendant that still has on-hand, unreleased quantity: `uninspected_qty > 0`, `available_pass_qty > 0`, or `rework_qty > 0`.
- Each affected descendant gets `status = QUARANTINED` and `quarantine_reason = PROPAGATED_FROM_PARENT:<parent lot_code>` (unless already quarantined for a stronger/earlier reason), plus a `QUARANTINE_PROPAGATED` audit event.
- Descendants with only `released_pass_qty` and/or `scrap_qty` are not modified: nothing in them is dispatchable anyway, and their release history must stay intact.
- No new child lots may be created from a `QUARANTINED` or `ON_HOLD` lot, so future children cannot bypass containment.
- Quarantine propagates downward only, never upward to a parent.
- If a parent's automatic quarantine is later removed by voiding a triggering reading, descendants already quarantined by propagation remain quarantined until a supervisor releases each one with a written reason. This is conservative and auditable.

## 6. Maintaining Quantity Conservation

- Every lot stores integer quantities and must always satisfy:
  `total_qty = uninspected_qty + available_pass_qty + released_pass_qty + rework_qty + scrap_qty`
- Every mutation is expressed as a transfer between buckets (inspection, dispatch, void reversal) or a paired move between parent and child (split), inside one SQLite transaction with `BEGIN IMMEDIATE`.
- Transfers that would make a source bucket negative are rejected before any write.
- Before commit, the service re-checks the invariant for every lot touched by the transaction; any mismatch rolls back the whole transaction (HTTP 409/500), and dispatch fails closed.
- A split reduces the parent's `total_qty` and source bucket by `q` and creates/credits the child with `total_qty = q` in the same bucket, so system-wide physical quantity across the genealogy is unchanged. Zero-quantity parent ledger rows remain for genealogy and release/scrap history.
- Splits are all-or-nothing with the parent/child rows and `SPLIT` events. Quantities are non-negative integers; fractional quantities are not modelled.

## 7. Counting Rework Cycles

- Incoming lots start at `rework_cycle = 0`.
- Creating a rework lot from a parent of cycle `n` creates the child at `n + 1`. The first rework pass is cycle 1, the second is cycle 2.
- **Maximum two rework cycles**: a lot at `rework_cycle >= 2` cannot create another rework lot; rework is blocked and the remaining rework quantity must be scrapped or otherwise dispositioned by a supervisor.
- Splitting a rework lot for genealogy or PASS/SCRAP separation does not reset or increment the cycle; the child inherits the parent's `rework_cycle`. Only converting REWORK quantity into a rework child increments it.
- Cycle count is validated against the parent (and root lineage) at creation time, not by client-supplied values.

## 8. Initial Implementation Scope vs. Deferred

### Included in the initial 90-minute implementation
- FastAPI app on port 8080 serving static HTML/CSS/vanilla JS desk UI.
- SQLite schema with foreign keys, WAL mode, busy timeout: users, lots, inspection_readings, reading_voids, lot_events, dispatch_requests.
- Seeded users for the three roles and a role selector for local use; server-side permission checks.
- Lot creation/list/detail, inspection reading capture with classification bands, quantity bucket transfer, and conservation check.
- Suspicious-measurement detection (out-of-envelope, e.g., 250.04) -> `SUSPICIOUS` + `ON_HOLD`, no quantity movement; supervisor void or confirm/reclassify with reason.
- Automatic quarantine on two consecutive valid SCRAP readings per lot, with audit event.
- Audited supervisor void preserving original reading and mandatory reason, with safe quantity reversal.
- Lot split to child lots with parent-child genealogy and rework cycle limit (max 2).
- Quarantine propagation to existing descendants that hold unreleased quantity.
- Dispatch API (`POST /api/dispatch`) with fail-closed checks and separate `available_pass_qty` / `released_pass_qty` tracking; denial reasons recorded.
- Basic UI views: lots list/detail, inspection form, reading history, quarantine/void actions, dispatch panel, genealogy display.
- Basic automated tests for the core invariants if time remains.

### Deferred (not in the initial version)
- Real authentication, SSO, password management, and user administration.
- Manual "release anyway" override of automatic two-SCRAP quarantine.
- Recall/retroactive containment of already released parts.
- Partial/multi-level void reversal after split or dispatch (such voids are rejected).
- Idempotency-key handling for dispatch retries beyond transaction safety (nice-to-have).
- Per-product measurement specifications, units, and tolerance configuration UI.
- Physical warehouse/scrap segregation, printing labels, barcode scanning, pagination/filtering at scale.
- Multi-process/high-concurrency deployment tuning beyond SQLite's write serialization.
