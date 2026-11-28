"""Loan workflow with its controls: authorisation, segregation of duties, independent review, dual approval.

Every state change runs in one database transaction together with its history row and audit entry.
The UI only calls these functions; it never writes workflow state itself.

submitted -> analyzed -> in_review -> awaiting_approval -> awaiting_second_approval -> approved -> disbursed
                  (skipped if no flags)        (only above the second-approver threshold)
rejected can be reopened by a supervisor (back to analyzed).
"""
import json
import re
import sqlite3
from datetime import datetime, timezone

from core import approval_token, audit
from core import policy_params as P
from core.access import can
from core.cases import load_case
from core.db import transaction
from core.rules.documents import names_match

STATUSES = ("submitted", "analyzed", "in_review", "awaiting_approval", "awaiting_second_approval",
            "approved", "rejected", "disbursed")
STATUS_LABELS = {
    "submitted": "Submitted", "analyzed": "Checks done", "in_review": "In compliance review",
    "awaiting_approval": "Awaiting approval", "awaiting_second_approval": "Awaiting second approval",
    "approved": "Approved", "rejected": "Rejected", "disbursed": "Disbursed",
}
EDITABLE = {"submitted", "analyzed", "in_review", "awaiting_approval"}  # rule checks may still be re-run
EXTRACTABLE = {"submitted", "analyzed"}  # document fields may still be (re)extracted
REVIEW_PERMISSION = {"compliance_review": "aml.review", "document_verification": "document.verify"}
MIN_REASON_LENGTH = 10


class WorkflowError(Exception):
    """A business rule stopped the action. The message is safe to show to the user."""


def _rp(amount) -> str | None:
    """Amounts go into the audit log as 'Rp 1,000,000,000' so they are never mistaken for a 10-digit identifier."""
    return None if amount is None else f"Rp {amount:,}"


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _require(conn, actor, role, permission, action, loan_id):
    if not can(role, permission):
        audit.append(conn, actor, role, f"{action}.denied", "application", loan_id, {"needs": permission})
        raise PermissionError(f"role '{role}' may not {action.replace('.', ' ')}")


def get_status(conn, loan_id: str) -> str:
    row = conn.execute("SELECT status FROM applications WHERE id=?", (loan_id,)).fetchone()
    if row is None:
        raise KeyError(f"unknown application: {loan_id}")
    return row["status"]


def latest_run(conn, loan_id: str):
    """(check_run_id, run_by, result dict) of the newest rule run, or None."""
    row = conn.execute("SELECT id, run_by, result FROM check_runs WHERE application_id=? ORDER BY id DESC LIMIT 1",
                       (loan_id,)).fetchone()
    return (row["id"], row["run_by"], json.loads(row["result"])) if row else None


def preparers(conn, loan_id: str) -> set[str]:
    """Everyone who registered, extracted, checked or submitted this application."""
    names = {r[0] for r in conn.execute("SELECT created_by FROM applications WHERE id=?", (loan_id,))}
    names |= {r[0] for r in conn.execute("SELECT run_by FROM check_runs WHERE application_id=?", (loan_id,))}
    names |= {r[0] for r in conn.execute("SELECT created_by FROM extractions WHERE application_id=?", (loan_id,))}
    names |= {r[0] for r in conn.execute(
        "SELECT actor FROM workflow_events WHERE application_id=? AND event IN ('registered','submitted')",
        (loan_id,))}
    return names


def _move(conn, loan_id, event, actor, role, to_status, note=None, run_id=None, **audit_details):
    """Change status, write the history row and the audit entry. Call inside a transaction."""
    from_status = get_status(conn, loan_id)
    conn.execute("UPDATE applications SET status=? WHERE id=?", (to_status, loan_id))
    conn.execute(
        "INSERT INTO workflow_events (application_id, event, actor, role, from_status, to_status, note,"
        " check_run_id, created_at) VALUES (?,?,?,?,?,?,?,?,?)",
        (loan_id, event, actor, role, from_status, to_status, note, run_id, _now()))
    audit.append(conn, actor, role, f"workflow.{event}", "application", loan_id,
                 {"from": from_status, "to": to_status, "check_run_id": run_id, **audit_details})


def register(conn, loan_id, actor, role):
    """Initial history row for a new application (used by seeding and intake)."""
    conn.execute(
        "INSERT INTO workflow_events (application_id, event, actor, role, from_status, to_status, note,"
        " check_run_id, created_at) VALUES (?,?,?,?,?,?,?,?,?)",
        (loan_id, "registered", actor, role, None, "submitted", None, None, _now()))


# ---- hooks used by checks.py / ai.service ------------------------------------------------------

def assert_editable(conn, loan_id: str, what: str, allowed=EDITABLE) -> None:
    status = get_status(conn, loan_id)
    if status not in allowed:
        raise WorkflowError(f"{what} can no longer be changed: the application is {STATUS_LABELS[status].lower()}.")


def on_checks_run(conn, loan_id: str, run_id: int, actor: str, role: str) -> None:
    """A new rule run invalidates earlier reviews, so the case goes back to 'analyzed'."""
    _move(conn, loan_id, "checks_run", actor, role, "analyzed", run_id=run_id)


# ---- actions -----------------------------------------------------------------------------------

def submit_for_approval(conn, loan_id: str, actor: str, role: str) -> str:
    _require(conn, actor, role, "application.submit", "workflow.submit", loan_id)
    with transaction(conn):
        status = get_status(conn, loan_id)
        if status != "analyzed":
            raise WorkflowError(f"Only an application with finished checks can be submitted (is {status}).")
        run = latest_run(conn, loan_id)
        if run is None or not run[2]["valid"]:
            raise WorkflowError("The latest rule run found input problems; fix them and run the checks again.")
        run_id, _, result = run
        last = conn.execute("SELECT event FROM workflow_events WHERE application_id=? ORDER BY id DESC LIMIT 1",
                            (loan_id,)).fetchone()
        if last and last["event"] == "reopened":
            raise WorkflowError("This application was reopened: run the rule checks again before submitting.")
        target = "in_review" if result["escalations"] else "awaiting_approval"
        _move(conn, loan_id, "submitted", actor, role, target, run_id=run_id,
              escalations=result["escalations"])
    return target


def record_review(conn, loan_id: str, review_type: str, finding: str, notes: str, actor: str, role: str) -> str:
    if review_type not in REVIEW_PERMISSION:
        raise ValueError(f"unknown review type: {review_type}")
    _require(conn, actor, role, REVIEW_PERMISSION[review_type], "workflow.review", loan_id)
    if finding not in ("cleared", "not_cleared"):
        raise ValueError(f"unknown finding: {finding}")
    notes = (notes or "").strip()
    with transaction(conn):
        status = get_status(conn, loan_id)
        if status != "in_review":
            raise WorkflowError(f"No review is open: the application is {STATUS_LABELS[status].lower()}.")
        run_id, _, result = latest_run(conn, loan_id)
        required = set(result["escalations"])
        if review_type not in required:
            raise WorkflowError(f"A {review_type.replace('_', ' ')} is not required for this case.")
        if actor in preparers(conn, loan_id):
            raise WorkflowError("Segregation of duties: you prepared this application and cannot review it.")
        if len(notes) < MIN_REASON_LENGTH:
            raise WorkflowError(f"Written notes of at least {MIN_REASON_LENGTH} characters are required.")
        try:
            conn.execute(
                "INSERT INTO reviews (application_id, check_run_id, review_type, finding, notes, reviewer,"
                " created_at) VALUES (?,?,?,?,?,?,?)",
                (loan_id, run_id, review_type, finding, notes, actor, _now()))
        except sqlite3.IntegrityError:
            raise WorkflowError("This review has already been recorded.") from None
        done = {r[0] for r in conn.execute("SELECT review_type FROM reviews WHERE check_run_id=?", (run_id,))}
        target = "awaiting_approval" if required <= done else "in_review"
        _move(conn, loan_id, "review_recorded", actor, role, target, note=f"{review_type}: {finding}",
              run_id=run_id, review_type=review_type, finding=finding)
    return target


class ApprovalLimitError(WorkflowError):
    """The approver's personal limit is below the loan amount. Details are kept for the audit entry."""

    def __init__(self, message, amount, limit):
        super().__init__(message)
        self.amount, self.limit = amount, limit


def approval_limit(conn, username: str):
    """The approver's personal limit in Rp, or None when no limit (so no approval authority) is recorded."""
    row = conn.execute("SELECT approval_limit FROM users WHERE username=?", (username,)).fetchone()
    return row["approval_limit"] if row else None


def can_approve_amount(limit, amount: int) -> tuple[bool, str]:
    """Is an approver with this personal limit allowed to approve a loan of this size? Rejecting is always allowed."""
    if limit is None:
        return False, "No approval limit is recorded for you, so you cannot approve loans (you can reject)."
    if amount > limit:
        return False, (f"Approval limit: yours is Rp {limit:,} and this loan is Rp {amount:,}. "
                       "Another approver with a higher limit must approve it; you can still reject.")
    return True, ""


def decide(conn, loan_id: str, decision: str, reason: str, actor: str, role: str) -> str:
    """First or second approval, depending on the status. Returns the new status."""
    if decision not in ("approve", "reject"):
        raise ValueError(f"unknown decision: {decision}")
    _require(conn, actor, role, "application.approve", "workflow.decide", loan_id)
    reason = (reason or "").strip()
    try:
        with transaction(conn):
            status = get_status(conn, loan_id)
            stage = {"awaiting_approval": 1, "awaiting_second_approval": 2}.get(status)
            if stage is None:
                raise WorkflowError(
                    f"This application is not waiting for a decision (is {STATUS_LABELS[status].lower()}).")
            run_id, _, result = latest_run(conn, loan_id)

            if actor in preparers(conn, loan_id):
                raise WorkflowError("Segregation of duties: you prepared this application and cannot approve it.")
            earlier = [r[0] for r in conn.execute("SELECT approver FROM approvals WHERE check_run_id=?", (run_id,))]
            if actor in earlier:
                raise WorkflowError("Dual approval: the second approver must be a different person from the first.")

            amount = conn.execute("SELECT amount FROM applications WHERE id=?", (loan_id,)).fetchone()["amount"]
            limit = approval_limit(conn, actor)
            reviews = conn.execute("SELECT review_type, finding FROM reviews WHERE check_run_id=?", (run_id,)).fetchall()
            if decision == "approve":
                if any(r["finding"] == "not_cleared" for r in reviews):
                    raise WorkflowError("A reviewer did not clear this case, so it cannot be approved. It can be rejected.")
                allowed, why = can_approve_amount(limit, amount)
                if not allowed:
                    raise ApprovalLimitError(why, amount, limit)
                if result["flags"] and len(reason) < MIN_REASON_LENGTH:
                    raise WorkflowError("A written reason is required to approve a case that has flags.")
            elif len(reason) < MIN_REASON_LENGTH:
                raise WorkflowError(f"A written reason of at least {MIN_REASON_LENGTH} characters is required to reject.")

            created_at = _now()
            prior = conn.execute("SELECT token FROM approvals WHERE check_run_id=? AND stage=1", (run_id,)).fetchone()
            token = approval_token.compute(
                loan_id, run_id, stage, decision, actor, amount, limit, reason, created_at,
                approval_token.result_digest(conn, run_id), prior[0] if prior and stage == 2 else None)
            conn.execute(
                "INSERT INTO approvals (application_id, check_run_id, stage, decision, approver, reason, created_at,"
                " approver_limit, token) VALUES (?,?,?,?,?,?,?,?,?)",
                (loan_id, run_id, stage, decision, actor, reason or None, created_at, limit, token))
            if decision == "reject":
                target = "rejected"
            elif stage == 1 and result["needs_second_approver"]:
                target = "awaiting_second_approval"
            else:
                target = "approved"
            _move(conn, loan_id, f"{decision}_stage{stage}", actor, role, target, note=reason or None, run_id=run_id,
                  stage=stage, approver_limit=_rp(limit), token=token)
    except ApprovalLimitError as exc:  # the refusal is recorded after the transaction has been rolled back
        audit.append(conn, actor, role, "workflow.decide.denied", "application", loan_id,
                     {"reason": "approval_limit", "amount": _rp(exc.amount), "limit": _rp(exc.limit)})
        raise
    return target


def reopen(conn, loan_id: str, reason: str, actor: str, role: str) -> str:
    """Supervisor override: send a rejected application back for fresh checks."""
    _require(conn, actor, role, "decision.override", "workflow.reopen", loan_id)
    reason = (reason or "").strip()
    with transaction(conn):
        status = get_status(conn, loan_id)
        if status != "rejected":
            raise WorkflowError(f"Only rejected applications can be reopened (is {status}).")
        if len(reason) < MIN_REASON_LENGTH:
            raise WorkflowError(f"A written reason of at least {MIN_REASON_LENGTH} characters is required.")
        _move(conn, loan_id, "reopened", actor, role, "analyzed", note=reason)
    return "analyzed"


class AccountNotVerified(WorkflowError):
    """The borrower account could not be matched with the bank statement, so no funds are released."""

    def __init__(self, problems):
        super().__init__("Borrower account not verified: " + "; ".join(problems) + ". Funds were not released.")
        self.problems = list(problems)


def _digits(text) -> str:
    return re.sub(r"\D", "", str(text or ""))


def _last4(digits: str) -> str:
    return "****" + digits[-4:] if digits else "none"


def verify_borrower_account(conn, loan_id: str) -> dict:
    """Is the account the funds would go to the borrower's own?

    The account on file for the borrower must be a plausible account number and must be the account (and the
    account holder) named on the bank statement the borrower supplied for this application. Only the last four
    digits ever appear in the result text."""
    case = load_case(conn, loan_id)
    on_file = _digits(case.applicant["account_no"])
    problems = []
    if not 10 <= len(on_file) <= 16:
        problems.append("there is no valid account number on file")
    statement = case.docs.get("bank_statement")
    if statement is None:
        problems.append("there is no bank statement to check the account against")
    elif _digits(statement.get("account_no")) != on_file:
        problems.append(f"the bank statement is for account {_last4(_digits(statement.get('account_no')))}, "
                        f"not {_last4(on_file)}")
    elif not names_match(str(statement.get("holder_name", "")), case.applicant["full_name"]):
        problems.append("the account holder on the bank statement is not the applicant")
    return {"account_no": on_file or None, "masked": _last4(on_file), "verified": not problems, "problems": problems}


def release_funds(conn, loan_id: str, actor: str, role: str) -> int:
    """Disburse an approved loan against a pre-numbered voucher. Returns the amount released."""
    _require(conn, actor, role, "loan.disburse", "workflow.disburse", loan_id)
    try:
        with transaction(conn):
            status = get_status(conn, loan_id)
            if status != "approved":
                raise WorkflowError(f"Only approved loans can be disbursed (is {status}).")
            approvers = {r[0] for r in conn.execute(
                "SELECT approver FROM approvals WHERE application_id=? AND decision='approve'", (loan_id,))}
            if actor in approvers or actor in preparers(conn, loan_id):
                raise WorkflowError("Segregation of duties: you took part in this application and cannot release funds.")
            amount = conn.execute("SELECT amount FROM applications WHERE id=?", (loan_id,)).fetchone()["amount"]
            account = verify_borrower_account(conn, loan_id)
            if not account["verified"]:
                raise AccountNotVerified(account["problems"])
            number = conn.execute("SELECT COALESCE(MAX(id), 0) + 1 FROM disbursements").fetchone()[0]
            voucher = f"DV-{number:06d}"
            conn.execute(
                "INSERT INTO disbursements (id, application_id, amount, released_by, released_at, voucher_no, account_no)"
                " VALUES (?,?,?,?,?,?,?)", (number, loan_id, amount, actor, _now(), voucher, account["account_no"]))
            _move(conn, loan_id, "disbursed", actor, role, "disbursed", note=f"Rp {amount:,} · {voucher}",
                  amount=_rp(amount), voucher_no=voucher, account=account["masked"])
    except AccountNotVerified as exc:  # recorded after the transaction has been rolled back
        audit.append(conn, actor, role, "workflow.disburse.denied", "application", loan_id,
                     {"reason": "borrower_account_not_verified", "problems": exc.problems})
        raise
    return amount


# ---- read side for the UI ----------------------------------------------------------------------

def state(conn, loan_id: str) -> dict:
    """Everything the screen needs about where an application stands."""
    status = get_status(conn, loan_id)
    run = latest_run(conn, loan_id)
    run_id = run[0] if run else None
    result = run[2] if run else None
    required = list(result["escalations"]) if result else []
    reviews = [dict(r) for r in conn.execute(
        "SELECT * FROM reviews WHERE application_id=? ORDER BY id", (loan_id,))]
    current_reviews = [r for r in reviews if r["check_run_id"] == run_id]
    done = {r["review_type"] for r in current_reviews}
    return {
        "status": status,
        "check_run_id": run_id,
        "result": result,
        "required_reviews": required,
        "open_reviews": [t for t in required if t not in done] if status == "in_review" else [],
        "reviews": reviews,
        "blocked_by_review": any(r["finding"] == "not_cleared" for r in current_reviews),
        "approvals": [dict(r) for r in conn.execute("SELECT * FROM approvals WHERE application_id=? ORDER BY id", (loan_id,))],
        "events": [dict(r) for r in conn.execute("SELECT * FROM workflow_events WHERE application_id=? ORDER BY id", (loan_id,))],
        "disbursement": (lambda r: dict(r) if r else None)(
            conn.execute("SELECT * FROM disbursements WHERE application_id=?", (loan_id,)).fetchone()),
        "preparers": preparers(conn, loan_id),
        "second_approver_threshold": P.SECOND_APPROVER_THRESHOLD,
    }


def can_decide(st: dict, username: str) -> tuple[bool, str]:
    """Would `username` (already known to hold the approver permission) be allowed to decide right now?"""
    if st["status"] not in ("awaiting_approval", "awaiting_second_approval"):
        return False, "Not waiting for a decision."
    if username in st["preparers"]:
        return False, "You prepared this application."
    if username in {a["approver"] for a in st["approvals"] if a["check_run_id"] == st["check_run_id"]}:
        return False, "You already approved this application; the second approver must be someone else."
    return True, ""


def queue_for(conn, role: str, username: str) -> list[str]:
    """Application ids waiting for this person."""
    rows = conn.execute("SELECT id, status FROM applications ORDER BY id").fetchall()
    out = []
    for r in rows:
        loan_id, status = r["id"], r["status"]
        if role == "loan_analyst" and status in ("submitted", "analyzed"):
            out.append(loan_id)
        elif role == "compliance_officer" and status == "in_review":
            out.append(loan_id)
        elif role == "approver" and status in ("awaiting_approval", "awaiting_second_approval"):
            if can_decide(state(conn, loan_id), username)[0]:
                out.append(loan_id)
        elif role == "supervisor" and status in ("approved", "rejected"):
            out.append(loan_id)
    return out
