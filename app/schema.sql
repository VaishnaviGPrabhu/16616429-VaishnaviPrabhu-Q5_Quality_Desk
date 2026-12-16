-- Quality Inspection & Scrap Containment Desk — initial SQLite schema.

CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL UNIQUE,
    role TEXT NOT NULL CHECK (role IN ('INSPECTOR', 'PRODUCTION_LEAD', 'QUALITY_HEAD')),
    pin_hash TEXT NOT NULL,
    active INTEGER NOT NULL DEFAULT 1 CHECK (active IN (0, 1)),
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
);

CREATE TABLE IF NOT EXISTS api_clients (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL UNIQUE,
    key_hash TEXT NOT NULL UNIQUE,
    scope TEXT NOT NULL CHECK (length(trim(scope)) > 0),
    active INTEGER NOT NULL DEFAULT 1 CHECK (active IN (0, 1)),
    created_by_user_id INTEGER REFERENCES users(id),
    revoked_by_user_id INTEGER REFERENCES users(id),
    revoked_at TEXT,
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
);

CREATE TABLE IF NOT EXISTS api_client_events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    api_client_id INTEGER NOT NULL REFERENCES api_clients(id),
    event_type TEXT NOT NULL CHECK (event_type IN ('PROVISIONED', 'REVOKED')),
    actor_user_id INTEGER REFERENCES users(id),
    details_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
);

CREATE TABLE IF NOT EXISTS sessions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    token_hash TEXT NOT NULL UNIQUE,
    user_id INTEGER NOT NULL REFERENCES users(id),
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    expires_at TEXT NOT NULL,
    revoked_at TEXT
);

CREATE TABLE IF NOT EXISTS part_specs (
    part_number TEXT PRIMARY KEY,
    nominal_mm TEXT,
    nominal_tolerance_mm TEXT,
    pass_min_mm TEXT NOT NULL,
    pass_max_mm TEXT NOT NULL,
    rework_min_mm TEXT,
    rework_max_mm TEXT,
    scrap_below_mm TEXT,
    scrap_above_mm TEXT,
    review_policy TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
);

CREATE TABLE IF NOT EXISTS lots (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    lot_code TEXT NOT NULL UNIQUE,
    part_number TEXT NOT NULL REFERENCES part_specs(part_number),
    parent_lot_id INTEGER REFERENCES lots(id),
    root_lot_id INTEGER REFERENCES lots(id),
    lot_type TEXT NOT NULL CHECK (lot_type IN ('INCOMING', 'REWORK', 'GOOD_PACKED')),
    rework_cycle INTEGER NOT NULL DEFAULT 0 CHECK (rework_cycle BETWEEN 0 AND 2),
    quality_status TEXT NOT NULL DEFAULT 'OPEN'
        CHECK (quality_status IN ('OPEN', 'ON_HOLD', 'QUARANTINED', 'CLOSED')),
    total_qty INTEGER NOT NULL DEFAULT 0 CHECK (total_qty >= 0),
    uninspected_qty INTEGER NOT NULL DEFAULT 0 CHECK (uninspected_qty >= 0),
    available_pass_qty INTEGER NOT NULL DEFAULT 0 CHECK (available_pass_qty >= 0),
    packed_good_qty INTEGER NOT NULL DEFAULT 0 CHECK (packed_good_qty >= 0),
    released_good_qty INTEGER NOT NULL DEFAULT 0 CHECK (released_good_qty >= 0),
    rework_qty INTEGER NOT NULL DEFAULT 0 CHECK (rework_qty >= 0),
    scrap_qty INTEGER NOT NULL DEFAULT 0 CHECK (scrap_qty >= 0),
    quarantine_reason TEXT,
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    updated_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    CHECK (total_qty = uninspected_qty + available_pass_qty + packed_good_qty
           + released_good_qty + rework_qty + scrap_qty),
    CHECK (parent_lot_id IS NULL OR parent_lot_id <> id)
);

CREATE TABLE IF NOT EXISTS inspection_readings (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    lot_id INTEGER NOT NULL REFERENCES lots(id),
    inspector_user_id INTEGER NOT NULL REFERENCES users(id),
    sequence_no INTEGER NOT NULL CHECK (sequence_no > 0),
    measured_value TEXT NOT NULL CHECK (length(trim(measured_value)) > 0),
    classification TEXT NOT NULL
        CHECK (classification IN ('PASS', 'REWORK', 'SCRAP', 'REVIEW_REQUIRED')),
    review_reason TEXT CHECK (review_reason IN ('SUSPICIOUS', 'UNSPECIFIED_REGION')),
    is_terminal_scrap INTEGER NOT NULL DEFAULT 0 CHECK (is_terminal_scrap IN (0, 1)),
    terminal_scrap_reason TEXT,
    is_valid INTEGER NOT NULL DEFAULT 1 CHECK (is_valid IN (0, 1)),
    is_suspicious INTEGER NOT NULL DEFAULT 0 CHECK (is_suspicious IN (0, 1)),
    quantity INTEGER NOT NULL DEFAULT 1 CHECK (quantity > 0),
    notes TEXT,
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    UNIQUE (lot_id, sequence_no),
    CHECK (
        (classification = 'REVIEW_REQUIRED' AND review_reason IS NOT NULL)
        OR (classification <> 'REVIEW_REQUIRED' AND review_reason IS NULL)
    ),
    CHECK (
        (is_terminal_scrap = 1
            AND classification = 'SCRAP'
            AND terminal_scrap_reason = 'MAX_REWORK_CYCLES_EXCEEDED')
        OR (is_terminal_scrap = 0 AND terminal_scrap_reason IS NULL)
    )
);

CREATE TABLE IF NOT EXISTS reading_voids (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    reading_id INTEGER NOT NULL UNIQUE REFERENCES inspection_readings(id),
    voided_by_user_id INTEGER NOT NULL REFERENCES users(id),
    reason TEXT NOT NULL CHECK (length(trim(reason)) > 0),
    original_measured_value TEXT NOT NULL,
    original_classification TEXT NOT NULL
        CHECK (original_classification IN ('PASS', 'REWORK', 'SCRAP', 'REVIEW_REQUIRED')),
    original_review_reason TEXT
        CHECK (original_review_reason IN ('SUSPICIOUS', 'UNSPECIFIED_REGION')),
    original_quantity INTEGER NOT NULL CHECK (original_quantity > 0),
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
);

CREATE TABLE IF NOT EXISTS final_inspections (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    lot_id INTEGER NOT NULL REFERENCES lots(id),
    result TEXT NOT NULL CHECK (result IN ('PASS', 'FAIL')),
    performed_by_user_id INTEGER NOT NULL REFERENCES users(id),
    reason TEXT,
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    CHECK (
        (result = 'FAIL' AND reason IS NOT NULL AND length(trim(reason)) > 0)
        OR result = 'PASS'
    )
);

CREATE TABLE IF NOT EXISTS lot_events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    lot_id INTEGER NOT NULL REFERENCES lots(id),
    event_type TEXT NOT NULL CHECK (event_type IN (
        'CREATED', 'INSPECTED', 'TERMINAL_SCRAP', 'REVIEW_REQUIRED', 'VOIDED',
        'FINAL_INSPECTION_PASSED', 'FINAL_INSPECTION_FAILED',
        'HELD', 'HOLD_RELEASED', 'QUARANTINED', 'QUARANTINE_PROPAGATED',
        'CONTAINMENT_SORT_RECORDED', 'CONTAINMENT_SORT_APPROVED',
        'CONTAINMENT_SORT_REJECTED', 'QUARANTINE_CLEARED',
        'SPLIT', 'PACKED', 'RELEASE_RECORDED'
    )),
    actor_user_id INTEGER REFERENCES users(id),
    details_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
);

CREATE TABLE IF NOT EXISTS containment_sorts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    lot_id INTEGER NOT NULL REFERENCES lots(id),
    quarantine_event_id INTEGER NOT NULL REFERENCES lot_events(id),
    affected_qty INTEGER NOT NULL CHECK (affected_qty >= 0),
    inspected_qty INTEGER NOT NULL DEFAULT 0
        CHECK (inspected_qty >= 0 AND inspected_qty <= affected_qty),
    outcome TEXT,
    performed_by_user_id INTEGER NOT NULL REFERENCES users(id),
    performed_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    status TEXT NOT NULL DEFAULT 'IN_PROGRESS' CHECK (
        status IN ('IN_PROGRESS', 'COMPLETED_PENDING_APPROVAL', 'APPROVED', 'REJECTED')
    ),
    approved_by_user_id INTEGER REFERENCES users(id),
    approved_at TEXT,
    approval_reason TEXT,
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    CHECK (
        (status IN ('IN_PROGRESS', 'COMPLETED_PENDING_APPROVAL')
            AND approved_by_user_id IS NULL
            AND approved_at IS NULL
            AND approval_reason IS NULL)
        OR
        (status IN ('APPROVED', 'REJECTED')
            AND approved_by_user_id IS NOT NULL
            AND approved_at IS NOT NULL
            AND approval_reason IS NOT NULL
            AND length(trim(approval_reason)) > 0)
    ),
    CHECK (
        status = 'IN_PROGRESS'
        OR (inspected_qty = affected_qty
            AND outcome IS NOT NULL
            AND length(trim(outcome)) > 0)
    )
);

CREATE INDEX IF NOT EXISTS idx_sessions_user_id ON sessions(user_id);
CREATE INDEX IF NOT EXISTS idx_sessions_expires_at ON sessions(expires_at);
CREATE INDEX IF NOT EXISTS idx_lots_parent_lot_id ON lots(parent_lot_id);
CREATE INDEX IF NOT EXISTS idx_lots_root_lot_id ON lots(root_lot_id);
CREATE INDEX IF NOT EXISTS idx_readings_lot_sequence
    ON inspection_readings(lot_id, sequence_no);
CREATE INDEX IF NOT EXISTS idx_final_inspections_lot_created
    ON final_inspections(lot_id, created_at);
CREATE INDEX IF NOT EXISTS idx_containment_sorts_lot_created
    ON containment_sorts(lot_id, created_at);
CREATE INDEX IF NOT EXISTS idx_lot_events_lot_created
    ON lot_events(lot_id, created_at);
CREATE INDEX IF NOT EXISTS idx_api_client_events_client_created
    ON api_client_events(api_client_id, created_at);
