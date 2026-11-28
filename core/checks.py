"""Service layer: run the rules for an application on behalf of a user, store and audit the result."""
import json
import sqlite3
from datetime import datetime, timezone

from core import audit, workflow
from core.access import can
from core.cases import load_case
from core.db import transaction
from core.rules.engine import CaseResult, evaluate


def run_checks(conn: sqlite3.Connection, loan_id: str, actor: str, role: str) -> CaseResult:
    if not can(role, "application.run_checks"):
        audit.append(conn, actor, role, "checks.denied", "application", loan_id)
        raise PermissionError(f"role '{role}' may not run checks")
    workflow.assert_editable(conn, loan_id, "Rule checks")
    result = evaluate(load_case(conn, loan_id))
    with transaction(conn):
        cur = conn.execute(
            "INSERT INTO check_runs (application_id, run_by, run_at, rules_version, result) VALUES (?,?,?,?,?)",
            (loan_id, actor, datetime.now(timezone.utc).isoformat(timespec="seconds"), result.rules_version,
             json.dumps(result.to_dict(), ensure_ascii=False, default=str)),
        )
        workflow.on_checks_run(conn, loan_id, cur.lastrowid, actor, role)
        audit.append(conn, actor, role, "checks.run", "application", loan_id, {
            "valid": result.valid, "flags": sorted(result.flag_codes), "score": result.score,
            "grade": result.grade, "risk_level": result.risk_level, "rules_version": result.rules_version,
            "check_run_id": cur.lastrowid,
        })
    return result


def latest_result(conn: sqlite3.Connection, loan_id: str) -> dict | None:
    row = conn.execute(
        "SELECT result FROM check_runs WHERE application_id=? ORDER BY id DESC LIMIT 1", (loan_id,)).fetchone()
    return json.loads(row["result"]) if row else None
