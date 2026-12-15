# ASSUMPTIONS.md — Quality Inspection & Scrap Containment Desk (Question 5)

The candidate brief is the source of truth for the users, part specifications, business invariants, and the read-only dispatch check. This document records decisions where the brief leaves room for interpretation and what is included in the initial 90-minute implementation. All numeric guards are configurable safety rules, not invented disposition bands.

## 1. Conflict and Ambiguity Decisions

| # | Tension / ambiguity | Decision |
|---|---|---|
| 1 | PN-20417 says above 25.015 is SCRAP, but `250.04` on a 25 mm part is obviously a suspect reading | A plausibility guard runs before band lookup. `250.04` on PN-20417 is `REVIEW_REQUIRED` (`SUSPICIOUS`), moves no quantity, puts the lot `ON_HOLD`, and does **not** count as a valid SCRAP reading. See §3. |
| 2 | PN-20533 gives no disposition above 42.080 | Values above 42.080 are `REVIEW_REQUIRED` (`UNSPECIFIED_REGION`), never auto-SCRAP or auto-REWORK. No upper disposition is invented. |
| 3 | Listed ranges use 3-decimal boundaries and can leave gaps at higher precision (e.g., 24.9845, 42.0205) | Exact decimal evaluation; only listed closed intervals map to a disposition. Any numeric value not matching a listed band is `REVIEW_REQUIRED`. |
| 4 | Brief/stakeholder notes say Deepa should be able to void a data-entry typo such as `250.04`, with a reason | Deepa may void **her own** erroneous readings with a mandatory non-empty reason (including her own data-entry typos and review-required readings). Vikram (Quality Head) may void any reading with a mandatory reason. Sanjay cannot void. Every void retains the original reading and records actor, reason, and timestamp; a void never clears `QUARANTINED` or replaces containment-sort approval; safe-reversal restrictions apply. See §2 and §6. |
| 5 | Brief names roles but not every operation's permission | Least-privilege matrix in `DESIGN.md §2` is assumed: Deepa/Sanjay create and split; Sanjay (with Vikram) packs; Sanjay records external release; Deepa or Vikram records 100% containment sorts and final-inspection results; Vikram alone approves sorts and owns quality holds/quarantine; Deepa may void her own readings and Vikram any reading; scanner is read-only check only. |
| 6 | "No quarantined quantity may be dispatched" vs. previously verified and packed good parts | Previously verified and packed `GOOD_PACKED` sub-lots are not quarantined merely because their parent/root is quarantined; they remain independently dispatch-eligible if their own state is clean (the 40-part example). Quarantine blocks affected unverified/unreleased non-packed quantities; direct quality issues or direct quarantine on the child still block it. Already released `released_good_qty` is preserved history and never re-quarantined, recalled, or dispatchable again. See §4 and §6. |
| 7 | Dispatch check must be read-only, yet good parts need release tracking | `GET /dispatch/check/{lot_id}` performs no writes and ships nothing. External release is recorded separately by Sanjay as an audited `packed_good_qty → released_good_qty` transfer. |
| 8 | Automatic quarantine must remain blocked despite an erroneous reading being voided | Voiding an erroneous reading is separate and never clears `QUARANTINED`. Every quarantined lot (automatic two-SCRAP, final-inspection failure, propagated, or manual) stays blocked until a recorded 100% containment sort covering affected quantity is completed and approved by Vikram with actor, timestamp, and mandatory reason. See §6. |
| 9 | Maximum two rework cycles vs. third failure after cycle 2 | No third rework child is allowed. A REWORK-band failure on a cycle-2 lot is automatically classified as **terminal SCRAP**, moves to `scrap_qty`, and is audited (`TERMINAL_SCRAP`). It is not optional and does not wait for a later administrative decision; no new measurement bands are invented. See §8. |
| 10 | Voiding after material has moved to a child/shipment | A void that would reverse split, packed, or released quantity is rejected with 409; no negative buckets or retroactive recall. |
| 11 | No authentication provider is specified | Named users authenticate with server-verified hashed PINs and sessions; Dispatch Scanner uses an API key limited to the read-only check endpoint. No separate Dispatcher account exists. |
| 12 | Brief makes final-inspection failure an automatic quarantine trigger but supplies no final-inspection measurement criteria | Record an explicit final-inspection result (`PASS`/`FAIL`) by Deepa or Vikram with reason/notes on failure, actor, and timestamp in `final_inspections`. A `FAIL` writes an auditable `FINAL_INSPECTION_FAILED` event and automatically quarantines the affected lot/remaining quantity with affected-only propagation; a `PASS` does not clear quarantine. No invented thresholds or measurement bands. |

## 2. Users, Authorization, and Void Safety

| User | Role | Credential | Access summary |
|---|---|---|---|
| Deepa | Inspector | PIN `1111` | View all; create incoming lots; record inspection readings; record final-inspection results; split lots / create rework child lots; record/complete 100% containment sorts; void her own readings with a mandatory reason. Cannot approve sorts, void readings recorded by others, pack, place/release holds, record release, or use the scanner endpoint. |
| Sanjay | Production Lead | PIN `2222` | View all; create incoming lots; split/rework; pack verified good sub-lots; record external release. Cannot record readings or final-inspection results, record/complete/approve containment sorts, void, or manage quality holds/quarantine. |
| Vikram | Quality Head | PIN `3333` | View all; record readings; record final-inspection results; pack good sub-lots; record/complete 100% containment sorts; approve/reject completed sorts and clear quarantine with a mandatory reason; void any reading with mandatory reason; resolve review-required readings; place manual holds/quarantine and release non-quarantine `ON_HOLD`; view audit. Cannot record external release. |
| Dispatch Scanner | Read-only API client | API key | Only `GET /dispatch/check/{lot_id}`. No mutations, no UI write actions, no PIN login; not a Dispatcher account. |

- **Authentication assumption:** the three PINs are seeded for local assessment and stored as hashes, never plaintext. Sessions are server-side/HTTP-only; roles are never trusted from the request body. The scanner key is supplied by configuration/environment (or a hashed `api_clients` row) and checked in constant time.
- **Void authorization (per stakeholder clarification):** Deepa may void her **own** erroneous readings (readings she recorded, `inspector_user_id = Deepa`) with a mandatory non-empty reason (including her own data-entry typos such as `250.04` and her own review-required readings); Vikram (Quality Head) may void any reading with a mandatory reason; Sanjay cannot void. Every void retains the original reading and records actor, reason, and timestamp; a void reverses inspection effects but **never clears `QUARANTINED` status** or replaces the 100% containment-sort approval process. Safe-reversal restrictions still apply (§6 and §7).
- **Containment-sort authority assumption:** Deepa (Inspector) or Vikram (Quality Head) may record/complete a 100% containment sort, but only Vikram may approve or reject the completed sort and clear quarantine. Approval records actor, timestamp, and mandatory reason in `containment_sorts` and the audit trail; affected quantities stay blocked until approval.
- **Final-inspection authority assumption:** Deepa or Vikram may record a final-inspection result (`PASS`/`FAIL`), with mandatory reason/notes on `FAIL`; Sanjay cannot. Final-inspection criteria are not invented; failure is an explicit recorded outcome, and a `PASS` does not clear quarantine.
- **Rework ceiling:** at `rework_cycle >= 2`, a `REWORK`-band result is automatically terminal SCRAP; no role can create a cycle-3 child or override/defer terminal scrap.
- Every void requires a non-empty reason; a void without a reason is rejected. Original readings are retained and readable by all human roles. Void records and containment-sort/approval records are independent.
- **Unknown operation permissions:** the matrix above is the assumed division of labor. Role names are from the brief; fine-grained permissions are design choices.

## 3. Part Specifications and Suspicious Readings

### Exact specifications used
- **PN-20417:** nominal 25.000 mm ± 0.015. PASS 24.985–25.015; REWORK 24.960–24.984; SCRAP below 24.960 or above 25.015.
- **PN-20533:** nominal 42.000 mm ± 0.020. PASS 41.980–42.020; REWORK 42.021–42.080; Auto-SCRAP below 41.980. Above 42.080 is unspecified and therefore review-required.
- **PN-20901:** PASS 0.000–0.030; REWORK 0.031–0.060; SCRAP above 0.060. No nominal is stated in the brief; below 0.000 and gaps are review-required.

### Precedence and plausibility guard
1. **Suspicious/implausibility check (assumption):** for parts with a stated nominal, a numeric reading outside `[0.5 × nominal, 2 × nominal]` is treated as grossly implausible and classified `REVIEW_REQUIRED` (`review_reason = SUSPICIOUS`). This catches `250.04` on PN-20417 (outside 12.5–50.0 mm) before the literal ">25.015 = SCRAP" rule. For PN-20533 the plausible guard is 21.0–84.0 mm: values below 21.0 are suspicious rather than Auto-SCRAP, and values above 42.080 remain review-required. For PN-20901 (no nominal), non-finite/malformed, negative, or operator-flagged readings are `REVIEW_REQUIRED`; values above 0.060 follow the explicit SCRAP rule unless flagged suspicious. The guard is configurable and is not a disposition range.
2. **Exact band match:** if not suspicious, classify only within the listed exact closed intervals. E.g., PN-20417 24.985 = PASS, 24.960 = REWORK, 24.959 = SCRAP, 25.016 = SCRAP; PN-20533 41.979 = SCRAP, 42.080 = REWORK, 42.081 = review; PN-20901 0.000 = PASS, 0.060 = REWORK, 0.061 = SCRAP.
3. **Unmatched values:** any value not in a listed band (higher-precision gaps, PN-20533 above 42.080, PN-20901 below 0) is `REVIEW_REQUIRED` (`UNSPECIFIED_REGION`), never an invented classification.
4. **Exact decimal arithmetic** is used for all comparisons so boundary values like 25.015 do not flip due to floating-point error.

### Handling suspicious readings such as 250.04
- Stored as `REVIEW_REQUIRED` with `review_reason = SUSPICIOUS`, original measured value preserved. No quantity moves; lot becomes `ON_HOLD`; an audit event is written.
- Never counted as a valid SCRAP (or PASS/REWORK), never triggers/extends consecutive-SCRAP quarantine.
- Deepa may void her own review-required reading (for example her own `250.04` data-entry typo) with a mandatory non-empty reason; Vikram (Quality Head) may void any review-required reading with a mandatory reason; Sanjay cannot void. The void is recorded via `reading_voids`, retaining the original reading, actor, reason, and timestamp in the audit trail. A corrected measurement is then entered as a new reading linked by note/event; the original is never overwritten.
- Voiding a review-required reading resolves only the review `ON_HOLD` (when no other hold or unresolved review remains and the lot is not `QUARANTINED`); it never clears `QUARANTINED`. If the lot is quarantined, affected remaining quantity stays blocked until Vikram approves a completed 100% containment sort (§6).
- A review-required reading that is not voided keeps the lot `ON_HOLD`; it is never silently reclassified into an invented disposition. For PN-20533 upper-region readings, the same review path applies.

## 4. Previously Verified, Packed, and Released Good Parts

- **Bucket model:** `available_pass_qty` = verified PASS, unreleased and not yet packed; `packed_good_qty` = verified and packed good sub-lot, release-ready and awaiting dispatch; `released_good_qty` = already released/dispatched history; `rework_qty` and `scrap_qty` = non-good; `uninspected_qty` = unverified.
- **Packing:** packing verified good quantity creates/credits a `GOOD_PACKED` child lot with its own lot id/code and `packed_good_qty`; the parent's `available_pass_qty` and `total_qty` decrease by the same amount. This keeps already verified and packed good sub-lots distinct from unreleased `available_pass_qty` on the parent and from the other unreleased buckets.
- **Release:** Sanjay records external release as an audited transfer from `packed_good_qty` to `released_good_qty` on the packed sub-lot. The scanner check never performs this transfer.
- **Quarantine:** quarantine blocks affected unverified/unreleased non-packed quantities. A previously verified and packed `GOOD_PACKED` sub-lot is **not** quarantined merely because its parent/root is quarantined; it remains independently eligible for dispatch if its own state is clean (for example, 40 packed good parts stay shippable while a defect in the remaining 60 quarantines the parent). Direct quality issues (including a direct final-inspection failure) or a direct quarantine on that child still block it. `released_good_qty` is untouched; released parts remain distinguishable and are never offered as dispatchable by the gate.
- **Dispatch gate:** only a `GOOD_PACKED` lot with its own `quality_status = OPEN`, `packed_good_qty > 0`, zero unverified/other buckets (`uninspected_qty = available_pass_qty = rework_qty = scrap_qty = 0`), no unresolved review-required readings, no direct quarantine/independent quality issue/hold on that child, and a valid conservation invariant can pass. Ancestor/root quarantine or hold is **not** a denial reason by itself. `released_good_qty` is reported for information only.

## 5. Quarantine Triggers and Consecutive SCRAP Counting

### Two consecutive SCRAP readings
- Count per lot over the lot's **valid, non-voided, classified readings** in `sequence_no` order.
- Valid dispositions are `PASS`, `REWORK`, `SCRAP`. `REVIEW_REQUIRED` is not a valid disposition: it never counts as SCRAP, sets the lot `ON_HOLD`, and blocks further readings until resolved. A terminal SCRAP reading from the cycle-2 ceiling is a valid SCRAP reading and counts.
- Trigger: the last two valid readings on the lot are both `SCRAP`. A valid `PASS` or `REWORK` breaks the streak. Reading `quantity` does not affect the count (it is per reading, not per unit).
- Voiding a SCRAP reading removes it from the sequence and the trigger is recomputed from remaining valid readings for audit accuracy. **Voiding never clears `QUARANTINED` status**; even if the recomputed sequence no longer contains two consecutive valid SCRAP readings, affected quantities remain blocked until Vikram approves a completed 100% containment sort (§6).
- Each lot has its own streak; parent/child/sibling lots do not share readings. Quarantine propagation to children is a separate containment action, not inherited streak counting.
- Evaluation is transactional with insertion of the second SCRAP reading.

### Final-inspection failure (separate automatic trigger)
- A recorded final-inspection `FAIL` for a lot is a separate automatic quarantine trigger. The explicit outcome is stored in `final_inspections` with the performing user (Deepa or Vikram), timestamp, and mandatory non-empty reason/notes on failure.
- In the same transaction, the system writes an auditable `FINAL_INSPECTION_FAILED` event, sets the lot `QUARANTINED`, blocks normal readings/splits/packing/rework/release, and propagates only to affected unverified/unreleased non-packed descendants. Previously verified and packed `GOOD_PACKED` sub-lots remain independently eligible unless they have their own direct quality issue or direct quarantine.
- No final-inspection measurement criteria or thresholds are invented because the brief supplies none; failure is an explicit recorded quality outcome. A final-inspection `PASS` is audited but does not clear an existing quarantine.
- Affected quantities stay blocked until the approved 100% containment-sort workflow completes (§6).
- While `QUARANTINED` or `ON_HOLD`, the lot rejects further normal readings and splits until resolved through the applicable workflow (approved containment sort for `QUARANTINED`; review/void for `ON_HOLD`).

## 6. Quarantine Propagation and 100% Containment-Sort Clearance

### Propagation to child lots
- When a lot is quarantined (automatically from two consecutive SCRAP readings or final-inspection failure, or manually), propagation applies only to existing descendants holding affected, unverified, or unreleased non-packed quantity: `uninspected_qty > 0`, `available_pass_qty > 0`, or `rework_qty > 0`.
- Previously verified and packed `GOOD_PACKED` child lots (`packed_good_qty > 0` only) are **not** quarantined or held merely because of parent genealogy. They remain independently eligible for dispatch if their own state passes the gate. Direct quality issues (including a direct final-inspection failure) or a direct quarantine on that child still block dispatch and require clearance through the approved-sort workflow if quarantined.
- Each affected descendant receives `QUARANTINED` and reason `PROPAGATED_FROM_PARENT:<parent lot code>`, plus an audit event. Descendants with only `released_good_qty`, `packed_good_qty`, and/or `scrap_qty` are not modified by propagation: released history is not recalled, previously packed good sub-lots remain eligible, and scrap is already non-dispatchable.
- Propagation is transactional and downward only across the full descendant subtree; genealogy (`parent_lot_id`, `root_lot_id`) and quantity conservation are unchanged. No new child lots may be created from an `ON_HOLD` or `QUARANTINED` lot.

### 100% containment-sort approval workflow
- Every `QUARANTINED` lot — automatic two-SCRAP, final-inspection failure, propagated, or manual — keeps affected quantities blocked and rejects normal readings/splits/packing/rework/release until the following workflow completes.
- Record a `containment_sorts` row for the affected lot with:
  - `affected_qty` = the lot's currently blocked on-hand quantity (`uninspected_qty + available_pass_qty + packed_good_qty + rework_qty`; excludes `scrap_qty` and `released_good_qty`), and `inspected_qty` equal to `affected_qty` for 100% coverage before completion;
  - required inspection outcome (e.g., counts by result/notes) and the person performing the sort (Deepa or Vikram, authenticated user); timestamp.
- Only Vikram (Quality Head) may approve or reject a completed sort. Approval records `approved_by_user_id = Vikram`, `approved_at`, and a mandatory non-empty `approval_reason` in `containment_sorts` and the audit trail (`CONTAINMENT_SORT_APPROVED` with sort id, lot, affected qty, outcome, performer, approver, timestamp, reason). Rejection is audited (`CONTAINMENT_SORT_REJECTED`) and leaves the lot `QUARANTINED`.
- On approval, in one transaction, revalidate that the sort covers the lot's current blocked quantity (`affected_qty = inspected_qty = current blocked qty`) and that no other unresolved review/hold/quarantine remains; only then may quarantine clear (`QUARANTINE_CLEARED`) and status become `OPEN` (or `ON_HOLD` if another non-quarantine hold/review remains). If a void changes the blocked quantity (e.g., reverses scrap to uninspected), the sort must be updated/re-completed to cover the new quantity before approval.
- Voiding an erroneous reading — whether by Deepa (her own readings) or Vikram (any reading) with a mandatory reason — is a separate operation and is **not** equivalent to completing a containment sort; it never clears `QUARANTINED`. Affected quantities stay blocked until the required approval is completed.
- Each affected propagated descendant lot requires its own completed, approved sort; clearing the parent's quarantine does not automatically clear descendants. A directly quarantined `GOOD_PACKED` child likewise requires its own approved sort to clear.
- Manual quarantine is cleared only through this approved-sort workflow. Non-quarantine `ON_HOLD` (for example, from a review-required reading) may be released by Vikram with an audited reason; that release does not clear quarantine.

## 7. Maintaining Quantity Conservation

- Invariant for every lot at every step:
  `total_qty = uninspected_qty + available_pass_qty + packed_good_qty + released_good_qty + rework_qty + scrap_qty`
- Quantities are non-negative integers. The only operation that adds physical quantity to the system is creating a new incoming lot; thereafter every action conserves the global sum across lots.
- Inspection moves quantity from the lot's inspectable input into one destination bucket: `uninspected_qty` for an INCOMING lot, or `rework_qty` for a REWORK child being re-inspected after rework. A review-required reading, final-inspection failure, holds/quarantine, and containment-sort recording or approval change no quantities (sort outcome is evidence only). Release recording moves `packed_good_qty` to `released_good_qty` on the same lot.
- **Sample scenario:** root lot 100 → after inspection `available_pass_qty = 97`, `rework_qty = 3`, total 100. Split rework 3 into REWORK child: parent `total_qty = 97`, `available_pass_qty = 97`; child `total_qty = 3`, `rework_qty = 3`; sum 100. Re-inspection of the REWORK child consumes its `rework_qty` (PASS → `available_pass_qty`, SCRAP → `scrap_qty`, cycle-1 REWORK remains `rework_qty`). Packing good 97 into `GOOD_PACKED` child L-100-G1: parent total 0 (closed lineage root); child `total_qty = 97`, `packed_good_qty = 97`; sum 97 + 3 = 100. Terminal SCRAP after cycle 2 moves the affected quantity to `scrap_qty` on the same lot, total unchanged; no cycle-3 child is created.
- All mutations use one `BEGIN IMMEDIATE` transaction, guarded updates, and an invariant/non-negativity re-check before commit; failure rolls back everything. Source buckets cannot go negative and a split/pack cannot exceed the source bucket.
- Voiding a previously valid reading (Deepa own readings, or Vikram any reading, with mandatory reason) reverses only the movement it applied and only if that quantity still exists in the same lot's original bucket and has not been moved onward to another bucket, child lot, packing, or release; otherwise the void is rejected (409) so conservation holds and released history is not rewritten. A void never clears `QUARANTINED` status; quarantine clearance requires an approved 100% containment sort (§6).

## 8. Counting Rework Cycles and Terminal SCRAP

- Incoming lots start at `rework_cycle = 0`.
- **Cycle 1:** a first REWORK disposition on a cycle-0 lot may create a cycle-1 REWORK child (`child.rework_cycle = 1`).
- **Cycle 2:** a subsequent REWORK disposition after cycle 1 on a cycle-1 lot may create a cycle-2 REWORK child (`child.rework_cycle = 2`).
- **Maximum two rework cycles:** a lot at `rework_cycle >= 2` cannot create another REWORK child; there is no cycle-3 lot, no override, and no reset by splitting or repacking.
- **Mandatory terminal SCRAP:** if material fails again after cycle 2, a reading on a cycle-2 lot whose specification band is `REWORK` is automatically recorded as terminal `SCRAP` (`is_terminal_scrap = true`, reason `MAX_REWORK_CYCLES_EXCEEDED`) and moves to `scrap_qty`. It cannot remain in `rework_qty`, cannot become `available_pass_qty`, and does not wait for a later administrative decision. It writes a `TERMINAL_SCRAP` audit event, counts as a valid SCRAP reading for the two-consecutive-SCRAP trigger, and is never dispatchable. This is mandatory system behavior, not an optional Quality Head scrap action.
- Splits and good packing inherit the current `rework_cycle`; only converting REWORK quantity into a new REWORK child increments it. REWORK children are re-inspected using their `rework_qty` as inspectable input (model assumption documented in §10).
- PASS from a rework child can still be packed as a good sub-lot (cycle is lineage metadata, not a dispatch blocker for PASS material); terminal SCRAP is never dispatchable.

## 9. Initial Implementation Scope vs. Deferred

### Included in the initial 90-minute implementation
- FastAPI on port 8080 with static HTML/CSS/vanilla JS desk UI.
- SQLite schema with FK/WAL/busy timeout: `users`, `api_clients`, `part_specs`, `lots`, `inspection_readings`, `reading_voids`, `final_inspections`, `containment_sorts`, `lot_events`.
- Seeded PIN login for Deepa, Sanjay, Vikram and API key for Dispatch Scanner; server-side authorization matrix including Deepa own-reading void, Vikram any-reading void, final-inspection recording, and containment-sort record/approval permissions.
- Exact part specs PN-20417, PN-20533, PN-20901 with decimal evaluation, review-required flags for suspicious/unspecified values, and no invented upper PN-20533 disposition.
- Lot intake, reading capture, bucket transfers, conservation enforcement, and genealogy capture.
- Sample 100-unit split (97 good on parent + 3 rework child), rework cycles 1 and 2, mandatory terminal SCRAP on a cycle-2 REWORK-band failure (no cycle-3 child), good sub-lot packing (`GOOD_PACKED`, preserving previously verified/packed children independently of parent quarantine).
- Automatic quarantine triggers: (a) two consecutive valid SCRAP readings; (b) explicit final-inspection `FAIL` recorded with reason/notes, actor, timestamp and auditable `FINAL_INSPECTION_FAILED` event. Both block affected quantities and propagate only to affected unverified/unreleased descendants.
- Audited void: Deepa may void her own erroneous readings (including `250.04` data-entry typo) with mandatory reason; Vikram may void any reading with mandatory reason; Sanjay cannot void. Original reading, actor, reason, timestamp preserved; safe reversal rules apply; void never clears quarantine or substitutes for sort approval.
- 100% containment-sort workflow for quarantined lots (including final-inspection failure): affected lot/quantity, outcome, performer, 100% coverage, Quality Head approval/rejection with actor, timestamp, mandatory reason and audit events; affected quantities blocked until approval; each affected propagated descendant requires its own approval.
- Quarantine propagation to existing descendants with affected unverified/unreleased quantities; previously verified and packed `GOOD_PACKED` sub-lots are excluded and remain independently dispatch-eligible unless they have their own direct quality issue/final-inspection failure/direct quarantine.
- Read-only `GET /dispatch/check/{lot_id}` with API-key auth, fail-closed checks based on the scanned lot's own state (ancestor quarantine alone does not deny a preserved `GOOD_PACKED` child), <50 ms response target, and separate `packed_good_qty` / `released_good_qty` reporting.
- Audited release-recording action for Sanjay (`packed_good_qty → released_good_qty`) outside the scanner endpoint.
- Basic UI for the core flows, including containment-sort/approval panel; tests for invariants if time permits.

### Deferred (not in the initial version)
- Real SSO/password management, PIN rotation/admin UI, user CRUD.
- Recall or retroactive containment of already released parts.
- Shipping/WMS integration, label printing, barcode scanning, or automatic release by the scanner (the check must remain read-only).
- Partial/multi-level void reversal after split, pack, or release (rejected).
- Spec-editing UI / adding new part numbers or revising PN-20533 upper limits.
- Manual override of the two-rework-cycle maximum, terminal SCRAP after cycle 2, or quarantine clearance without an approved 100% containment sort.
- Automatic quantity reclassification from a containment-sort outcome (outcome is recorded as evidence; normal inspection rules apply).
- Arbitrary reclassification of review-required readings without a void and a new reading.
- Configurable final-inspection checklists or measurement-derived final-inspection criteria (failure is an explicit recorded outcome).
- Caching of dispatch-check allow decisions, multi-process scaling, and full audit export.

## 10. Assumptions Still Requiring Stakeholder Confirmation

These are explicitly resolved above so implementation can proceed, but should be confirmed if the brief is expanded:
1. The exact numeric plausibility guard (`0.5×–2× nominal` for parts with a nominal, operator flag otherwise) and that `250.04` on PN-20417 should go to review rather than literal SCRAP.
2. PN-20901 has no stated nominal; values above 0.060 are treated as SCRAP per the literal rule unless flagged suspicious.
3. Operation permissions not stated in the brief, especially Sanjay's packing/release actions, Deepa's split permission, final-inspection recorder permission (Deepa or Vikram), and sort performer eligibility (Deepa or Vikram may record/complete a sort; only Vikram approves). Voiding follows the stakeholder rule: Deepa may void her own readings, Vikram may void any reading, and Sanjay cannot void.
4. Whether packing is performed as an explicit in-app action creating a `GOOD_PACKED` child lot (design choice) and whether release recording belongs in-app or in an external ERP/WMS.
5. Terminal SCRAP after cycle 2 is mandatory whenever a cycle-2 rework-band reading fails; there is no administrative override. Physical scrap handling beyond the quantity bucket and audit record is out of scope.
6. The format of the scanner API key and header (`X-API-Key`) and whether the scanner needs read access beyond the single dispatch-check endpoint.
7. Whether the same person (Vikram) may both perform/complete and approve a containment sort; the current design allows this because separation of duties was not specified.
8. Whether a containment-sort outcome should drive automatic quantity bucket updates/reclassification or remain audit evidence only; the current design records it as evidence and applies normal inspection rules after clearance.
9. Whether 100% containment-sort approval applies to all `QUARANTINED` lots (automatic two-SCRAP, final-inspection failure, propagated, manual) or only automatic triggers; the current design applies it uniformly.
10. Whether each affected propagated descendant requires its own sort approval or whether one consolidated sort may cover multiple lots; the current design requires per-lot approval.
11. Affected quantity for a directly quarantined `GOOD_PACKED` lot includes its `packed_good_qty`; `scrap_qty` and `released_good_qty` are excluded from the sort quantity. Confirm this scope if direct quarantine of packed good sub-lots is expected.
12. Final-inspection failure criteria are not defined in the brief. The current design records an explicit `FAIL` outcome by Deepa or Vikram with mandatory reason/notes and does not derive failure from measurement thresholds. Confirm actual final-inspection criteria, whether a checklist is needed, and who may record it.
13. Deepa's void scope is limited to readings she recorded (the safer reading of "her own erroneous readings"); confirm if she should also be able to void another user's obvious data-entry typo.
14. For REWORK child lots, re-inspection consumes `rework_qty` as the inspectable quantity (to preserve the 100-unit sample and allow cycle progression); confirm whether a separate rework-completion bucket transfer is expected.

## 11. Detailed Operational Notes (Moved from DESIGN.md)

### Entity and field details
- `lots` buckets are `uninspected_qty`, `available_pass_qty`, `packed_good_qty`, `released_good_qty`, `rework_qty`, `scrap_qty`, plus `quarantine_reason`, `created_at`, `updated_at`.
- `inspection_readings`: `lot_id`, `inspector_user_id`, `sequence_no`, `measured_value` (exact decimal), `classification` (`PASS`/`REWORK`/`SCRAP`/`REVIEW_REQUIRED`), `review_reason` (`SUSPICIOUS`/`UNSPECIFIED_REGION`), `is_terminal_scrap`/`terminal_scrap_reason`, `is_valid`, `is_suspicious`, `quantity`, `notes`, `created_at`. `reading_voids`: `reading_id`, `voided_by_user_id`, non-empty `reason`, original value/classification/review reason/quantity, `created_at`.
- `final_inspections`: `lot_id`, `result`, `performed_by_user_id`, required reason/notes on `FAIL`, `created_at`. `containment_sorts`: `lot_id`, `quarantine_event_id`, `affected_qty`, `inspected_qty`, required `outcome`, `performed_by_user_id`, `performed_at`, `status` (`IN_PROGRESS`/`COMPLETED_PENDING_APPROVAL`/`APPROVED`/`REJECTED`), `approved_by_user_id`, `approved_at`, mandatory `approval_reason`.
- `lot_events` event types include `CREATED`, `INSPECTED`, `TERMINAL_SCRAP`, `REVIEW_REQUIRED`, `VOIDED`, `FINAL_INSPECTION_PASSED`/`FAILED`, `HELD`/`HOLD_RELEASED`, `QUARANTINED`, `QUARANTINE_PROPAGATED`, `CONTAINMENT_SORT_RECORDED`/`APPROVED`/`REJECTED`, `QUARANTINE_CLEARED`, `SPLIT`, `PACKED`, `RELEASE_RECORDED`. Events are append-only with actor, details JSON and timestamp; mandatory reasons are included where required.
- Relationships/indexes: `lots.parent_lot_id → lots.id`; `lots` 1-to-many readings, final inspections, containment sorts, events; `inspection_readings` 1-to-0..1 `reading_voids`; sorts reference lots/users. Indexes cover `lot_code` (unique), `parent_lot_id`, `root_lot_id`, `inspection_readings(lot_id, sequence_no)`, `final_inspections(lot_id, created_at)`, `containment_sorts(lot_id, created_at)`, `lot_events(lot_id, created_at)`. There is no persisted dispatch-request table; the dispatch check writes no audit rows.

### Dispatch check response contract
- `200 OK` with `{ "allowed": true, "lot_id", "lot_code", "part_number", "dispatchable_qty": packed_good_qty, "released_good_qty", "checked_at" }` is the only permitting response.
- Authenticated failures return `allowed: false` with reason: `401/403` invalid/missing scanner key, `404` missing lot, `409` ambiguous/held/quarantined/unverified/not packed/unresolved review/independent issue/integrity error, `503` DB unavailable/timeout. Clients must treat any non-200, timeout or malformed response as deny; no mutation occurs on failure.
- Check runs as a short read-only snapshot with indexed lookups; no `BEGIN IMMEDIATE`, no writes, no negative caching or cached allow decisions; target p95 under 50 ms locally.

### Containment-sort and void edge details
- Sort outcome is recorded as audit evidence; it does not auto-reclassify quantities or move buckets. Rejection is audited and leaves the lot `QUARANTINED`; a new sort may be recorded later. If a void changes blocked quantity (e.g., reverses scrap to its source bucket), `affected_qty`/`inspected_qty` must be updated/re-completed before approval.
- Sort approval, blocked-quantity revalidation, status update (to `OPEN`, or `ON_HOLD` when another review/hold remains), and `QUARANTINE_CLEARED` audit event commit in one transaction.
- Voided readings remain in place marked `is_valid = false`; the `reading_voids` row preserves original values, actor, mandatory reason and timestamp. A void recomputes the reading sequence for audit accuracy only and never clears quarantine.
- Non-quarantine `ON_HOLD` from a review-required reading may be released by Vikram with an audited reason; that release does not clear quarantine.

### Transaction and UI details
- Writes validate, read current state, apply guarded updates, re-check invariant/non-negativity, insert audit rows and commit in one `BEGIN IMMEDIATE` transaction; failures roll back. Concurrent modification returns 409 with no partial effects.
- Core desk UI screens: login; lot queue/detail; inspection and final-inspection forms; reading history; review/void panel; split/rework/pack controls; genealogy; containment-sort/approval panel; hold/quarantine management; release recording. All controls are role-gated in the UI and enforced server-side.
