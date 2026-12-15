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