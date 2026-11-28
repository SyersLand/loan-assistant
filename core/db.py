"""SQLite connection and schema."""
import os
import sqlite3
from contextlib import contextmanager
from pathlib import Path

DEFAULT_DB = Path(__file__).resolve().parent.parent / "data" / "loan_assistant.db"

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    username        TEXT PRIMARY KEY,
    display_name    TEXT NOT NULL,
    role            TEXT NOT NULL CHECK (role IN
                        ('loan_analyst','approver','compliance_officer','supervisor')),
    password_salt   TEXT NOT NULL,
    password_hash   TEXT NOT NULL,
    active          INTEGER NOT NULL DEFAULT 1,
    failed_attempts INTEGER NOT NULL DEFAULT 0,
    locked_until    TEXT,
    approval_limit  INTEGER CHECK (approval_limit IS NULL OR approval_limit >= 0)
);

-- Synthetic data. No gender, religion, ethnicity or marital-status columns exist on purpose (policy AI-2).
CREATE TABLE IF NOT EXISTS applicants (
    id                       TEXT PRIMARY KEY,
    full_name                TEXT NOT NULL,
    national_id              TEXT NOT NULL,
    date_of_birth            TEXT NOT NULL,
    city                     TEXT NOT NULL,
    employer_name            TEXT NOT NULL,
    declared_monthly_income  INTEGER NOT NULL,
    existing_monthly_debt    INTEGER NOT NULL DEFAULT 0,
    late_payments_12m        INTEGER NOT NULL DEFAULT 0,
    prior_defaults           INTEGER NOT NULL DEFAULT 0,
    is_pep                   INTEGER NOT NULL DEFAULT 0,
    customer_since           INTEGER,
    account_no               TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS applications (
    id                 TEXT PRIMARY KEY,
    applicant_id       TEXT NOT NULL REFERENCES applicants(id),
    product            TEXT NOT NULL CHECK (product IN ('personal','vehicle','mortgage')),
    amount             INTEGER NOT NULL,
    tenor_months       INTEGER NOT NULL,
    purpose            TEXT NOT NULL,
    collateral_type    TEXT,
    collateral_value   INTEGER,
    status             TEXT NOT NULL DEFAULT 'submitted',
    created_at         TEXT NOT NULL,
    created_by         TEXT NOT NULL
);

-- fields: what the document states (JSON). raw_text: the same content as plain text,
-- which is what the AI extractor reads. Rules never read raw_text directly.
CREATE TABLE IF NOT EXISTS documents (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    application_id TEXT NOT NULL REFERENCES applications(id),
    doc_type       TEXT NOT NULL CHECK (doc_type IN
                       ('national_id','payslip','bank_statement','employment_letter','collateral_cert')),
    fields         TEXT NOT NULL,
    raw_text       TEXT NOT NULL
);

-- The bank's own transaction records for the applicant's account (trusted source).
CREATE TABLE IF NOT EXISTS transactions (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    applicant_id TEXT NOT NULL REFERENCES applicants(id),
    txn_date     TEXT NOT NULL,
    txn_type     TEXT NOT NULL CHECK (txn_type IN
                     ('salary','transfer_in','transfer_out','cash_deposit',
                      'cash_withdrawal','purchase','bill_payment','loan_payment')),
    direction    TEXT NOT NULL CHECK (direction IN ('credit','debit')),
    amount       INTEGER NOT NULL,
    counterparty TEXT,
    note         TEXT
);
CREATE INDEX IF NOT EXISTS idx_txn_applicant ON transactions(applicant_id, txn_date);

-- Every rule run is kept; rows are never changed or removed (evidence for reviewers).
CREATE TABLE IF NOT EXISTS check_runs (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    application_id TEXT NOT NULL REFERENCES applications(id),
    run_by         TEXT NOT NULL,
    run_at         TEXT NOT NULL,
    rules_version  TEXT NOT NULL,
    result         TEXT NOT NULL
);
CREATE TRIGGER IF NOT EXISTS check_runs_no_update BEFORE UPDATE ON check_runs
BEGIN SELECT RAISE(ABORT, 'check_runs is append-only'); END;
CREATE TRIGGER IF NOT EXISTS check_runs_no_delete BEFORE DELETE ON check_runs
BEGIN SELECT RAISE(ABORT, 'check_runs is append-only'); END;

-- Fields a model extracted from a document. Only status 'ok' rows are ever used by the rules.
CREATE TABLE IF NOT EXISTS extractions (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    application_id TEXT NOT NULL REFERENCES applications(id),
    doc_type       TEXT NOT NULL,
    provider       TEXT NOT NULL,
    status         TEXT NOT NULL CHECK (status IN ('ok','rejected')),
    fields         TEXT,
    problems       TEXT NOT NULL,
    created_by     TEXT NOT NULL,
    created_at     TEXT NOT NULL
);
CREATE TRIGGER IF NOT EXISTS extractions_no_update BEFORE UPDATE ON extractions
BEGIN SELECT RAISE(ABORT, 'extractions is append-only'); END;
CREATE TRIGGER IF NOT EXISTS extractions_no_delete BEFORE DELETE ON extractions
BEGIN SELECT RAISE(ABORT, 'extractions is append-only'); END;

-- Documents held back from every AI model because their text looked like an order to the model (policy DOC-9).
-- Only the names of the patterns that matched and a hash of the text are kept, never the text itself.
CREATE TABLE IF NOT EXISTS document_quarantine (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    application_id TEXT NOT NULL REFERENCES applications(id),
    doc_type       TEXT NOT NULL CHECK (doc_type IN
                       ('national_id','payslip','bank_statement','employment_letter','collateral_cert')),
    patterns       TEXT NOT NULL,
    text_sha256    TEXT NOT NULL,
    scanner        TEXT NOT NULL,
    quarantined_by TEXT NOT NULL,
    quarantined_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS document_quarantine_application ON document_quarantine(application_id);
CREATE TRIGGER IF NOT EXISTS document_quarantine_no_update BEFORE UPDATE ON document_quarantine
BEGIN SELECT RAISE(ABORT, 'document_quarantine is append-only'); END;
CREATE TRIGGER IF NOT EXISTS document_quarantine_no_delete BEFORE DELETE ON document_quarantine
BEGIN SELECT RAISE(ABORT, 'document_quarantine is append-only'); END;

-- Explanations and policy answers shown to users, with how they were produced.
CREATE TABLE IF NOT EXISTS ai_outputs (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    kind           TEXT NOT NULL CHECK (kind IN ('explanation','policy_answer')),
    application_id TEXT REFERENCES applications(id),
    provider       TEXT NOT NULL,
    source         TEXT NOT NULL,
    text           TEXT NOT NULL,
    problems       TEXT NOT NULL,
    prompt_sha256  TEXT NOT NULL,
    created_by     TEXT NOT NULL,
    created_at     TEXT NOT NULL
);
CREATE TRIGGER IF NOT EXISTS ai_outputs_no_update BEFORE UPDATE ON ai_outputs
BEGIN SELECT RAISE(ABORT, 'ai_outputs is append-only'); END;
CREATE TRIGGER IF NOT EXISTS ai_outputs_no_delete BEFORE DELETE ON ai_outputs
BEGIN SELECT RAISE(ABORT, 'ai_outputs is append-only'); END;

-- Workflow. applications.status is the current state; workflow_events is its full history.
CREATE TABLE IF NOT EXISTS workflow_events (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    application_id TEXT NOT NULL REFERENCES applications(id),
    event          TEXT NOT NULL,
    actor          TEXT NOT NULL,
    role           TEXT,
    from_status    TEXT,
    to_status      TEXT NOT NULL,
    note           TEXT,
    check_run_id   INTEGER,
    created_at     TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_events_app ON workflow_events(application_id, id);

CREATE TABLE IF NOT EXISTS reviews (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    application_id TEXT NOT NULL REFERENCES applications(id),
    check_run_id   INTEGER NOT NULL REFERENCES check_runs(id),
    review_type    TEXT NOT NULL CHECK (review_type IN ('compliance_review','document_verification')),
    finding        TEXT NOT NULL CHECK (finding IN ('cleared','not_cleared')),
    notes          TEXT NOT NULL,
    reviewer       TEXT NOT NULL,
    created_at     TEXT NOT NULL,
    UNIQUE (check_run_id, review_type)
);

CREATE TABLE IF NOT EXISTS approvals (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    application_id TEXT NOT NULL REFERENCES applications(id),
    check_run_id   INTEGER NOT NULL REFERENCES check_runs(id),
    stage          INTEGER NOT NULL CHECK (stage IN (1,2)),
    decision       TEXT NOT NULL CHECK (decision IN ('approve','reject')),
    approver       TEXT NOT NULL,
    reason         TEXT,
    created_at     TEXT NOT NULL,
    approver_limit INTEGER,  -- the approver's personal limit when the decision was made
    token          TEXT,     -- SHA-256 binding this decision to its inputs (core/approval_token.py)
    UNIQUE (check_run_id, stage)
);

CREATE TABLE IF NOT EXISTS schema_info (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS disbursements (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    application_id TEXT NOT NULL UNIQUE REFERENCES applications(id),
    amount         INTEGER NOT NULL,
    released_by    TEXT NOT NULL,
    released_at    TEXT NOT NULL,
    voucher_no     TEXT,  -- pre-numbered disbursement voucher, DV-000001, DV-000002, ...
    account_no     TEXT   -- borrower account the funds were released to (verified against the bank statement)
);

CREATE TRIGGER IF NOT EXISTS workflow_events_no_update BEFORE UPDATE ON workflow_events
BEGIN SELECT RAISE(ABORT, 'workflow_events is append-only'); END;
CREATE TRIGGER IF NOT EXISTS workflow_events_no_delete BEFORE DELETE ON workflow_events
BEGIN SELECT RAISE(ABORT, 'workflow_events is append-only'); END;
CREATE TRIGGER IF NOT EXISTS reviews_no_update BEFORE UPDATE ON reviews
BEGIN SELECT RAISE(ABORT, 'reviews is append-only'); END;
CREATE TRIGGER IF NOT EXISTS reviews_no_delete BEFORE DELETE ON reviews
BEGIN SELECT RAISE(ABORT, 'reviews is append-only'); END;
CREATE TRIGGER IF NOT EXISTS approvals_no_update BEFORE UPDATE ON approvals
BEGIN SELECT RAISE(ABORT, 'approvals is append-only'); END;
CREATE TRIGGER IF NOT EXISTS approvals_no_delete BEFORE DELETE ON approvals
BEGIN SELECT RAISE(ABORT, 'approvals is append-only'); END;
CREATE TRIGGER IF NOT EXISTS disbursements_no_update BEFORE UPDATE ON disbursements
BEGIN SELECT RAISE(ABORT, 'disbursements is append-only'); END;
CREATE TRIGGER IF NOT EXISTS disbursements_no_delete BEFORE DELETE ON disbursements
BEGIN SELECT RAISE(ABORT, 'disbursements is append-only'); END;

-- Usage ledger for metered AI calls: one row per attempt that was sent. Counters cannot be rewritten or erased.
CREATE TABLE IF NOT EXISTS ai_calls (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    ts            REAL NOT NULL,
    day           TEXT NOT NULL,
    kind          TEXT NOT NULL,
    est_tokens    INTEGER NOT NULL,
    input_tokens  INTEGER,
    output_tokens INTEGER,
    status        TEXT NOT NULL,
    detail        TEXT
);
CREATE INDEX IF NOT EXISTS idx_ai_calls_ts ON ai_calls(ts);
CREATE INDEX IF NOT EXISTS idx_ai_calls_day ON ai_calls(day);
CREATE TRIGGER IF NOT EXISTS ai_calls_counters_fixed BEFORE UPDATE ON ai_calls
WHEN OLD.ts != NEW.ts OR OLD.day != NEW.day OR OLD.kind != NEW.kind OR OLD.est_tokens != NEW.est_tokens
BEGIN SELECT RAISE(ABORT, 'ai_calls counters are immutable'); END;
CREATE TRIGGER IF NOT EXISTS ai_calls_no_delete BEFORE DELETE ON ai_calls
BEGIN SELECT RAISE(ABORT, 'ai_calls is append-only'); END;

-- Validated model results, so re-running the same case does not call the API again.
CREATE TABLE IF NOT EXISTS ai_cache (
    key            TEXT PRIMARY KEY,
    kind           TEXT NOT NULL,
    application_id TEXT,
    doc_type       TEXT,
    engine         TEXT NOT NULL,
    value          TEXT NOT NULL,
    created_at     TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS watchlist (
    id        INTEGER PRIMARY KEY AUTOINCREMENT,
    name      TEXT NOT NULL,
    list_type TEXT NOT NULL,
    reason    TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS audit_log (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    ts          TEXT NOT NULL,
    actor       TEXT NOT NULL,
    role        TEXT,
    action      TEXT NOT NULL,
    entity_type TEXT,
    entity_id   TEXT,
    details     TEXT NOT NULL,
    prev_hash   TEXT NOT NULL,
    hash        TEXT NOT NULL
);

CREATE TRIGGER IF NOT EXISTS audit_log_no_update
BEFORE UPDATE ON audit_log
BEGIN
    SELECT RAISE(ABORT, 'audit_log is append-only');
END;

CREATE TRIGGER IF NOT EXISTS audit_log_no_delete
BEFORE DELETE ON audit_log
BEGIN
    SELECT RAISE(ABORT, 'audit_log is append-only');
END;
"""


def db_path() -> Path:
    return Path(os.environ.get("LOAN_DB_PATH", DEFAULT_DB))


def connect(path=None, check_same_thread: bool = True) -> sqlite3.Connection:
    """Open a connection in autocommit mode (callers manage transactions explicitly)."""
    p = Path(path) if path else db_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(p, isolation_level=None, check_same_thread=check_same_thread)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys=ON")
    return conn


def _add_column(conn: sqlite3.Connection, table: str, column: str, statement: str) -> None:
    """Run a complete, literal ALTER TABLE statement when the column is missing (names cannot be bound
    parameters, so the statement is written out in full by the caller and never assembled from parts)."""
    if conn.execute("SELECT 1 FROM pragma_table_info(?) WHERE name = ?", (table, column)).fetchone() is None:
        conn.execute(statement)


def init_schema(conn: sqlite3.Connection) -> None:
    """Create missing tables and bring an older database up to date without touching its rows."""
    conn.executescript(SCHEMA)
    _add_column(conn, "users", "approval_limit",
                "ALTER TABLE users ADD COLUMN approval_limit INTEGER CHECK (approval_limit IS NULL OR approval_limit >= 0)")
    _add_column(conn, "approvals", "approver_limit", "ALTER TABLE approvals ADD COLUMN approver_limit INTEGER")
    _add_column(conn, "approvals", "token", "ALTER TABLE approvals ADD COLUMN token TEXT")
    _add_column(conn, "disbursements", "voucher_no", "ALTER TABLE disbursements ADD COLUMN voucher_no TEXT")
    _add_column(conn, "disbursements", "account_no", "ALTER TABLE disbursements ADD COLUMN account_no TEXT")
    conn.execute("CREATE UNIQUE INDEX IF NOT EXISTS disbursements_voucher_unique ON disbursements(voucher_no)")
    # Approvals recorded before tokens existed have none. Everything from this id on must carry a valid token.
    conn.execute("INSERT OR IGNORE INTO schema_info (key, value) VALUES ('approval_tokens_from_id',"
                 " (SELECT CAST(COALESCE(MAX(id), 0) + 1 AS TEXT) FROM approvals))")
    # Same for disbursement vouchers: releases made before vouchers existed are exempt, later ones must have one.
    conn.execute("INSERT OR IGNORE INTO schema_info (key, value) VALUES ('disbursement_vouchers_from_id',"
                 " (SELECT CAST(COALESCE(MAX(id), 0) + 1 AS TEXT) FROM disbursements))")


@contextmanager
def transaction(conn: sqlite3.Connection):
    """All-or-nothing block on an autocommit connection. audit.append joins it instead of opening its own."""
    conn.execute("BEGIN IMMEDIATE")
    try:
        yield conn
    except BaseException:
        conn.execute("ROLLBACK")
        raise
    else:
        conn.execute("COMMIT")
