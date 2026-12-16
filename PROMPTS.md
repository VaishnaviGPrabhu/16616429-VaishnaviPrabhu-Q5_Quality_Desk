PROMPT 1
I am building Question 5: The Quality Inspection & Scrap Containment Desk for a backend/full-stack coding assessment.

Technology stack:
- Python
- FastAPI
- SQLite
- HTML, CSS and vanilla JavaScript
- Local application running on port 8080

IMPORTANT: Do not write any application code yet.

Your task is ONLY to create the following two documentation files in the project root:

1. DESIGN.md
2. ASSUMPTIONS.md

Read and follow the complete candidate brief provided in this assessment.

DESIGN.md must explain:
- System architecture and components.
- Database entities and relationships.
- User roles and permissions.
- Inspection workflow.
- PASS, REWORK and SCRAP classification.
- Lot splitting and parent-child genealogy.
- Quantity conservation.
- Rework cycle restrictions.
- Automatic quarantine rules.
- Handling of suspicious measurements and audited void operations.
- Quarantine propagation to child lots.
- Dispatch API and fail-closed behaviour.
- Concurrency and transaction handling.
- Priorities for a realistic 90-minute implementation.

ASSUMPTIONS.md must explicitly document:
- Decisions made where stakeholder requirements conflict.
- How previously verified and released good parts are treated.
- How suspicious readings such as 250.04 are handled.
- How consecutive SCRAP readings are counted.
- How quarantine affects existing child lots.
- How quantity conservation is maintained.
- How rework cycles are counted.
- What is included in the initial implementation and what is deferred.

Important business invariants:
1. Total quantities must always be conserved.
2. No quarantined or unverified quantity may be dispatched.
3. Two consecutive valid SCRAP readings trigger quarantine.
4. A maximum of two rework cycles is permitted.
5. Every void operation must retain the original reading and an audit reason.
6. Previously released good quantities must be distinguishable from unreleased quantities.
7. Dispatch must fail closed if status cannot be verified.

Write concise, technically sound documentation suitable for a professional engineering assessment.

Do not create, modify or generate any application code, database files, frontend files or backend files.

After creating both documents, explain the important design decisions and list the files created.





PROMPT 2
Review and correct the existing DESIGN.md and ASSUMPTIONS.md for Question 5: Quality Inspection & Scrap Containment Desk.

The original candidate brief is the source of truth. Preserve the existing good architectural decisions, but correct the following issues.

1. ACTUAL PART SPECIFICATIONS

Remove the invented generic 100 mm nominal measurement ranges.

Implement these exact specifications from the brief:

PN-20417:
- Nominal: 25.000 mm ± 0.015
- PASS: 24.985–25.015 mm
- REWORK: 24.960–24.984 mm
- SCRAP: below 24.960 mm or above 25.015 mm

PN-20533:
- Nominal: 42.000 mm ± 0.020
- PASS: 41.980–42.020 mm
- REWORK: 42.021–42.080 mm
- Auto-SCRAP: below 41.980 mm
- Do not invent a disposition for unspecified upper ranges.

PN-20901:
- PASS: 0.000–0.030 mm
- REWORK: 0.031–0.060 mm
- SCRAP: above 0.060 mm.

Unspecified measurement regions must be flagged for review rather than assigned invented classifications.

2. EXACT USER ROLES

Use the users supplied in the brief:
- Deepa: Inspector, PIN 1111
- Sanjay: Production Lead, PIN 2222
- Vikram: Quality Head, PIN 3333
- Dispatch Scanner: API-key-authenticated, read-only access.

Do not invent a separate Dispatcher account.

Document the authorization rules for each operation. Keep the void authorization as an explicit safety assumption if the brief does not conclusively define it.

3. DISPATCH API

Replace POST /api/dispatch as the required dispatch gate with:

GET /dispatch/check/{lot_id}

Requirements:
- Read-only endpoint.
- Dispatch Scanner API-key authentication.
- Fail-closed behavior.
- Deny missing, ambiguous, held, quarantined or unverified lots.
- Response target under 50 milliseconds.
- Must not modify inventory, ship quantities or mutate lot records.

Explain how already verified and packed good sub-lots remain distinguishable from unreleased quantities.

4. LOT SPLITTING

Explicitly support the sample scenario:
- Original lot quantity: 100.
- Rework quantity: 3.
- Remaining good quantity: 97.

Maintain parent-child genealogy and global quantity conservation.

5. SUSPICIOUS READINGS

Preserve the original reading, record a mandatory void reason and maintain an audit trail. Explain the authorization decision as an assumption.

6. CONSERVATION AND QUARANTINE

Review all existing conservation, two-consecutive-SCRAP, quarantine propagation and rework-cycle decisions. Preserve correct decisions and fix contradictions if any.

IMPORTANT:
- Modify ONLY DESIGN.md and ASSUMPTIONS.md.
- Do not create or modify application code.
- Do not create a database or frontend.
- Do not change unrelated files.
- Keep the documents concise and technically consistent.

After completing the changes, summarize exactly what was corrected and identify any remaining unresolved assumptions.




prompt 3
Review DESIGN.md against the original Quality Inspection & Scrap Containment Desk assignment.

Correct the following two important contradictions. Modify DESIGN.md only. Do not create or modify application code.

**1. Preserve previously verified and packed good sub-lots**

The stakeholder explicitly requires that if 40 good parts have already been verified and packed before a defect is discovered in the remaining lot, those 40 parts should be allowed to ship rather than automatically freezing the entire shipment.

Currently, Section 11 propagates quarantine to GOOD_PACKED child lots. This contradicts that requirement.

Change the propagation rules so that:
- Previously verified and packed good sub-lots remain independently eligible for dispatch.
- Quarantine applies to affected, unverified or unreleased quantities.
- A previously packed good sub-lot must not be automatically blocked merely because its parent is quarantined.
- The dispatch API must not reject such a child solely because an ancestor is quarantined.
- Independent quality issues or direct quarantine on that child must still block dispatch.
- Preserve quantity conservation and genealogy.

**2. Add the required 100% containment-sort approval workflow**

The current design allows automatic quarantine to be cleared by voiding a triggering SCRAP reading. This is insufficient.

The assignment requires the Quality Head to sign off on a 100% containment sort before affected remaining quantities can be released.

Add a workflow that:
- Records the affected lot and the quantity subjected to the 100% containment sort.
- Records the inspection outcome and the person performing the sort.
- Requires Vikram (Quality Head) to approve the completed sort.
- Records the approval, timestamp and mandatory reason in the audit trail.
- Does not clear quarantine merely because an erroneous reading was voided.
- Keeps affected quantities blocked until the required approval is completed.

Keep voiding erroneous readings as a separate operation.

Review Sections 2, 6, 9, 11 and 12 for consistency after these changes.

Do not invent additional requirements. Clearly document any remaining assumptions in ASSUMPTIONS.md, but do not modify ASSUMPTIONS.md in this task.

After editing, summarize the exact changes and any unresolved questions.

Review and correct ASSUMPTIONS.md against the original Quality Inspection & Scrap Containment Desk assignment.

Modify ONLY ASSUMPTIONS.md. Do not modify DESIGN.md or application code.

Correct these issues:

1. PREVIOUSLY VERIFIED AND PACKED GOOD SUB-LOTS

Sections 4, 6 and 9 currently say packed good sub-lots are automatically quarantined when their parent is quarantined.

This contradicts the stakeholder requirement that previously verified and packed good parts can still ship when a defect is found in the remaining quantity.

Update the assumptions:
- Previously verified and packed good sub-lots remain independently eligible for dispatch.
- Quarantine blocks affected unverified and unreleased quantities.
- Do not propagate a parent's quarantine to a previously verified and packed good child solely because of parent genealogy.
- Direct quality issues or a direct quarantine on that child must still block dispatch.
- Update the dispatch gate assumptions consistently.

2. 100% CONTAINMENT-SORT WORKFLOW

Sections 3, 5, 6 and 9 currently allow quarantine to be cleared by voiding a SCRAP reading or by manually releasing a propagated quarantine.

Correct this:
- Voiding an erroneous reading is not equivalent to completing a containment sort.
- Record the quantity subjected to the 100% sort.
- Record the sort outcome and person performing it.
- Require Vikram (Quality Head) to approve the completed sort.
- Keep affected quantities blocked until approval.
- Record the approval, actor, timestamp and reason in the audit trail.
- A void operation must not automatically substitute for this approval.

3. CONSISTENCY

Review all affected sections for contradictions. Keep the exact part specifications, credentials, quantity conservation, rework limits and other correct assumptions unchanged.

Do not invent additional requirements. Clearly identify unresolved assumptions.

After editing, summarize the exact changes made.


PROMPT 4
Review `DESIGN.md` and `ASSUMPTIONS.md` together against the original Quality Inspection & Scrap Containment Desk assignment.

Modify only these two documentation files. Do not create or modify application code.

Correct the following issues:

### 1. Allow Deepa to void her own erroneous data-entry readings

The stakeholder notes explicitly say Deepa should be able to void a data-entry typo such as `250.04`, with a reason.

Currently, both documents restrict all void operations to Vikram. Correct this conflict.

Use these rules:
- Deepa may void her own erroneous readings with a mandatory non-empty reason.
- Vikram (Quality Head) may also void readings with a mandatory reason.
- Sanjay cannot void readings.
- Every void must preserve the original reading and record the actor, reason, and timestamp.
- Voiding must never clear an existing quarantine or replace the 100% containment-sort approval process.
- Preserve the existing safe-reversal restriction: reject a void if the affected quantity has already been moved to another bucket or child lot and cannot safely be reversed.

Update the authorization matrix, assumptions, and void-related sections consistently.

### 2. Add final-inspection failure as an automatic quarantine trigger

The assignment identifies two consecutive SCRAP readings OR final inspection failure as quarantine triggers.

Currently, the documents describe only the two-consecutive-SCRAP trigger.

Add final-inspection failure as a separate trigger:
- Record the final-inspection failure as an auditable event.
- Automatically quarantine the affected lot/remaining quantity.
- Apply the appropriate affected-quantity propagation rules.
- Require the existing 100% containment-sort workflow and Vikram's approval before affected quantities can be released.
- Do not change the rule that previously verified and packed good sub-lots remain independently eligible unless they have their own quality issue.

Do not invent additional measurement bands or final-inspection criteria that are not in the brief. Clearly document any necessary assumption.

### 3. Enforce terminal SCRAP after the maximum two rework cycles

The assignment says a part may never exceed two rework cycles and a third failure forces terminal SCRAP.

Make the workflow explicit:
- A first REWORK disposition can create a cycle-1 rework child.
- A subsequent REWORK disposition after cycle 1 can create a cycle-2 rework child.
- If material fails again after cycle 2, it must be classified as terminal SCRAP.
- The system must not create a cycle-3 rework child.
- Do not leave a third failure as optional or dependent on a later administrative decision.

Update the rework sections, quantity-conservation table, permissions, assumptions, and implementation priorities consistently.

### 4. Consistency check

After making the changes:
- Check both documents for contradictory permissions or workflows.
- Preserve the exact part specifications and quantity-conservation rules.
- Preserve the packed-good sub-lot exception.
- Preserve the separate 100% containment-sort approval workflow.
- Do not invent new requirements.
- Keep the documentation practical for a 90-minute assessment rather than adding unnecessary complexity.

At the end, summarize the exact changes and list any unresolved assumptions.

Do not modify any other files.


prompt5
Review `DESIGN.md` against the original assessment requirement that it must be 1–2 pages.

Make `DESIGN.md` concise enough to fit within 1–2 pages while preserving all essential architectural and business-rule decisions.

Instructions:
1. Keep the architecture, technology stack, main entities, core workflows, quantity-conservation rule, rework limit, quarantine triggers, containment-sort approval, packed-good sub-lot exception, and dispatch fail-closed behavior.
2. Remove repetition and lengthy explanations.
3. Move detailed assumptions, edge cases, unresolved questions, and extended explanations into `ASSUMPTIONS.md` where appropriate.
4. Do not weaken or change any business rules.
5. Do not invent requirements.
6. Do not modify application code or any files other than `DESIGN.md` and `ASSUMPTIONS.md`.
7. At the end, report the approximate page count and summarize what was shortened or moved.

Do not start building the application yet.

PROMPT 6
Create the initial `README.md` and `DECISIONS.md` for the Quality Inspection & Scrap Containment Desk project.

Read the existing `DESIGN.md` and `ASSUMPTIONS.md` carefully. Use them as the source of truth.

### README.md
Include:
1. Project name and short explanation of what the application does.
2. Main features.
3. Technology stack.
4. Project structure (only files that actually exist).
5. Prerequisites.
6. Exact Windows PowerShell setup and run instructions for the FastAPI application on port 8080.
7. How to log in using the three assessment-provided demo PINs.
8. How to configure the Dispatch Scanner API key without exposing secrets.
9. How to run tests.
10. Current limitations and deferred features.

Important:
- The application has not been built yet. Clearly label setup/run instructions as planned or pending implementation.
- Do not claim that any feature, endpoint, test, or command already works.
- Do not invent dependencies, file names, or functionality.

### DECISIONS.md
Create a concise decision log with these sections:

1. **What works:** Leave this section as `Not implemented yet — documentation phase only.`
2. **What partly works:** Leave this section as `Not implemented yet — documentation phase only.`
3. **What I did not do:** Explain that application implementation has not started yet.
4. **Architecture and business-rule decisions:** Record the important decisions from DESIGN.md and ASSUMPTIONS.md, including the stack, SQLite, exact-decimal classification, quantity conservation, rework limit, quarantine, packed-good exception, containment-sort approval, audited voids and fail-closed dispatch.
5. **Alternatives considered and why:** Include only alternatives actually documented or clearly supported by the existing decisions. Do not invent project history.
6. **Where the AI was wrong and how I caught it:** Add a factual section explaining that documentation reviews identified and corrected conflicts involving void permissions, final-inspection quarantine, terminal SCRAP after two rework cycles, packed-good sub-lots, and containment-sort approval. Do not claim application bugs were found.
7. **Revisit if:** List important assumptions requiring stakeholder confirmation.

Rules:
- Modify only `README.md` and `DECISIONS.md`.
- Do not modify `DESIGN.md`, `ASSUMPTIONS.md`, `PROMPTS.md`, or `APPROACH.md`.
- Do not create application code.
- At the end, summarize the changes.

PROMPT 7
We are now starting implementation of the Quality Inspection & Scrap Containment Desk.

Read these files completely before doing anything:
- DESIGN.md
- ASSUMPTIONS.md
- README.md
- DECISIONS.md

Treat DESIGN.md and ASSUMPTIONS.md as the source of truth.

IMPORTANT RULES:
1. Build the actual working application, not more documentation.
2. Use Python, FastAPI, SQLite, HTML, CSS, and vanilla JavaScript.
3. The application must run locally on port 8080.
4. Follow all documented roles, permissions, part specifications, quantity-conservation rules, rework limits, quarantine rules, containment-sort approval requirements, and dispatch restrictions.
5. Use exact decimal arithmetic for measurements.
6. Never invent missing business rules. Follow the documented assumptions.
7. Never expose or commit API keys or secrets.
8. Do not modify APPROACH.md.
9. Keep the implementation understandable and organized.
10. Update README.md as functionality becomes implemented.
11. Record every raw prompt and any failed attempts in PROMPTS.md.
12. Make small Git commits regularly, but never commit or push without my permission.

FIRST TASK:
Inspect the existing repository and create the initial application foundation:
- Python project structure
- Dependency manifest
- FastAPI application entry point
- SQLite database initialization
- Database schema for the documented entities
- Basic health-check endpoint
- Basic application startup instructions

Do not attempt to implement every feature in one step.

After completing this foundation:
- Explain every file created.
- Give me the exact PowerShell commands to install dependencies and run the application.
- Tell me how to verify that it works.
- List anything incomplete or requiring my attention.

Do not start the next implementation phase until I verify this foundation.

FAILED ATTEMPTS / NOTES
- Foundation verification: an initial one-line SQLite inspection command failed due to PowerShell/Python quoting (`SyntaxError`); reran with corrected quoting and verified WAL mode, tables, seeded users, and part specs. No application failure.
- Foundation self-review: the initial `inspection_readings` terminal-scrap CHECK required `is_valid = 1`, which would have prevented safely voiding a terminal-scrap reading while retaining the original row. The check was relaxed to allow the original terminal-scrap reading to remain when `is_valid` becomes 0.
- No Git commit or push was performed because permission has not been granted.

PROMPT 8
Implement the login and role-based authorization feature next.

Read DESIGN.md and ASSUMPTIONS.md carefully. Use the existing FastAPI and SQLite foundation.

Requirements:
- Login for Deepa (PIN 1111), Sanjay (PIN 2222), and Vikram (PIN 3333).
- Verify PINs using the existing PBKDF2 security helpers.
- Implement secure server-side sessions using HTTP-only cookies.
- Enforce role permissions on the backend, not just the frontend.
- Add logout.
- Never expose PIN hashes or secrets.
- Add tests for valid login, invalid PIN, logout, and unauthorized role access.
- Do not modify the database schema unless necessary; explain any required changes.
- Update README.md, DECISIONS.md and PROMPTS.md.
- Do not modify APPROACH.md.
- Do not commit or push.

Implement this feature completely, run tests, fix errors, and explain how I can verify it manually.

FAILED ATTEMPTS / NOTES (Auth phase)
- Initial draft of `tests/test_auth.py` contained a placeholder import line that was syntactically invalid; it was replaced immediately with the real test file before running tests.
- `python -m pytest -q` passed all 6 tests; one non-failing Starlette deprecation warning about `httpx`/`httpx2` was emitted.
- Schema change: added `sessions` table to `app/schema.sql` so sessions are server-side, hashed, and revocable on logout.
- No Git commit or push was performed because permission has not been granted.

PROMPT 9
Implement the Lot Management module for the Quality Inspection & Scrap Containment Desk.

First, read DESIGN.md, ASSUMPTIONS.md, and inspect the existing application code, database schema, permissions, and tests.

Implement:

1. Create production lots with unique lot IDs.
2. Associate each lot with a valid part number and initial quantity.
3. Initialize the six quantity buckets correctly.
4. Display a list of lots and their details.
5. Support searching/filtering lots by ID, part number, and status.
6. Preserve parent-child genealogy fields for future lot splitting.
7. Enforce role-based permissions using the existing authorization system.
8. Validate inputs and reject invalid quantities or part numbers.
9. Use database transactions for all quantity-related writes.
10. Preserve the six-bucket quantity conservation constraint.

Important:
- Follow DESIGN.md and ASSUMPTIONS.md exactly.
- Do not implement inspection, splitting, rework, quarantine, or dispatch yet.
- Do not invent business rules.
- Add automated tests for successful lot creation, invalid input, unauthorized access, duplicate IDs, and quantity conservation.
- Update README.md, DECISIONS.md, and PROMPTS.md.
- Do not modify APPROACH.md.
- Do not commit or push.

Run the complete test suite, fix failures, and report:
- Files created/modified.
- Endpoints implemented.
- Test results.
- Manual verification instructions.
- Remaining limitations.

Stop after completing Lot Management.

FAILED ATTEMPTS / NOTES (Lot Management phase)
- No failed test runs or implementation errors occurred during this phase.
- No database schema change was needed: existing `lots`, `lot_events`, constraints, and indexes supported Lot Management.
- `python -m pytest -q` passed all 13 tests (6 auth + 7 lot tests), with the same non-failing Starlette `httpx`/`httpx2` deprecation warning.
- No Git commit or push was performed because permission has not been granted.



PROMPT6
We are now starting implementation of the Quality Inspection & Scrap Containment Desk.

Read these files completely before doing anything:
- DESIGN.md
- ASSUMPTIONS.md
- README.md
- DECISIONS.md

Treat DESIGN.md and ASSUMPTIONS.md as the source of truth.

IMPORTANT RULES:
1. Build the actual working application, not more documentation.
2. Use Python, FastAPI, SQLite, HTML, CSS, and vanilla JavaScript.
3. The application must run locally on port 8080.
4. Follow all documented roles, permissions, part specifications, quantity-conservation rules, rework limits, quarantine rules, containment-sort approval requirements, and dispatch restrictions.
5. Use exact decimal arithmetic for measurements.
6. Never invent missing business rules. Follow the documented assumptions.
7. Never expose or commit API keys or secrets.
8. Do not modify APPROACH.md.
9. Keep the implementation understandable and organized.
10. Update README.md as functionality becomes implemented.
11. Record every raw prompt and any failed attempts in PROMPTS.md.
12. Make small Git commits regularly, but never commit or push without my permission.

FIRST TASK:
Inspect the existing repository and create the initial application foundation:
- Python project structure
- Dependency manifest
- FastAPI application entry point
- SQLite database initialization
- Database schema for the documented entities
- Basic health-check endpoint
- Basic application startup instructions

Do not attempt to implement every feature in one step.

After completing this foundation:
- Explain every file created.
- Give me the exact PowerShell commands to install dependencies and run the application.
- Tell me how to verify that it works.
- List anything incomplete or requiring my attention.

Do not start the next implementation phase until I verify this foundation.

Implement the login and role-based authorization feature next.

Read DESIGN.md and ASSUMPTIONS.md carefully. Use the existing FastAPI and SQLite foundation.

Requirements:
- Login for Deepa (PIN 1111), Sanjay (PIN 2222), and Vikram (PIN 3333).
- Verify PINs using the existing PBKDF2 security helpers.
- Implement secure server-side sessions using HTTP-only cookies.
- Enforce role permissions on the backend, not just the frontend.
- Add logout.
- Never expose PIN hashes or secrets.
- Add tests for valid login, invalid PIN, logout, and unauthorized role access.
- Do not modify the database schema unless necessary; explain any required changes.
- Update README.md, DECISIONS.md and PROMPTS.md.
- Do not modify APPROACH.md.
- Do not commit or push.

Implement this feature completely, run tests, fix errors, and explain how I can verify it manually.


Implement the Lot Management module for the Quality Inspection & Scrap Containment Desk.

First, read DESIGN.md, ASSUMPTIONS.md, and inspect the existing application code, database schema, permissions, and tests.

Implement:

1. Create production lots with unique lot IDs.
2. Associate each lot with a valid part number and initial quantity.
3. Initialize the six quantity buckets correctly.
4. Display a list of lots and their details.
5. Support searching/filtering lots by ID, part number, and status.
6. Preserve parent-child genealogy fields for future lot splitting.
7. Enforce role-based permissions using the existing authorization system.
8. Validate inputs and reject invalid quantities or part numbers.
9. Use database transactions for all quantity-related writes.
10. Preserve the six-bucket quantity conservation constraint.

Important:
- Follow DESIGN.md and ASSUMPTIONS.md exactly.
- Do not implement inspection, splitting, rework, quarantine, or dispatch yet.
- Do not invent business rules.
- Add automated tests for successful lot creation, invalid input, unauthorized access, duplicate IDs, and quantity conservation.
- Update README.md, DECISIONS.md, and PROMPTS.md.
- Do not modify APPROACH.md.
- Do not commit or push.

Run the complete test suite, fix failures, and report:
- Files created/modified.
- Endpoints implemented.
- Test results.
- Manual verification instructions.
- Remaining limitations.

Stop after completing Lot Management.


PROMPT 10 (Phase 1 — Exact Classification and Inspection Engine)
Proceed with Phase 1 — Exact Classification and Inspection Engine.

Use the existing project at C:\Users\vaish\Quality-Desk.

Before implementation:
1. Preserve all existing working functionality.
2. Inspect the current Git status and preserve staged and unstaged changes.
3. Add .venv311/ to .gitignore if it is not already present.
4. Continue using Python 3.11 for verification.
5. Do not modify APPROACH.md.
6. Do not commit or push.

Implement:
- Exact Decimal-based measurement classification.
- All three documented part specifications.
- Inclusive classification boundaries.
- Plausibility guards and suspicious measurement detection.
- PASS, REWORK, SCRAP and REVIEW_REQUIRED outcomes.
- Inspection reading creation and history retrieval.
- Atomic quantity bucket transfers.
- REVIEW_REQUIRED must not move quantities and must place the lot ON_HOLD.
- Cycle-2 REWORK-band results must become terminal SCRAP.
- Two consecutive valid SCRAP readings must trigger quarantine.
- Audit events for every inspection.
- Existing role-based authorization.

Critical invariants:
- Preserve six-bucket quantity conservation.
- Never use floating-point arithmetic for classification.
- Do not invent classification thresholds.
- REVIEW_REQUIRED readings must not count toward the consecutive-SCRAP trigger.
- Terminal SCRAP must count toward the consecutive-SCRAP trigger.
- Use BEGIN IMMEDIATE transactions for mutations.
- Handle invalid measurements and boundary cases safely.

Testing:
- Add comprehensive tests for every part specification.
- Test all classification boundaries.
- Test suspicious measurement 250.04.
- Test REVIEW_REQUIRED without quantity movement.
- Test cycle-2 terminal SCRAP.
- Test consecutive-SCRAP quarantine.
- Test unauthorized access.
- Test quantity conservation.
- Run the entire existing and new test suite.

Update README.md, DECISIONS.md and PROMPTS.md. Record this raw prompt in PROMPTS.md.

Do not implement any Phase 2 or later functionality yet.

At completion, report files changed, endpoints created, test results, known limitations and manual verification instructions.

Stop and wait for approval.

FAILED ATTEMPTS / NOTES (Phase 1)
- No failed test runs or implementation errors occurred during Phase 1.
- Added `.venv311/` to `.gitignore` because `.venv` uses Python 3.13.7 with a broken `pydantic_core` environment, whereas `.venv311` (Python 3.11.3) runs the app and tests cleanly.
- `.\.venv311\Scripts\python.exe -m pytest -q` passed all 53 tests (6 auth + 7 lot + 40 inspection/classification tests), with the existing non-failing Starlette `httpx`/`httpx2` deprecation warning.
- Preserved existing staged `app/main.py` lines, did not modify `APPROACH.md`, did not reset `data/quality_desk.db`, and did not commit or push.


PROMPT 11 (Phase 2 — Lot Splitting, Rework Child Creation, Packing and External Release)
Proceed with Phase 2 — Lot Splitting, Rework Child Creation, Packing and External Release.

Project: C:\Users\vaish\Quality-Desk

First inspect the existing implementation, DESIGN.md, ASSUMPTIONS.md, schema.sql, classification.py, inspections.py, lots.py and all tests.

Implement the following:

1. REWORK child creation:
- Allow authorized Deepa and Sanjay users to split REWORK quantities into child lots.
- Support rework cycles 1 and 2 only.
- Inherit root_lot_id and part_number.
- Preserve parent-child genealogy.
- Transfer quantity from the parent's rework_qty to the child's rework_qty.
- Never count the same quantity in both lots.
- Reject cycle-3 creation.

2. GOOD_PACKED child creation:
- Allow authorized Sanjay and Vikram users to pack available PASS quantities into GOOD_PACKED child lots.
- Transfer available_pass_qty from the parent into packed_good_qty of the child.
- Inherit root_lot_id and relevant genealogy information.
- Ensure all six-bucket conservation rules remain valid.

3. External release:
- Allow Sanjay only to record external release.
- Transfer packed_good_qty to released_good_qty.
- Record RELEASE_RECORDED audit events.
- Prevent release of invalid, held or quarantined lots according to the design.

4. Genealogy and history:
- Provide endpoints to retrieve parent, children and root lot relationships.
- Ensure existing lot detail and event endpoints remain compatible.

5. Transactions and safety:
- Use BEGIN IMMEDIATE for every mutation.
- Validate quantities before transfer.
- Roll back all changes on failure.
- Return appropriate 403, 404, 409 and 422 responses.
- Preserve quantity conservation.

6. Testing:
- Test the complete 100 → 97 PASS + 3 REWORK example.
- Test creation of cycle-1 and cycle-2 children.
- Test rejection of cycle-3 creation.
- Test packing and external release.
- Test unauthorized roles.
- Test duplicate requests and invalid quantities.
- Test genealogy.
- Test quantity conservation across the entire lot family.
- Run all existing tests, including the 53 currently passing tests.

IMPORTANT:
- Follow DESIGN.md and ASSUMPTIONS.md.
- Do not invent business rules.
- Do not modify APPROACH.md.
- Do not delete or reset the existing database.
- Preserve existing staged and unstaged Git changes.
- Continue using Python 3.11 in .venv311.
- Update README.md, DECISIONS.md and PROMPTS.md.
- Record this complete raw prompt in PROMPTS.md.
- Do not commit or push.
- Do not implement Phase 3 or later features.

At completion, report all changed files, endpoints, tests, results, limitations and manual verification instructions.

Stop and wait for approval.

FAILED ATTEMPTS / NOTES (Phase 2)
- No failed test runs or implementation errors occurred during Phase 2.
- `.\.venv311\Scripts\python.exe -m pytest -q` passed all 57 tests (53 existing + 4 comprehensive Phase 2 workflow/edge-case test suites), with the existing non-failing Starlette `httpx`/`httpx2` deprecation warning.
- Preserved staged/unstaged Git changes, did not modify `APPROACH.md`, did not reset `data/quality_desk.db`, and did not commit or push.


PROMPT 12 (Phase 3 — Final Inspection, Quarantine Propagation & Hold Management)
# Phase 3 — Final Inspection, Quarantine Propagation & Hold Management

Continue developing the existing **Quality Inspection & Scrap Containment Desk** project.

## 1. First, inspect the existing project

Before making changes, read and understand:

- `DESIGN.md`
- `ASSUMPTIONS.md`
- `DECISIONS.md`
- `README.md`
- `app/schema.sql`
- `app/main.py`
- `app/permissions.py`
- `app/inspections.py`
- `app/lot_operations.py`
- `app/lots.py`
- All existing tests

Treat the existing business rules and documentation as authoritative. Do not redesign completed functionality.

## 2. Important development constraints

- Use the existing Python 3.11 environment: `.venv311`.
- Preserve all existing files and staged/unstaged Git changes.
- Do not reset, recreate, or delete the database.
- Do not modify `APPROACH.md`.
- Do not change existing authentication, classification, lot splitting, packing, release, or genealogy behaviour unless strictly necessary.
- Do not introduce unnecessary dependencies or database schema changes.
- Use exact Decimal handling for quantities and measurements wherever applicable.
- Use SQLite transactions with `BEGIN IMMEDIATE` for mutations.
- Maintain quantity conservation and audit logging.
- Return meaningful HTTP status codes and error messages.
- Do not commit or push anything.

## 3. Implement final inspection

Implement final inspection functionality according to `DESIGN.md` and `ASSUMPTIONS.md`.

Requirements:

- Support final inspection PASS and FAIL.
- Enforce appropriate role permissions using the existing permission system.
- A final inspection FAIL must require a reason.
- Record a `FINAL_INSPECTION_FAILED` audit event.
- A final inspection PASS must not automatically clear an existing quarantine, unresolved review, or other independent hold.
- Prevent invalid or duplicate final inspections.
- Ensure final inspection does not violate quantity conservation.
- Return the updated lot status and inspection details.

## 4. Implement quarantine propagation

Implement automatic quarantine propagation through lot genealogy.

Requirements:

- When a lot is quarantined, identify affected descendants.
- Propagate quarantine only to descendants that still contain affected material.
- Consider uninspected, available PASS, and rework quantities when determining whether material is affected.
- Do not automatically quarantine an already packed GOOD_PACKED child solely because an ancestor was quarantined.
- Do not propagate to released material.
- Preserve direct quarantine and other independent hold reasons.
- Prevent duplicate quarantine events.
- Record an audit event for each affected lot.
- Ensure quarantine propagation is atomic: either the required updates succeed together or the transaction rolls back.

Read the existing genealogy implementation before designing this logic.

## 5. Implement manual holds and controlled releases

Implement manual hold/quarantine and release workflows.

Requirements:

- Support placing a lot ON_HOLD with a mandatory reason.
- Support placing a lot in QUARANTINED status with a mandatory reason.
- Enforce permissions from the existing role model and documentation.
- Record the actor, reason, timestamp, and relevant audit event.
- Support releasing a non-quarantine manual hold only through the permitted role and with a mandatory release reason.
- Never allow a normal hold-release operation to clear quarantine.
- Do not allow a release if unresolved review, quarantine, or another independent hold remains.
- Ensure that status is recalculated correctly when multiple hold reasons exist.
- Use guarded database updates and transactions.

## 6. Tests

Create comprehensive tests for:

- Final inspection PASS.
- Final inspection FAIL with and without a reason.
- Invalid roles and unauthenticated requests.
- Duplicate final inspections.
- Quarantine propagation to affected descendants.
- No propagation to already packed GOOD_PACKED descendants solely due to ancestor quarantine.
- No propagation to released material.
- Multiple descendants and multiple genealogy levels.
- Repeated quarantine calls without duplicate events.
- Direct quarantine remaining active after another hold is released.
- Normal manual hold and release.
- Attempting to release quarantine through the normal hold-release endpoint.
- Missing reasons and invalid lot IDs.
- Quantity conservation across all affected lots.
- Transaction rollback if propagation fails.

Run the complete existing and new test suite. All previous 57 tests must continue passing.

## 7. Documentation

Update only the relevant sections of:

- `README.md`
- `DECISIONS.md`
- `PROMPTS.md`

Record this complete raw prompt in `PROMPTS.md`.

Do not rewrite unrelated documentation or remove earlier prompt history.

## 8. Final verification and report

Run:

`.\.venv311\Scripts\python.exe -m pytest -q`

Also verify:

- `/health` returns successfully.
- New routes appear in `/openapi.json`.
- Existing routes remain available.
- Existing Git changes are preserved.
- `APPROACH.md` and the existing database remain untouched.

At the end, report:

1. Files created and modified.
2. New endpoints and their role permissions.
3. How final inspection works.
4. How quarantine propagation works.
5. How manual holds and releases work.
6. Test results, including the complete test count.
7. Any known limitations or unresolved issues.

Do not start Phase 4.
Do not commit or push.
Stop and wait for my approval after completing Phase 3.

FAILED ATTEMPTS / NOTES (Phase 3)
- No failed test runs or implementation errors occurred during Phase 3.
- `.\.venv311\Scripts\python.exe -m pytest -q` passed all 65 tests (57 existing + 8 Phase 3 containment/final-inspection/propagation/hold test suites), with the existing non-failing Starlette `httpx`/`httpx2` deprecation warning.
- Preserved staged/unstaged Git changes, did not modify `APPROACH.md`, did not reset `data/quality_desk.db`, and did not commit or push.


PROMPT 13 (Phase 4 — 100% Containment Sort, Quality Approval and Audited Reading Voids)
# Phase 4 — 100% Containment Sort, Quality Approval and Audited Reading Voids

Continue developing the existing Quality Inspection & Scrap Containment Desk project.

## 1. Inspect the existing implementation first

Read and understand:

- `DESIGN.md`
- `ASSUMPTIONS.md`
- `DECISIONS.md`
- `README.md`
- `PROMPTS.md`
- `app/schema.sql`
- `app/containment.py`
- `app/inspections.py`
- `app/lot_operations.py`
- `app/permissions.py`
- `app/main.py`
- All existing tests, especially `tests/test_containment.py` and `tests/test_inspections.py`

Follow the existing business rules. Do not redesign completed phases.

## 2. Development constraints

- Use Python 3.11 through `.venv311`.
- Preserve all staged and unstaged Git changes.
- Do not reset, recreate, or delete the database.
- Do not modify `APPROACH.md`.
- Do not break existing authentication, classification, lot management, genealogy, packing, release, final inspection, quarantine, or hold workflows.
- Use exact quantity handling and existing transaction patterns.
- Use `BEGIN IMMEDIATE` for mutations.
- Preserve quantity conservation and audit history.
- Do not commit or push.
- Avoid unnecessary dependencies.

## 3. Implement 100% containment sorting

Implement the containment-sort workflow according to `DESIGN.md` and `ASSUMPTIONS.md`.

Requirements:

1. A quarantined lot must undergo a 100% containment sort before its quarantine can be cleared.
2. Record:
   - Lot ID.
   - Affected quantity.
   - Sorter/performer.
   - Sort timestamp.
   - Sort outcome/details required by the existing design.
3. The permitted sort performers are Deepa and Vikram, subject to the existing role model.
4. Vikram (QUALITY_HEAD) must approve or reject a completed sort.
5. Approval and rejection must be audited, with a mandatory reason for rejection.
6. A sort must cover the complete affected quantity. Partial sorts must not clear quarantine.
7. Revalidate the affected quantity when approving. If the lot's affected quantity has changed since the sort was recorded, reject clearance and require a new valid sort.
8. Each affected quarantined descendant must have its own valid sort and approval before its quarantine can be cleared.
9. Do not clear quarantine on a lot while any independent quarantine, unresolved review, or other active hold remains.
10. A rejected sort must leave quarantine active.
11. Repeated approval must not create duplicate clearance events.
12. Every action must be transactional and audited.

### Important zero-quantity schema issue

The current schema has a constraint equivalent to:

`CHECK (affected_qty > 0)`

A quarantined lot can legitimately have zero remaining affected quantity, for example when all units have already been classified as SCRAP.

Inspect the existing schema and design before changing this.

Handle zero affected quantity safely:
- Do not invent a positive quantity.
- Do not bypass the sort or approval audit trail.
- Permit a zero-quantity containment-sort record only when the business rules allow it.
- Make the minimum safe schema change if required.
- Preserve compatibility with the existing database. Do not reset or delete existing data.
- Add tests for zero-quantity sorting and approval.

## 4. Implement audited reading voids

Implement reading-void functionality.

Business rules:

- Deepa may void only her own readings.
- Vikram may void any reading.
- Sanjay must not be allowed to void readings.
- A mandatory non-empty reason is required.
- Keep the original reading record. Never delete it.
- Mark it as voided and preserve the actor, reason, timestamp, and audit event.
- A voided reading must no longer count as a valid reading for classification-history calculations or the two-consecutive-SCRAP trigger.
- Recalculate affected quantities and classification state only when safe.
- If the reading's quantity has already moved downstream through splitting, packing, release, or another operation, reject the void with HTTP 409. Do not attempt an unsafe reversal.
- If no downstream movement has occurred, reverse the original reading's quantity contribution correctly.
- A void must never automatically clear quarantine.
- A void must not silently clear an independent manual hold.
- Preserve quantity conservation.

Use guarded updates and transactions so a failed void cannot leave partially reversed quantities or inconsistent audit history.

## 5. API and permissions

Use endpoint naming consistent with the existing application.

Provide appropriate endpoints for:

- Recording a containment sort.
- Viewing containment-sort history.
- Approving a sort.
- Rejecting a sort.
- Voiding a reading.

Use the existing permission system. Do not hardcode a second, conflicting role system.

Return appropriate status codes for:
- Unauthenticated requests.
- Unauthorized roles.
- Missing records.
- Missing reasons.
- Invalid quantities.
- Incomplete sorts.
- Duplicate operations.
- Unsafe void attempts.
- Stale affected quantities.
- Quarantine-clearance attempts with unresolved obligations.

## 6. Tests

Create comprehensive tests covering:

### Containment sorting
- Valid 100% sort.
- Partial sort cannot clear quarantine.
- Deepa and Vikram performer permissions.
- Only Vikram can approve/reject.
- Rejection requires a reason.
- Approval clears quarantine only when all conditions are satisfied.
- Approval does not clear independent holds or unresolved reviews.
- Each affected descendant requires its own sort approval.
- Stale affected quantity prevents approval.
- Duplicate approval does not duplicate clearance events.
- Zero affected quantity is handled safely.
- Failed approval rolls back correctly.

### Reading voids
- Deepa can void her own reading.
- Deepa cannot void another person's reading.
- Vikram can void another person's reading.
- Sanjay receives 403.
- Missing or empty reason is rejected.
- Original reading remains in history and is marked voided.
- Voided SCRAP reading no longer counts toward consecutive-SCRAP classification.
- Safe void reverses the correct quantity bucket.
- Unsafe void after downstream movement returns 409.
- Void does not clear quarantine or manual holds.
- Quantity conservation remains valid.
- Failed void rolls back completely.

Run the complete test suite. All 65 existing tests must continue passing.

## 7. Documentation

Update relevant sections in:

- `README.md`
- `DECISIONS.md`
- `PROMPTS.md`

Record this complete raw prompt in `PROMPTS.md`.

Preserve all previous prompt history. Do not rewrite unrelated sections.

## 8. Final verification

Run:

`.\.venv311\Scripts\python.exe -m pytest -q`

Verify:
- `/health` succeeds.
- New endpoints appear in `/openapi.json`.
- Existing endpoints remain available.
- The existing database remains intact.
- `APPROACH.md` remains untouched.
- Existing staged and unstaged Git changes are preserved.

Report:
1. Files created and modified.
2. New endpoints and permissions.
3. Containment-sort and approval workflow.
4. Zero-quantity handling and any schema migration.
5. Reading-void behaviour and safety checks.
6. Full test count and results.
7. Any unresolved issues.

Do not start Phase 5.
Do not commit or push.
Stop and wait for my approval after completing Phase 4.

FAILED ATTEMPTS / NOTES (Phase 4)
- First test run of `tests/test_sorts_and_voids.py` failed 1 test (`test_void_reverses_buckets_breaks_scrap_streak_rejects_unsafe_and_preserves_holds`) because step 4 attempted to record a reading on `hold_lot` while its independent manual hold kept it `ON_HOLD` (returning expected 409); updated that step to use a fresh `OPEN` lot for the void-rollback test and also added an explicit pre-split safe `REWORK` void check.
- Schema migration: relaxed `containment_sorts.affected_qty > 0` to `affected_qty >= 0` in `app/schema.sql` and added `_migrate_containment_sorts_zero_qty` in `app/db.py` to migrate existing SQLite databases safely without deleting data.
- `.\.venv311\Scripts\python.exe -m pytest -q` passed all 71 tests (65 existing + 6 Phase 4 suites), with the pre-existing non-failing Starlette `httpx`/`httpx2` deprecation warning.
- Preserved staged/unstaged Git changes, did not modify `APPROACH.md`, did not reset `data/quality_desk.db`, and did not commit or push.


PROMPT 14 (Phase 5 — Dispatch Scanner API-Key Authentication and Fail-Closed Dispatch Verification)
# Phase 5 — Dispatch Scanner API-Key Authentication and Fail-Closed Dispatch Verification

Continue developing the existing Quality Inspection & Scrap Containment Desk project.

## 1. Inspect the existing project first

Read and understand:

- DESIGN.md
- ASSUMPTIONS.md
- DECISIONS.md
- README.md
- PROMPTS.md
- app/schema.sql
- app/db.py
- app/main.py
- app/security.py
- app/permissions.py
- app/containment.py
- app/inspections.py
- app/lot_operations.py
- All existing tests

Treat existing business rules as authoritative. Do not redesign completed functionality.

## 2. Development constraints

- Use Python 3.11 through `.venv311`.
- Preserve all staged and unstaged Git changes.
- Do not reset, recreate, or delete the database.
- Do not modify APPROACH.md.
- Do not break any existing endpoints or workflows.
- Use SQLite transactions and guarded queries where needed.
- Preserve exact quantity conservation and audit history.
- Do not introduce unnecessary dependencies.
- Do not commit or push.
- Do not implement the frontend in this phase.

## 3. Implement Dispatch Scanner API-key authentication

Implement API-key authentication for external dispatch scanners.

Requirements:

- Inspect the existing `api_clients` schema before making changes.
- Use the existing table and permission model if available.
- Support the `X-API-Key` request header.
- Store only a secure hash of API keys in the database. Never store or log plaintext keys.
- Use secure random API-key generation.
- Verify keys using a constant-time comparison where applicable.
- Support the required `dispatch:check` scope.
- Reject missing, invalid, disabled, or incorrectly scoped keys.
- Return HTTP 401 for missing or invalid credentials and HTTP 403 for insufficient permissions.
- Provide a secure, controlled way to provision an API client/key.
- Do not expose stored key hashes through any API response.
- Do not hardcode production API keys in source code or documentation.
- Add appropriate audit events for key provisioning, revocation, and other supported administrative changes.

If the schema needs changes, make a minimal, backward-compatible migration. Do not reset the database.

## 4. Implement the Dispatch Scanner endpoint

Create:

`GET /dispatch/check/{lot_id}`

This endpoint must be strictly read-only.

It must not:
- Update lot quantities.
- Change lot status.
- Create audit events.
- Release a lot.
- Modify genealogy.
- Automatically clear holds or quarantine.

Use the API-key authentication and require `dispatch:check`.

### Allow dispatch only when ALL conditions are satisfied

1. Lot exists.
2. Lot type is `GOOD_PACKED`.
3. Lot quality status is `OPEN`.
4. `packed_good_qty > 0`.
5. All non-released buckets other than `packed_good_qty` are zero.
6. Quantity conservation is valid.
7. No unresolved `REVIEW_REQUIRED` readings exist.
8. No active direct issue or quarantine exists.
9. No active manual hold exists.
10. No other independent blocking condition exists according to the existing business rules.

A quarantined ancestor alone must NOT block an otherwise eligible GOOD_PACKED child, consistent with the existing design.

### Fail-closed behaviour

If:
- A database error occurs.
- Quantity conservation fails.
- The lot has inconsistent state.
- Required genealogy or hold information cannot be verified.
- Any validation is inconclusive.

Then deny dispatch.

Never return an allowed result when verification is incomplete.

### Response

Return a clear JSON response containing:

- `allowed`: true or false.
- `lot_id`.
- `lot_code`, where available.
- `reason`: a clear human-readable explanation.
- Relevant blocking conditions, without exposing sensitive information.

Use appropriate HTTP status codes for authentication and request errors. For a validly authenticated request where dispatch is denied, return a normal JSON denial response rather than treating it as an authentication error.

## 5. Provisioning and revocation

Implement a secure administrative mechanism for creating and revoking scanner API keys.

Requirements:

- Use the existing role/permission model.
- Restrict provisioning and revocation to the authorized role.
- Generate the plaintext API key only once and return it only at creation time.
- Store only its hash.
- Record creation and revocation audit events.
- Never return plaintext keys in subsequent listing or detail endpoints.
- Add a way to disable/revoke compromised keys.
- Prevent revoked or disabled keys from authenticating.

Avoid creating unnecessary administrative endpoints if the existing architecture already provides a suitable mechanism.

## 6. Tests

Create comprehensive tests for:

### API-key authentication
- Missing API key.
- Invalid API key.
- Revoked API key.
- Disabled API client.
- Incorrect scope.
- Valid `dispatch:check` key.
- Plaintext key is not stored in the database.
- Unauthorized provisioning/revocation.
- Successful provisioning and revocation.
- Key hash is never returned in API responses.

### Dispatch checks
- Eligible GOOD_PACKED lot is allowed.
- INCOMING lot is denied.
- REWORK lot is denied.
- OPEN status requirement.
- QUARANTINED lot is denied.
- ON_HOLD lot is denied.
- Zero packed quantity is denied.
- Nonzero invalid buckets are denied.
- Unresolved review is denied.
- Active manual hold is denied.
- Direct quarantine is denied.
- Invalid quantity conservation is denied.
- Packed child with quarantined ancestor can still be allowed if all its own checks pass.
- Released-only or otherwise ineligible lots are denied.
- Unknown lot ID.
- Database or verification failure denies dispatch.
- Dispatch check leaves database contents unchanged.

Run the complete test suite. All 71 previous tests must continue passing.

## 7. Documentation

Update relevant sections in:

- README.md
- DECISIONS.md
- PROMPTS.md

Record this complete raw prompt in PROMPTS.md.

Do not delete or rewrite previous prompt history.

Document the scanner authentication flow and endpoint usage without including any actual API key.

## 8. Final verification

Run:

`.\.venv311\Scripts\python.exe -m pytest -q`

Also verify:

- `/health` succeeds.
- `/openapi.json` includes the new dispatch and administration routes.
- Existing routes remain available.
- The dispatch endpoint is read-only.
- No plaintext API key is stored.
- Existing database data is preserved.
- APPROACH.md remains untouched.
- Existing Git changes are preserved.

Report:

1. Files created and modified.
2. API-key authentication design.
3. Key provisioning and revocation workflow.
4. Dispatch eligibility rules.
5. Fail-closed behaviour.
6. New endpoints and permissions.
7. Full test count and results.
8. Any known limitations or unresolved issues.

Do not start Phase 6.
Do not commit or push.
Stop and wait for my approval after completing Phase 5.

FAILED ATTEMPTS / NOTES (Phase 5)
- First test run of `tests/test_dispatch.py` had 1 failure in `test_dispatch_denies_all_blocking_conditions_and_fails_closed` because monkeypatching `_get_readonly_connection` caused `require_scanner_client` (FastAPI dependency) to raise `HTTPException(503)` with `{"detail": ...}` before `_evaluate_dispatch_eligibility` ran; updated the test to cover both `require_scanner_client` DB-unavailable (`503`) and `_evaluate_dispatch_eligibility` failure (`503` with `{"allowed": false, ...}`) as well as an end-to-end `CONSERVATION_VIOLATION` test.
- Schema migration: added `revoked_at`, `created_by_user_id`, `revoked_by_user_id`, and non-empty `scope` check on `api_clients` (migrated non-destructively via `_migrate_api_clients_table` in `app/db.py`), plus `api_client_events` audit table in `app/schema.sql`.
- `.\.venv311\Scripts\python.exe -m pytest -q` passed all 75 tests (71 existing + 4 Phase 5 suites), with the pre-existing non-failing Starlette `httpx`/`httpx2` deprecation warning.
- Preserved staged/unstaged Git changes, did not modify `APPROACH.md`, did not reset `data/quality_desk.db`, and did not commit or push.


PROMPT 15 (Phase 6 — Complete Frontend for Quality Inspection & Scrap Containment Desk)
# Phase 6 — Complete Frontend for Quality Inspection & Scrap Containment Desk

Continue developing my existing Quality Inspection & Scrap Containment Desk project.

The backend is already implemented across Phases 1–5. Your task is to build a complete, polished, responsive frontend that connects to the existing FastAPI backend.

This is not a prototype or static mockup. All important buttons, forms, tables, filters, actions and dashboard data must work through the actual backend APIs.

## 1. Inspect the existing project first

Before coding, inspect:

- README.md
- DESIGN.md
- ASSUMPTIONS.md
- DECISIONS.md
- PROMPTS.md
- app/main.py
- All files inside app/
- All existing API endpoints and request/response schemas
- All existing tests
- Existing authentication and permission implementation

Understand the actual backend API contracts before building the frontend.

Do not guess endpoint names, request fields, response formats or permissions.

## 2. Development constraints

- Use Python 3.11 and the existing `.venv311`.
- Use HTML5, CSS3 and vanilla JavaScript.
- Serve frontend files through the existing FastAPI application.
- Do not introduce React, Vue, Angular, Node.js or a frontend build system.
- Do not introduce unnecessary dependencies.
- Preserve all existing backend functionality.
- Do not modify APPROACH.md.
- Preserve staged and unstaged Git changes.
- Do not reset, recreate or delete the database.
- Do not commit or push.
- Do not hardcode credentials or scanner API keys.
- Never bypass backend permission checks.
- Do not duplicate business logic in JavaScript.

## 3. Visual design direction

Build a professional industrial quality-management application.

The interface should feel like a modern manufacturing operations dashboard, not a basic student CRUD project.

Design characteristics:

- Clean, modern enterprise dashboard.
- Professional typography.
- Consistent spacing and alignment.
- Light neutral background.
- Dark navy or charcoal sidebar.
- Subtle borders and shadows.
- Clear status badges.
- Professional tables and forms.
- Responsive layout for desktop, tablet and mobile.
- Consistent icons.
- Accessible contrast and readable text.

Use a restrained industrial colour palette:
- Navy/charcoal for navigation.
- Blue for primary actions.
- Green for PASS and successful operations.
- Amber for REWORK and pending actions.
- Red for SCRAP, quarantine and failures.
- Grey for neutral and inactive states.

Avoid excessive gradients, oversized headings, unnecessary animations and decorative charts that do not represent real data.

## 4. Application layout

Create a consistent application shell.

### Sidebar navigation

Include:

1. Dashboard
2. Lots
3. Inspection Desk
4. Rework & Packing
5. Containment
6. Genealogy
7. Dispatch
8. Administration (Vikram only)

Display the logged-in user's name and role.

Provide logout functionality.

Hide or disable navigation actions according to the authenticated user's role, but always rely on backend authorization as the actual security boundary.

### Header

Include:
- Current page title.
- Breadcrumbs where appropriate.
- Logged-in user details.
- Logout action.

## 5. Login screen

Create a polished login page.

Requirements:
- Name and PIN fields.
- Form validation.
- Loading state.
- Clear authentication error messages.
- Successful login redirects to Dashboard.
- Maintain the existing HTTP-only session cookie authentication.
- Use fetch with `credentials: "same-origin"` where appropriate.
- Never store PINs or session tokens in localStorage or sessionStorage.

Use the existing login API. Inspect its actual request and response schema first.

## 6. Dashboard

Create a data-driven dashboard.

Display:
- Total lots.
- Open lots.
- Quarantined lots.
- Lots on hold.
- Rework lots.
- Packed good lots.
- Released quantities.
- Recent inspection activity.
- Recent lot events.
- Lots requiring attention.

Use existing APIs and derive figures from actual returned data.

Do not fabricate sample values or hardcode dashboard statistics.

If an endpoint does not provide enough information, implement only a safe read-only backend endpoint if genuinely necessary. Do not modify business rules merely for dashboard convenience.

Provide useful loading, empty and error states.

## 7. Lot Management

Implement:

- Create lot form.
- Lot listing table.
- Search by lot code.
- Filter by part number.
- Filter by lot type.
- Filter by quality status.
- Lot detail page or panel.
- Quantity bucket breakdown.
- Lot event history.
- Parent and child lot links.
- Link to genealogy.

Display all six quantity buckets:

- Uninspected.
- Available PASS.
- Packed good.
- Released good.
- Rework.
- Scrap.

Display total quantity and conservation status.

Use existing APIs for lot creation, listing, details, and events.

## 8. Inspection Desk

Implement an inspection interface.

Requirements:
- Select or search an eligible lot.
- Display part number and specification.
- Show nominal value and classification bands.
- Enter measurement value.
- Enter inspection quantity.
- Choose incoming or rework inspection context as supported by the backend.
- Submit readings.
- Display classification result.
- Show PASS, REWORK, SCRAP or REVIEW_REQUIRED clearly.
- Display suspicious measurement warnings.
- Display updated lot quantities.
- Show inspection history.
- Show void status and reason for voided readings.

Validate inputs before submission, but let the backend remain authoritative.

Never use JavaScript floating-point arithmetic to reimplement Decimal-based classification.

Do not allow the frontend to bypass lot status or inspection permissions.

## 9. Rework & Packing

Implement the actual backend workflows.

### Rework
- Display eligible lots with rework quantity.
- Create a rework child lot.
- Enter child lot code.
- Enter transfer quantity.
- Display rework cycle.
- Show parent-child relationship.
- Explain when the maximum rework cycle is reached.

### Packing
- Display eligible lots with available PASS quantity.
- Create GOOD_PACKED child lots.
- Enter packed lot code and quantity.
- Display updated parent and child quantities.

### External release
- Display eligible packed lots.
- Allow authorized Sanjay to record external release.
- Display released quantity and event history.

Use the actual role permissions and API responses.

## 10. Containment Desk

Build a dedicated quality-containment interface.

Display:
- Quarantined lots.
- Lots on manual hold.
- Final inspection failures.
- Quarantine reasons.
- Affected descendants.
- Pending containment sorts.
- Pending approvals.

Provide interfaces for:

- Final inspection PASS/FAIL.
- Manual hold.
- Manual hold release.
- Manual quarantine.
- Containment-sort recording.
- Sort completion.
- Vikram approval.
- Vikram rejection with mandatory reason.
- Audited reading voids where permitted.

Display affected quantity, inspected quantity and remaining quantity.

Show clear warnings when:
- A lot is quarantined.
- A sort is incomplete.
- An approval is pending.
- A sort is stale.
- An independent hold remains.
- A lot cannot be cleared.

Do not let the frontend claim quarantine has been cleared until the backend confirms it.

## 11. Genealogy

Create a visual parent-child lot genealogy interface.

Display:
- Root lot.
- Parent lot.
- Child lots.
- Rework generations.
- GOOD_PACKED children.
- Lot types.
- Quantity information.
- Quality status.

Use a simple visual tree or connected hierarchy.

The hierarchy must come from the actual genealogy API.

Do not invent parent-child relationships.

Provide navigation to individual lot details.

## 12. Dispatch

Create a dispatch verification screen.

Requirements:
- Enter or select a lot ID.
- Call the actual `GET /dispatch/check/{lot_id}` endpoint.
- Display ALLOWED or DENIED prominently.
- Display the returned reason.
- Display blocking conditions.
- Display dispatchable quantity when allowed.

Do not place scanner API keys in frontend JavaScript.

The dispatch scanner API-key mechanism is an external integration, not a browser-side secret.

If the existing human frontend cannot securely call the scanner endpoint without exposing an API key, explain this limitation and provide an appropriate safe interface. Do not embed a scanner key in HTML, CSS, JavaScript, environment values exposed to the browser, or local storage.

## 13. Administration

Vikram-only administration page.

Implement:
- List scanner API clients.
- Provision a scanner API client.
- Display the newly generated plaintext API key only once.
- Provide a copy action.
- Explain that the key cannot be retrieved again.
- Display active/revoked state.
- Revoke a client.
- View API-client audit events.

Never expose stored key hashes or plaintext keys after initial provisioning.

## 14. Shared frontend behaviour

Implement:

- Centralized API request helper.
- Correct HTTP error handling.
- Authentication expiry handling.
- Loading indicators.
- Success and error notifications.
- Form validation.
- Confirmation dialogs for destructive or irreversible actions.
- Empty states.
- Responsive tables.
- Pagination if useful.
- Accessible labels and keyboard-friendly interactions.

Do not use alert boxes for every action.

Use clear feedback for `401`, `403`, `404`, `409`, `422` and `503` responses.

Prevent duplicate form submissions while a request is in progress.

## 15. Backend integration rules

Every action must call the correct existing backend endpoint.

Before implementing a page:
1. Inspect the corresponding backend route.
2. Understand its required request fields.
3. Understand its response fields.
4. Understand its role permissions.
5. Implement the frontend against that contract.

If an existing backend endpoint is insufficient, explain why before changing the backend. Make only minimal, backward-compatible changes.

Do not simulate successful API responses.

Do not use hardcoded demo data in the finished application.

## 16. Suggested frontend file structure

Use a clean structure such as:

- `app/static/index.html`
- `app/static/css/styles.css`
- `app/static/js/api.js`
- `app/static/js/auth.js`
- `app/static/js/dashboard.js`
- `app/static/js/lots.js`
- `app/static/js/inspections.js`
- `app/static/js/operations.js`
- `app/static/js/containment.js`
- `app/static/js/genealogy.js`
- `app/static/js/dispatch.js`
- `app/static/js/admin.js`
- `app/static/js/app.js`

You may adjust the structure if the existing architecture suggests a better arrangement.

Keep code modular and readable.

## 17. Testing

Test the frontend and backend integration.

At minimum verify:

- Login success and failure.
- Logout.
- Role-specific navigation.
- Dashboard data loading.
- Lot creation and search.
- Lot detail and event history.
- Inspection submission and classification display.
- Rework child creation.
- Packing.
- External release.
- Final inspection.
- Manual holds and release.
- Containment-sort workflow.
- Approval and rejection.
- Reading voids.
- Genealogy display.
- Dispatch denial and allowance.
- API-client administration.
- Authentication expiry.
- Network and server errors.
- Responsive layout.

All previous 75 backend tests must continue passing.

Add appropriate frontend integration or browser tests if the existing environment supports them. Do not add an unnecessary large testing framework just for this phase.

## 18. Documentation

Update:
- README.md
- DECISIONS.md
- PROMPTS.md

Record this complete raw prompt in PROMPTS.md.

Document:
- How to start the application.
- How to open the frontend.
- Supported roles.
- Main features.
- Testing commands.

Do not modify APPROACH.md.

## 19. Final verification

Use:

`.\.venv311\Scripts\python.exe -m pytest -q`

Start the server using the existing Python 3.11 environment and verify the frontend in an actual browser if browser testing is available.

Check:
- Login page loads.
- Authenticated dashboard works.
- All main pages render.
- API integrations work.
- No JavaScript console errors.
- No broken routes or missing assets.
- Existing backend endpoints remain functional.
- All 75 previous tests pass.
- Git changes are preserved.
- Existing database is intact.

## 20. Final report

Report:

1. Files created and modified.
2. Frontend architecture.
3. Pages and workflows implemented.
4. Backend APIs integrated.
5. Role-specific behaviour.
6. Browser/manual testing results.
7. Full pytest results.
8. Known limitations.
9. Exact commands to run the finished application.

Do not commit or push.

Stop after Phase 6 and wait for my approval.

FAILED ATTEMPTS / NOTES (Phase 6)
- Initial test run of `tests/test_frontend.py` failed 1 assertion because the test passed `affected_qty: 4` when 4 `uninspected_qty` + 4 `available_pass_qty` = 8 blocked units remained on the lot; corrected the test payload to `affected_qty: 8, inspected_qty: 8`.
- Port 8080 was already bound on localhost by an external process during live browser verification, so the temporary browser verification server ran against an isolated scratch database on port 18080 without touching `data/quality_desk.db`.
- Live browser verification caught a stale heading count (`Registered Scanner API Clients (0)`) in `app/static/js/admin.js` immediately after provisioning a client; updated `admin.js` to refresh `#clients-heading` alongside the table body.
- `.\.venv311\Scripts\python.exe -m pytest -q` passed all 77 tests (75 backend + 2 frontend integration/static-asset tests) after the final edit, with the pre-existing non-failing Starlette `httpx`/`httpx2` deprecation warning.
- Preserved staged/unstaged Git changes, did not modify `APPROACH.md`, did not reset `data/quality_desk.db`, and did not commit or push.