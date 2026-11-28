"""Append-only, hash-chained audit log.

Triggers in the schema block UPDATE and DELETE. Each row also stores the hash of the
previous row, so verify_chain() detects edits made by bypassing the triggers. It cannot
detect deletion of the newest rows. Never put raw ID/account numbers or secrets in details.
"""
import hashlib
import json
import sqlite3
from datetime import datetime, timezone

GENESIS = "0" * 64


def _hash(prev_hash, ts, actor, role, action, entity_type, entity_id, details) -> str:
    payload = json.dumps(
        [prev_hash, ts, actor, role, action, entity_type, entity_id, details],
        ensure_ascii=False,
        separators=(",", ":"),
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def append(
    conn: sqlite3.Connection,
    actor: str,
    role: str | None,
    action: str,
    entity_type: str | None = None,
    entity_id=None,
    details: dict | None = None,
) -> int:
    """Add one entry and return its id.

    Opens its own transaction (connection must be autocommit) unless the caller already has one open,
    in which case the entry commits or rolls back together with the caller's work."""
    ts = datetime.now(timezone.utc).isoformat(timespec="microseconds")
    entity_id = None if entity_id is None else str(entity_id)
    details_json = json.dumps(details or {}, sort_keys=True, ensure_ascii=False, separators=(",", ":"))

    own = not conn.in_transaction
    if own:
        conn.execute("BEGIN IMMEDIATE")
    try:
        last = conn.execute("SELECT hash FROM audit_log ORDER BY id DESC LIMIT 1").fetchone()
        prev_hash = last["hash"] if last else GENESIS
        h = _hash(prev_hash, ts, actor, role, action, entity_type, entity_id, details_json)
        cur = conn.execute(
            "INSERT INTO audit_log (ts, actor, role, action, entity_type, entity_id, details, prev_hash, hash)"
            " VALUES (?,?,?,?,?,?,?,?,?)",
            (ts, actor, role, action, entity_type, entity_id, details_json, prev_hash, h),
        )
        if own:
            conn.execute("COMMIT")
    except Exception:
        if own:
            conn.execute("ROLLBACK")
        raise
    return cur.lastrowid


def verify_chain(conn: sqlite3.Connection) -> tuple[bool, int | None]:
    """Return (ok, id of first bad row or None)."""
    prev = GENESIS
    for r in conn.execute("SELECT * FROM audit_log ORDER BY id"):
        expected = _hash(
            prev, r["ts"], r["actor"], r["role"], r["action"], r["entity_type"], r["entity_id"], r["details"]
        )
        if r["prev_hash"] != prev or r["hash"] != expected:
            return False, r["id"]
        prev = r["hash"]
    return True, None


def recent(conn: sqlite3.Connection, limit: int = 200) -> list[sqlite3.Row]:
    return conn.execute("SELECT * FROM audit_log ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
