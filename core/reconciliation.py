"""Output controls: independent re-checks that the records agree with each other and with the rules.

Each check recomputes its answer from the raw tables (not from the code that enforces the control), so a
bug or a direct database edit shows up here. Running the reconciliation is itself an audited action.
"""
import json
import re
import sqlite3
from collections import Counter, defaultdict
from dataclasses import dataclass, field

from core import approval_token, audit
from core import policy_params as P
from core.access import can
from core.ai.masking import PII_RUN
from core.cases import load_case
from core.rules.engine import evaluate
from core.rules.validation import validate_entry

HEX_HASH = re.compile(r"\b[0-9a-f]{32,}\b")  # hashes are long and often contain digit runs; they are not identifiers
PROTECTED_COLUMN = re.compile(r"gender|\bsex\b|religio|ethnic|\brace\b|agama|suku|marital|perkawinan", re.I)
DECIDING = ("approved", "disbursed", "awaiting_second_approval")


@dataclass(frozen=True)
class Check:
    id: str
    title: str
    control: str  # what it proves, in control language
    passed: bool
    detail: str
    items: list = field(default_factory=list)  # offending records, empty when passed


def _check(id_, title, control, items, ok_detail, checked):
    items = sorted(items)
    detail = ok_detail if not items else f"{len(items)} problem(s) among {checked} record(s) checked"
    return Check(id_, title, control, not items, detail, items)


def _apps(conn):
    return conn.execute("SELECT * FROM applications ORDER BY id").fetchall()


def _latest_run_ids(conn):
    return {r[0]: r[1] for r in conn.execute("SELECT application_id, MAX(id) FROM check_runs GROUP BY application_id")}


# ---- individual checks --------------------------------------------------------------------------

def status_matches_history(conn):
    bad = []
    apps = _apps(conn)
    for a in apps:
        last = conn.execute("SELECT to_status FROM workflow_events WHERE application_id=? ORDER BY id DESC LIMIT 1",
                            (a["id"],)).fetchone()
        if last is None or last[0] != a["status"]:
            bad.append(f"{a['id']}: status '{a['status']}' but history says '{last[0] if last else 'nothing'}'")
    return _check("REC-01", "Status agrees with its history", "Accounting records are complete and current",
                  bad, "Every application's status equals the last step in its history.", len(apps))


def audit_chain_intact(conn):
    ok, bad_id = audit.verify_chain(conn)
    n = conn.execute("SELECT COUNT(*) FROM audit_log").fetchone()[0]
    return Check("REC-02", "Audit log hash chain", "Audit trail cannot be altered unnoticed", ok,
                 f"{n} entries chained without a break." if ok else f"Chain breaks at entry #{bad_id}.",
                 [] if ok else [f"entry #{bad_id}"])


def audit_covers_records(conn):
    events = Counter((r["application_id"], f"workflow.{r['event']}") for r in conn.execute(
        "SELECT application_id, event FROM workflow_events WHERE event != 'registered'"))
    audited = Counter((r["entity_id"], r["action"]) for r in conn.execute(
        "SELECT entity_id, action FROM audit_log WHERE action LIKE 'workflow.%' AND action NOT LIKE '%.denied'"))
    runs = Counter(("checks", r[0]) for r in conn.execute("SELECT application_id FROM check_runs"))
    audited_runs = Counter(("checks", r["entity_id"]) for r in conn.execute(
        "SELECT entity_id FROM audit_log WHERE action='checks.run'"))
    bad = [f"{k[0]} {k[1]}: recorded but not audited" for k in (events - audited)]
    bad += [f"{k[0]} {k[1]}: audited but no record" for k in (audited - events)]
    bad += [f"{k[1]}: rule run without audit entry" for k in (runs - audited_runs)]
    bad += [f"{k[1]}: audit entry without rule run" for k in (audited_runs - runs)]
    return _check("REC-03", "Every workflow step and rule run is audited", "Every transaction leaves an audit entry",
                  bad, "Workflow history and rule runs match the audit log one to one.",
                  sum(events.values()) + sum(runs.values()))


def decision_trail_complete(conn):
    latest = _latest_run_ids(conn)
    bad = []
    apps = _apps(conn)
    for a in apps:
        rows = conn.execute("SELECT stage, decision FROM approvals WHERE check_run_id=?",
                            (latest.get(a["id"]),)).fetchall() if a["id"] in latest else []
        stages = {(r["stage"], r["decision"]) for r in rows}
        needs_second = a["amount"] > P.SECOND_APPROVER_THRESHOLD  # recomputed from the amount, not from stored results
        status = a["status"]
        if status in ("approved", "disbursed"):
            if (1, "approve") not in stages:
                bad.append(f"{a['id']}: {status} without a first approval")
            if needs_second and (2, "approve") not in stages:
                bad.append(f"{a['id']}: above Rp {P.SECOND_APPROVER_THRESHOLD:,} but no second approval")
            if not needs_second and any(s == 2 for s, _ in stages):
                bad.append(f"{a['id']}: second approval recorded where none is required")
        elif status == "awaiting_second_approval":
            if (1, "approve") not in stages or not needs_second:
                bad.append(f"{a['id']}: waiting for a second approval it does not need or has not earned")
        elif status == "rejected":
            if not any(d == "reject" for _, d in stages):
                bad.append(f"{a['id']}: rejected without a recorded rejection")
        elif status in ("submitted", "in_review", "awaiting_approval") and stages:
            bad.append(f"{a['id']}: decisions recorded while {status}")
        # 'analyzed' is exempt: a reopened case keeps its old rejection on the previous rule run until re-checked
        n_events = conn.execute(
            "SELECT COUNT(*) FROM workflow_events WHERE application_id=? AND (event LIKE 'approve_stage%'"
            " OR event LIKE 'reject_stage%')", (a["id"],)).fetchone()[0]
        n_rows = conn.execute("SELECT COUNT(*) FROM approvals WHERE application_id=?", (a["id"],)).fetchone()[0]
        if n_events != n_rows:
            bad.append(f"{a['id']}: {n_rows} approval record(s) but {n_events} history event(s)")
    return _check("REC-04", "Approvals match the authorisation rules", "Transactions are authorised as required (dual approval)",
                  bad, "Every approved loan has the approvals its amount requires, and nothing more.", len(apps))


def approvers_are_distinct(conn):
    bad = [f"{r['application_id']}: {r['approver']} gave both approvals" for r in conn.execute(
        "SELECT application_id, approver FROM approvals WHERE decision='approve' GROUP BY check_run_id, approver"
        " HAVING COUNT(*) > 1")]
    n = conn.execute("SELECT COUNT(*) FROM approvals").fetchone()[0]
    return _check("REC-05", "Two approvals come from two people", "Dual approval is not bypassed by one person",
                  bad, "No approver gave both approvals on the same case.", n)


def segregation_of_duties(conn):
    prepared = defaultdict(set)
    for q in ("SELECT id, created_by FROM applications", "SELECT application_id, run_by FROM check_runs",
              "SELECT application_id, created_by FROM extractions",
              "SELECT application_id, actor FROM workflow_events WHERE event IN ('registered','submitted')"):
        for app_id, user in conn.execute(q):
            prepared[app_id].add(user)
    bad = []
    for sql, what in (("SELECT application_id, approver AS who FROM approvals", "approved"),
                      ("SELECT application_id, reviewer AS who FROM reviews", "reviewed"),
                      ("SELECT application_id, released_by AS who FROM disbursements", "released funds for")):
        for r in conn.execute(sql):
            if r["who"] in prepared[r["application_id"]]:
                bad.append(f"{r['application_id']}: {r['who']} prepared and {what} the same application")
    for r in conn.execute("SELECT d.application_id, d.released_by FROM disbursements d JOIN approvals a"
                          " ON a.application_id = d.application_id AND a.approver = d.released_by"):
        bad.append(f"{r[0]}: {r[1]} approved and released funds for the same application")
    n = sum(conn.execute(sql).fetchone()[0] for sql in ("SELECT COUNT(*) FROM approvals",
                                                        "SELECT COUNT(*) FROM reviews",
                                                        "SELECT COUNT(*) FROM disbursements"))
    return _check("REC-06", "Nobody checks their own work", "Segregation of duties between preparing, approving and releasing",
                  bad, "No person appears in two conflicting roles on the same application.", n)


def review_gate_respected(conn):
    latest = _latest_run_ids(conn)
    bad = []
    apps = [a for a in _apps(conn) if a["status"] in DECIDING]
    for a in apps:
        run_id = latest.get(a["id"])
        stored = json.loads(conn.execute("SELECT result FROM check_runs WHERE id=?", (run_id,)).fetchone()[0])
        done = {r["review_type"]: r["finding"] for r in conn.execute(
            "SELECT review_type, finding FROM reviews WHERE check_run_id=?", (run_id,))}
        for needed in stored["escalations"]:
            if done.get(needed) != "cleared":
                bad.append(f"{a['id']}: {a['status']} but {needed} is {done.get(needed, 'missing')}")
    return _check("REC-07", "Required reviews were cleared before approval", "Independent verification precedes authorisation",
                  bad, "Every approved case had all its required reviews recorded and cleared.", len(apps))


def disbursements_reconcile(conn):
    bad = []
    disbursed = {a["id"]: a for a in _apps(conn) if a["status"] == "disbursed"}
    paid = {r["application_id"]: r for r in conn.execute("SELECT * FROM disbursements")}
    for loan_id in disbursed.keys() - paid.keys():
        bad.append(f"{loan_id}: marked disbursed but no disbursement record")
    for loan_id in paid.keys() - disbursed.keys():
        bad.append(f"{loan_id}: disbursement record but status is not disbursed")
    for loan_id in disbursed.keys() & paid.keys():
        if paid[loan_id]["amount"] != disbursed[loan_id]["amount"]:
            bad.append(f"{loan_id}: released Rp {paid[loan_id]['amount']:,} but approved Rp {disbursed[loan_id]['amount']:,}")
    total_paid = sum(r["amount"] for r in paid.values())
    total_disbursed = sum(a["amount"] for a in disbursed.values())
    detail = f"Disbursed total Rp {total_paid:,} equals the approved amounts of {len(disbursed)} loan(s)."
    if total_paid != total_disbursed and not bad:
        bad.append(f"totals differ: released Rp {total_paid:,} vs approved Rp {total_disbursed:,}")
    return _check("REC-08", "Funds released equal amounts approved", "Output totals reconcile to approved transactions",
                  bad, detail, len(disbursed) + len(paid))


TIME_DEPENDENT_FLAGS = {"DOC_COLLATERAL_DUPLICATE"}


def rule_results_current(conn):
    """Re-perform the rules now and compare with what was stored when the case was submitted."""
    bad = []
    latest = _latest_run_ids(conn)
    apps = [a for a in _apps(conn) if a["status"] not in ("submitted", "analyzed") and a["id"] in latest]
    for a in apps:
        stored = json.loads(conn.execute("SELECT result FROM check_runs WHERE id=?", (latest[a["id"]],)).fetchone()[0])
        now = evaluate(load_case(conn, a["id"]))
        # DOC_COLLATERAL_DUPLICATE depends on other applications' current status (an earlier one may be rejected
        # later), so it is not part of the "same inputs, same result" comparison.
        old_codes = {f["code"] for f in stored["flags"]} - TIME_DEPENDENT_FLAGS
        now_codes = now.flag_codes - TIME_DEPENDENT_FLAGS
        if old_codes != now_codes or stored["score"] != now.score:
            bad.append(f"{a['id']}: stored flags {sorted(old_codes)} score {stored['score']}, "
                       f"now {sorted(now_codes)} score {now.score}")
    return _check("REC-09", "Rule results can be reproduced", "Independent re-performance of processing controls",
                  bad, "Re-running the rules gives the same flags and score as were stored.", len(apps))


def inputs_valid(conn):
    bad = []
    apps = _apps(conn)
    for a in apps:
        issues = validate_entry(a["product"], a["amount"], a["tenor_months"], a["collateral_type"], a["collateral_value"])
        nid = conn.execute("SELECT national_id FROM applicants WHERE id=?", (a["applicant_id"],)).fetchone()[0]
        if len(nid) != P.NATIONAL_ID_LENGTH or not nid.isdigit():
            issues.append("national ID malformed")
        bad += [f"{a['id']}: {i}" for i in issues]
    return _check("REC-10", "All stored applications meet the input limits", "Input controls hold for every record",
                  bad, "Amount, tenor, collateral and ID format are within policy for every application.", len(apps))


def no_identifiers_in_logs(conn):
    bad = []
    # Complete literal statements (names cannot be bound as parameters, so none is ever built from a variable)
    sources = (("audit_log", "SELECT id AS k, details AS v FROM audit_log WHERE details IS NOT NULL"),
               ("ai_outputs", "SELECT id AS k, text AS v FROM ai_outputs WHERE text IS NOT NULL"),
               ("workflow_events", "SELECT id AS k, note AS v FROM workflow_events WHERE note IS NOT NULL"),
               ("reviews", "SELECT id AS k, notes AS v FROM reviews WHERE notes IS NOT NULL"),
               ("approvals", "SELECT id AS k, reason AS v FROM approvals WHERE reason IS NOT NULL"),
               ("ai_cache", "SELECT key AS k, value AS v FROM ai_cache WHERE value IS NOT NULL"),
               ("ai_calls", "SELECT id AS k, detail AS v FROM ai_calls WHERE detail IS NOT NULL"))
    total = 0
    for table, sql in sources:
        for r in conn.execute(sql):
            total += 1
            if PII_RUN.search(HEX_HASH.sub("", r["v"])):
                bad.append(f"{table} #{r['k']}: contains a long digit sequence (possible ID or account number)")
    return _check("REC-11", "No identifiers in logs or AI output", "Sensitive data does not leak into records or AI text",
                  bad, "No unmasked national ID or account number appears in the audit log, AI outputs or notes.", total)


def protected_attributes_absent(conn):
    bad = []
    tables = [r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")]
    # pragma_table_info(name) is the table-valued form of PRAGMA table_info, so the table name is a joined value
    for r in conn.execute("SELECT m.name AS t, p.name AS c FROM sqlite_master m, pragma_table_info(m.name) p"
                          " WHERE m.type = 'table'"):
        if PROTECTED_COLUMN.search(r["c"]):
            bad.append(f"{r['t']}.{r['c']}")
    return _check("REC-12", "No protected-attribute columns exist", "Bias control: gender, religion, ethnicity and marital status are not stored",
                  bad, f"None of {len(tables)} tables has a gender, religion, ethnicity or marital-status column.", len(tables))


def approval_tokens_valid(conn):
    """Recompute every approval token and check approvals against the approver's limit recorded at the time."""
    marker = conn.execute("SELECT value FROM schema_info WHERE key='approval_tokens_from_id'").fetchone()
    first = int(marker[0]) if marker else 1
    bad, legacy, checked = [], 0, 0
    for r in conn.execute("SELECT a.*, p.amount AS loan_amount FROM approvals a"
                          " JOIN applications p ON p.id = a.application_id ORDER BY a.id"):
        if r["id"] < first:
            legacy += 1  # recorded before tokens existed: nothing to recompute
            continue
        checked += 1
        label = f"{r['application_id']} stage {r['stage']} ({r['approver']})"
        if not r["token"]:
            bad.append(f"{label}: no approval token")
        elif r["token"] != approval_token.expected_for(conn, r):
            bad.append(f"{label}: token does not match the decision, amount, reason or rule result")
        if r["decision"] == "approve" and (r["approver_limit"] is None or r["loan_amount"] > r["approver_limit"]):
            bad.append(f"{label}: approved Rp {r['loan_amount']:,} above the approver's recorded limit")
    note = f" ({legacy} older approval(s) predate tokens and are not checked)" if legacy else ""
    return _check("REC-13", "Approval tokens match their decisions",
                  "Authorisation evidence is bound to the decision and within the approver's authority",
                  bad, f"All {checked} approval token(s) recompute correctly and every approval is within its limit.{note}",
                  checked)


def disbursement_vouchers_valid(conn):
    """Vouchers are numbered in sequence without gaps, and each release went to the borrower's verified account."""
    marker = conn.execute("SELECT value FROM schema_info WHERE key='disbursement_vouchers_from_id'").fetchone()
    first = int(marker[0]) if marker else 1
    bad, legacy, checked, ids = [], 0, 0, []
    for r in conn.execute("SELECT d.*, a.applicant_id FROM disbursements d"
                          " JOIN applications a ON a.id = d.application_id ORDER BY d.id"):
        if r["id"] < first:
            legacy += 1  # released before vouchers existed
            continue
        checked += 1
        ids.append(r["id"])
        label = f"{r['application_id']} ({r['voucher_no'] or 'no voucher'})"
        if r["voucher_no"] != f"DV-{r['id']:06d}":
            bad.append(f"{label}: voucher number is missing or out of sequence")
        on_file = re.sub(r"\D", "", conn.execute("SELECT account_no FROM applicants WHERE id=?",
                                                  (r["applicant_id"],)).fetchone()[0])
        released_to = re.sub(r"\D", "", r["account_no"] or "")
        if not released_to:
            bad.append(f"{label}: no borrower account recorded")
        elif released_to != on_file:
            bad.append(f"{label}: released to an account that is not the borrower's account on file")
        else:
            stmt = conn.execute("SELECT fields FROM documents WHERE application_id=? AND doc_type='bank_statement'",
                                (r["application_id"],)).fetchone()
            if stmt is None or re.sub(r"\D", "", str(json.loads(stmt[0]).get("account_no", ""))) != released_to:
                bad.append(f"{label}: the bank statement does not show the account the funds went to")
    gaps = sorted(set(range(first, max(ids) + 1)) - set(ids)) if ids else []
    if gaps:
        bad.append("voucher number(s) missing from the sequence: " + ", ".join(f"DV-{n:06d}" for n in gaps))
    note = f" ({legacy} older release(s) predate vouchers and are not checked)" if legacy else ""
    return _check("REC-14", "Disbursement vouchers and borrower accounts check out",
                  "Funds go out against pre-numbered vouchers to the borrower's verified account",
                  bad, f"{checked} voucher(s) are in sequence with no gaps and went to the borrower's own account.{note}",
                  checked)


def quarantined_documents_controlled(conn):
    """Documents held back from every model (policy DOC-9): audited, never used afterwards, flagged for a human."""
    bad = []
    rows = conn.execute("SELECT application_id, doc_type, quarantined_at FROM document_quarantine").fetchall()
    held = Counter((r["application_id"], r["doc_type"]) for r in rows)
    audited = Counter()
    for r in conn.execute("SELECT entity_id, details FROM audit_log WHERE action = 'ai.injection_blocked'"):
        audited[(r["entity_id"], json.loads(r["details"]).get("doc_type"))] += 1
    bad += [f"{k[0]} {k[1]}: quarantined but not audited" for k in (held - audited)]
    bad += [f"{k[0]} {k[1]}: audited as quarantined but no quarantine record" for k in (audited - held)]
    first = {}
    for r in rows:
        key = (r["application_id"], r["doc_type"])
        first[key] = min(first.get(key, r["quarantined_at"]), r["quarantined_at"])
    for r in conn.execute("SELECT application_id, doc_type, created_at FROM extractions WHERE status = 'ok'"):
        since = first.get((r["application_id"], r["doc_type"]))
        if since is not None and r["created_at"] >= since:
            bad.append(f"{r['application_id']} {r['doc_type']}: fields were accepted after the document was quarantined")
    latest = _latest_run_ids(conn)
    status = {a["id"]: a["status"] for a in _apps(conn)}
    for app_id in sorted({k[0] for k in held}):
        if status.get(app_id) in (None, "submitted", "analyzed") or app_id not in latest:
            continue  # not submitted yet: there is no decision to protect
        stored = json.loads(conn.execute("SELECT result FROM check_runs WHERE id=?", (latest[app_id],)).fetchone()[0])
        if "DOC_INJECTION_SUSPECTED" not in {f["code"] for f in stored["flags"]}:
            bad.append(f"{app_id}: a document is quarantined but the stored rule result has no DOC_INJECTION_SUSPECTED flag")
    return _check("REC-15", "Quarantined documents are controlled", "Instructions hidden in documents never reach a model unnoticed",
                  bad, "Every quarantined document is audited, no fields were accepted from it afterwards, and its case carries the flag.",
                  len(rows))


CHECKS = [status_matches_history, audit_chain_intact, audit_covers_records, decision_trail_complete,
          approvers_are_distinct, segregation_of_duties, review_gate_respected, disbursements_reconcile,
          rule_results_current, inputs_valid, no_identifiers_in_logs, protected_attributes_absent,
          approval_tokens_valid, disbursement_vouchers_valid, quarantined_documents_controlled]
CHECK_IDS = [f"REC-{i:02d}" for i in range(1, len(CHECKS) + 1)]


def run_all(conn: sqlite3.Connection, actor: str, role: str) -> list[Check]:
    """Run every check and record that it was run (and the outcome) in the audit log."""
    if not can(role, "report.view"):
        audit.append(conn, actor, role, "reconciliation.denied")
        raise PermissionError(f"role '{role}' may not run the reconciliation")
    results = [check(conn) for check in CHECKS]
    audit.append(conn, actor, role, "reconciliation.run", details={
        "passed": sum(c.passed for c in results), "failed": [c.id for c in results if not c.passed]})
    return results


# ---- totals and monitoring (read-only) ---------------------------------------------------------

def totals(conn: sqlite3.Connection) -> dict:
    by_status = {r["status"]: (r["n"], r["total"]) for r in conn.execute(
        "SELECT status, COUNT(*) AS n, SUM(amount) AS total FROM applications GROUP BY status")}
    released = conn.execute("SELECT COALESCE(SUM(amount), 0), COUNT(*) FROM disbursements").fetchone()
    approved = sum(by_status.get(s, (0, 0))[1] for s in ("approved", "disbursed"))
    return {
        "by_status": by_status,
        "approved_amount": approved,
        "disbursed_amount": released[0],
        "disbursed_count": released[1],
        "awaiting_release_amount": by_status.get("approved", (0, 0))[1],
        "second_approver_cases": conn.execute("SELECT COUNT(*) FROM applications WHERE amount > ?",
                                              (P.SECOND_APPROVER_THRESHOLD,)).fetchone()[0],
    }


def monitoring(conn: sqlite3.Connection) -> dict:
    """Operational signals for supervisors: how the AI is behaving and what the controls blocked."""
    one = lambda q, *a: conn.execute(q, a).fetchone()[0]
    explanations = one("SELECT COUNT(*) FROM ai_outputs WHERE kind='explanation'")
    fallbacks = one("SELECT COUNT(*) FROM ai_outputs WHERE kind='explanation' AND source='fallback'")
    return {
        "explanations": explanations,
        "explanation_fallbacks": fallbacks,
        "policy_answers": {r["source"]: r["n"] for r in conn.execute(
            "SELECT source, COUNT(*) AS n FROM ai_outputs WHERE kind='policy_answer' GROUP BY source")},
        "extractions": {r["status"]: r["n"] for r in conn.execute(
            "SELECT status, COUNT(*) AS n FROM extractions GROUP BY status")},
        "denied_actions": {r["action"]: r["n"] for r in conn.execute(
            "SELECT action, COUNT(*) AS n FROM audit_log WHERE action LIKE '%.denied' GROUP BY action")},
        "ai_calls": {r["status"]: r["n"] for r in conn.execute(
            "SELECT status, COUNT(*) AS n FROM ai_calls GROUP BY status")},
        "ai_cached_results": one("SELECT COUNT(*) FROM ai_cache"),
        "failed_logins": one("SELECT COUNT(*) FROM audit_log WHERE action='login.failed'"),
        "lockouts": one("SELECT COUNT(*) FROM audit_log WHERE action='account.locked'"),
    }
