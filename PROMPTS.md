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

