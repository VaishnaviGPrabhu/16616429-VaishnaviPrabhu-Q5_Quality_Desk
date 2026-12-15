# My Approach – Quality Inspection & Scrap Containment Desk

## 1. Understanding the Problem

In manufacturing, parts have to be checked against exact measurements and quality standards before they ever reach a customer. Keeping track of those checks manually makes it easy for defective items to slip through or for unverified batches to get shipped out by mistake.

I am building the Quality Inspection & Scrap Containment Desk to give inspectors a straightforward way to log measurements, classify parts, track defects, and lock down batches under quarantine so nothing unverified gets dispatched.

## 2. Proposed Solution

I am building a role-based web application where team members can perform activities according to their assigned responsibilities.

Through the platform, users will be able to:

- Create and manage production lots.
- Log inspection measurements directly against part specifications.
- Automatically classify parts as `PASS`, `REWORK`, `SCRAP`, or `REVIEW` based on predefined rules.
- Split lots to separate usable quantities from defective ones while keeping parent-child lot history intact.
- Trigger quarantine on affected lots whenever a quality issue is detected.
- Run containment sorting and require explicit Quality Head approval before lifting a quarantine.
- Query a read-only dispatch API to verify whether a packed lot is cleared for dispatch.

The core goal is to maintain accurate, traceable quality records and prevent defective or unverified parts from leaving the factory.

## 3. Technology Choices

- **Backend:** Python with FastAPI – provides a structured way to develop REST APIs and handle application business logic.
- **Database:** SQLite – suitable for a locally running application without requiring a separate database server.
- **Frontend:** Plain HTML, CSS, and JavaScript – provides a lightweight interface without unnecessary framework overhead.

This technology stack keeps the application self-contained and allows it to run locally on port `8080`.

## 4. Important Business Rules

While designing the system, I focused on enforcing strict rules to maintain data accuracy and prevent incorrect operations:

- Every measurement must be checked against the specification of its corresponding part.
- Parts must be classified accurately as `PASS`, `REWORK`, `SCRAP`, or `REVIEW`.
- Total part quantities must always remain balanced. No quantity should be lost or duplicated during lot splitting, inspection, packing, or rework.
- A lot can undergo a maximum of two rework cycles. If it fails again after the second cycle, it must become terminal `SCRAP`.
- Specific quality triggers must place the affected quantities under quarantine.
- Quarantined quantities require 100% containment sorting and formal Quality Head approval before quarantine can be cleared.
- If a parent lot encounters a quality issue, previously packed good sub-lots should not automatically become quarantined.
- Any corrections or voids to previous inspections must include a reason and remain visible in the audit history.
- The dispatch check must follow a fail-closed approach. If a lot's eligibility cannot be verified, dispatch must be blocked.

## 5. Implementation Plan

I divided the development process into sequential stages:

1. Set up the FastAPI project structure and SQLite database schema.
2. Implement user authentication and role-based access control.
3. Implement part specifications and production lot creation.
4. Develop measurement recording and automatic classification logic.
5. Implement lot splitting, rework cycle limits, and parent-child genealogy tracking.
6. Develop quarantine triggers and containment-sorting approval workflows.
7. Create the read-only dispatch eligibility API.
8. Build the role-specific frontend screens.
9. Perform testing across normal workflows, edge cases, and business-rule violations.

The initial project structure, database schema, database initialization, demo-user seeding, and health-check endpoint have been implemented and verified. The remaining stages will be developed incrementally.

## 6. Testing Approach

My testing approach focuses on verifying that the application follows the defined business rules, including edge cases and invalid operations.

I plan to test boundary measurement values to confirm accurate `PASS`, `REWORK`, `SCRAP`, and `REVIEW` classifications. I will also test quantity conservation during lot splitting and rework to ensure that no units disappear or get counted twice.

Additional testing will cover rework cycle limits, consecutive SCRAP triggers, quarantine propagation, preservation of previously packed good sub-lots, audited inspection voids, containment-sort approval, and dispatch restrictions.

The dispatch endpoint will be tested to ensure that only eligible packed good lots are approved and that uncertain, quarantined, or otherwise restricted lots are denied.

The initial database constraints and health-check endpoint have already undergone manual verification. Comprehensive automated testing remains to be implemented.

## 7. Current Status and Limitations

The initial design, database schema, user roles, part specifications, and business rules have been documented in `DESIGN.md` and `ASSUMPTIONS.md`.

The initial FastAPI and SQLite foundation has also been implemented and verified. This includes database initialization, creation of the documented tables, demo-user and part-specification seeding, PIN hashing verification, quantity-conservation constraint verification, and a working health-check endpoint.

However, user login, inspection workflows, lot management, lot splitting, rework, quarantine, containment sorting, dispatch functionality, frontend integration, and comprehensive automated testing are still pending.

Some operational assumptions may also require stakeholder confirmation where the original problem statement does not specify exact behaviour.