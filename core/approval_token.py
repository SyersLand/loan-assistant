"""Approval token: a SHA-256 that binds one approve or reject decision to everything it was based on.

The token covers the application, the rule run (through the hash of its stored result), the stage, the decision,
the approver, the loan amount, the approver's personal limit, the written reason, the time and, for a second
approval, the first approver's token. Changing any of those afterwards makes the recomputed token differ, and the
reconciliation (REC-13) reports it.

This is a hash, not a digital signature: there is no secret key, so it detects accidental or careless change but
anyone who can edit the database file and knows the recipe could recompute it. A real deployment would sign it
with a key held outside the application database.
"""
import hashlib
import json

TOKEN_PREFIX = "AT-"
SHORT_LENGTH = 16


def compute(application_id, check_run_id, stage, decision, approver, amount, approver_limit, reason, created_at,
            result_sha256, prior_token) -> str:
    body = json.dumps(
        [application_id, check_run_id, stage, decision, approver, amount, approver_limit, reason or "", created_at,
         result_sha256, prior_token or ""], ensure_ascii=True, separators=(",", ":"))
    return hashlib.sha256(body.encode("utf-8")).hexdigest()


def result_digest(conn, check_run_id: int) -> str:
    """SHA-256 of the stored rule-run result (check_runs rows cannot be changed)."""
    text = conn.execute("SELECT result FROM check_runs WHERE id=?", (check_run_id,)).fetchone()[0]
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def expected_for(conn, row) -> str:
    """Recompute the token of a stored approval row from today's records."""
    amount = conn.execute("SELECT amount FROM applications WHERE id=?", (row["application_id"],)).fetchone()[0]
    prior = None
    if row["stage"] == 2:
        found = conn.execute("SELECT token FROM approvals WHERE check_run_id=? AND stage=1",
                             (row["check_run_id"],)).fetchone()
        prior = found[0] if found else None
    return compute(row["application_id"], row["check_run_id"], row["stage"], row["decision"], row["approver"],
                   amount, row["approver_limit"], row["reason"], row["created_at"],
                   result_digest(conn, row["check_run_id"]), prior)


def short(token) -> str:
    """What the screens show: AT- and the first 16 characters in groups of four (never a long run of digits)."""
    if not token:
        return "none (recorded before tokens existed)"
    return TOKEN_PREFIX + "-".join(token[i:i + 4] for i in range(0, SHORT_LENGTH, 4))
