"""Result cache for metered AI calls, keyed by application, document and content.

Only validated output from the real model is cached, never template fallbacks, so a later run can still try the
model. Cached values are the masked model output; they are re-validated on every read like fresh output.
"""
import hashlib
import json
import sqlite3
from datetime import datetime, timezone


def make_key(kind: str, application_id: str, doc_type: str, model: str, content: str) -> str:
    material = json.dumps([kind, application_id or "", doc_type or "", model, content], ensure_ascii=False)
    return hashlib.sha256(material.encode("utf-8")).hexdigest()


def get(conn: sqlite3.Connection, key: str):
    row = conn.execute("SELECT value, engine FROM ai_cache WHERE key=?", (key,)).fetchone()
    return (row["value"], row["engine"]) if row else None


def put(conn: sqlite3.Connection, key: str, kind: str, application_id: str | None, doc_type: str | None,
        engine: str, value: str) -> None:
    conn.execute(
        "INSERT OR IGNORE INTO ai_cache (key, kind, application_id, doc_type, engine, value, created_at)"
        " VALUES (?,?,?,?,?,?,?)",
        (key, kind, application_id, doc_type, engine, value,
         datetime.now(timezone.utc).isoformat(timespec="seconds")))
