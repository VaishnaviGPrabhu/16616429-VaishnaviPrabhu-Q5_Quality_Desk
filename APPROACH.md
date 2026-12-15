**My Approach – Quality Inspection & Scrap Containment Desk**

**1. Understanding the Problem**
In manufacturing, parts have to be checked against exact measurements and quality standards before they ever reach a customer. Right now, keeping track of those checks manually makes it easy for defective items to slip through or for unverified batches to get shipped out by mistake. I am building the Quality Inspection & Scrap Containment Desk to give inspectors a straightforward way to log measurements, classify parts, track defects, and lock down batches under quarantine so nothing unverified gets dispatched.

**2. Proposed Solution**
I am building a role-based web application where team members only see and do what their specific role requires. Through the platform, users will be able to:

* Create and manage production lots.
* Log inspection measurements directly against part specs.
* Automatically classify parts as `PASS`, `REWORK`, or `SCRAP` based on predefined rules.
* Split lots to separate usable quantities from defective ones while keeping parent-child lot history intact.
* Trigger quarantine on affected lots whenever a quality issue pops up.
* Run containment sorting and require explicit Quality Head sign-off before lifting a quarantine.
* Query a read-only dispatch API to verify if a packed lot is actually cleared to ship.

The core goal is simple: keep clean, traceable quality records and block defective or unverified parts from leaving the floor.

**3. Technology Choices**

* **Backend:** Python with FastAPI — keeps REST API development and business logic clean, fast, and easy to structure.
* **Database:** SQLite — since the app is meant to run locally without needing a separate database server setup, SQLite fits naturally.
* **Frontend:** Plain HTML, CSS, and JavaScript — builds a lightweight, responsive interface without unnecessary framework overhead.

This stack keeps everything self-contained and easy to spin up locally on port `8080`.

**4. Important Business Rules**
While mapping out the system, I focused on enforcing a few strict rules so the data stays reliable:

* Every measurement is checked directly against its specific part specification.
* Parts must be accurately categorized into `PASS`, `REWORK`, or `SCRAP`.
* Total part quantities must always balance out—nothing can be lost or duplicated during lot splitting, inspection, packing, or rework.
* A part gets a maximum of two rework cycles; if it fails after that, it automatically becomes terminal `SCRAP`.
* Specific quality triggers must immediately put the affected quantities into quarantine.
* Quarantined batches require 100% containment sorting and formal Quality Head approval before they can be cleared.
* If a parent lot runs into a quality issue, any good sub-lots that were already packed beforehand stay unaffected and are not automatically quarantined.
* Any edits or voids to past inspections must include a clear reason and remain visible in the audit log.
* The dispatch check defaults to a hard "no"—if a lot's eligibility cannot be verified with certainty, dispatch is blocked.

**5. Implementation Plan**
I am breaking the build down into clear, sequential steps:

1. Set up the FastAPI project structure and SQLite database schema.
2. Build user authentication and role-based access control.
3. Implement part specifications and production lot creation.
4. Code the measurement logging and automatic `PASS`/`REWORK`/`SCRAP` classification logic.
5. Add lot splitting, rework cycle limits, and parent-child genealogy tracking.
6. Build the quarantine triggers and containment sorting approval workflows.
7. Create the read-only dispatch eligibility API.
8. Put together the role-specific frontend screens.
9. Run thorough tests across normal workflows, edge cases, and strict rule violations.

**6. Testing Approach**
My testing will center around making sure the business rules hold up under edge cases, not just happy paths. I plan to test boundary measurement values to confirm accurate `PASS`, `REWORK`, and `SCRAP` classifications, and run strict quantity checks across lot splits to ensure no units disappear or duplicate. I will also verify rework cycle caps, consecutive scrap triggers, quarantine isolation for pre-packed sub-lots, audit trails on voided inspections, and containment-sort sign-offs. Finally, I will test the dispatch endpoint to make sure only fully verified, packed good lots get approved while every uncertain or restricted lot gets rejected.

**7. Current Status and Limitations**
Right now, the upfront design, database assumptions, user roles, part specs, and business rules are documented and ready (`ASSUMPTIONS.md`, `DESIGN.md`, `APPROACH.md`, `DECISIONS.md`). Actual code implementation, frontend integration, and testing are up next. A few operational edge cases documented in the assumptions may still need quick confirmation from stakeholders where the initial problem statement left exact behavior open to interpretation.