"""The application detail screen. It only calls core services; every rule lives there, not here."""
import json

import pandas as pd
import streamlit as st

from core import approval_token, checks, workflow
from core.access import can
from core.ai.masking import display_mask
from core.ai.errors import NOTICE_LIMIT, NOTICE_UNAVAILABLE
from core.ai.service import QUARANTINE_PROVIDER, explain_case, extract_documents
from core.intake import IntakeError
from ui import format as fmt
from ui.session import flash, get_ai, show_flash

ACTION_ERRORS = (workflow.WorkflowError, PermissionError, ValueError, LookupError, IntakeError)


def _with_reason(notice, detail):
    """"AI limit reached, using template (daily limit of 10 requests reached)": the notice plus which limit it was."""
    return f"{notice} ({detail})" if notice and detail else notice


def _act(do, done_message, warn=None):
    """Run a service call; show its error on screen, or flash a message and refresh.
    warn(result) may return a notice (for example "AI limit reached, using template"), shown as a warning."""
    try:
        result = do()
    except ACTION_ERRORS as exc:
        st.error(str(exc.args[0] if isinstance(exc, KeyError) else exc))
        return
    message = done_message(result) if callable(done_message) else done_message
    notice = warn(result) if warn else None
    flash("warning" if notice else "success", f"{message} {notice}." if notice else message)
    st.rerun()


def render(conn, user, loan_id: str) -> None:
    app = dict(conn.execute("SELECT * FROM applications WHERE id=?", (loan_id,)).fetchone())
    person = dict(conn.execute("SELECT * FROM applicants WHERE id=?", (app["applicant_id"],)).fetchone())
    state = workflow.state(conn, loan_id)

    show_flash()
    st.subheader(f"{loan_id} · {person['full_name']}")
    st.markdown(f"**{app['product'].capitalize()} loan {fmt.rp(app['amount'])}** over {app['tenor_months']} months"
                f" · {app['purpose']} · **{fmt.status_label(state['status'])}**")
    if app["amount"] > state["second_approver_threshold"]:
        st.caption(f"Above {fmt.rp(state['second_approver_threshold'])}: a second approver is required (APP-1).")

    cols = st.columns(4)
    cols[0].metric("Monthly income", fmt.rp(person["declared_monthly_income"]))
    cols[1].metric("Existing debt / month", fmt.rp(person["existing_monthly_debt"]))
    cols[2].metric("Late payments (12 mo) / defaults", f"{person['late_payments_12m']} / {person['prior_defaults']}")
    cols[3].metric("Politically exposed", "Yes" if person["is_pep"] else "No")
    st.caption(f"{person['city']} · {person['employer_name']} · ID {display_mask(person['national_id'])}"
               f" · Account {display_mask(person['account_no'])}")

    tabs = st.tabs(["Workflow", "Rule results", "Documents", "AI assistant", "History"])
    with tabs[0]:
        _workflow_tab(conn, user, loan_id, app, state)
    with tabs[1]:
        _results_tab(conn, user, loan_id, state)
    with tabs[2]:
        _documents_tab(conn, user, loan_id, state)
    with tabs[3]:
        _ai_tab(conn, user, loan_id, state)
    with tabs[4]:
        _history_tab(state)


# ---- workflow ----------------------------------------------------------------------------------

def _workflow_tab(conn, user, loan_id, app, state):
    status, result = state["status"], state["result"]
    if result:
        c = st.columns(4)
        c[0].metric("Credit score", f"{result['score']} ({result['grade']})" if result["valid"] else "-")
        c[1].metric("Risk level", f"{fmt.RISK_ICONS.get(result['risk_level'], '')} {result['risk_level'] or '-'}")
        c[2].metric("Flags", len(result["flags"]))
        c[3].metric("Second approver", "Required" if result["needs_second_approver"] else "Not needed")
        st.caption("Score and flags are advice from plain rules. A human makes the decision.")
    else:
        st.info("No rule checks yet. An analyst runs them from the **Rule results** tab.")

    if status == "submitted":
        st.info("Next: extract the documents with AI (optional for seeded records), then run the rule checks.")
    elif status == "analyzed":
        st.info("Checks are done. The analyst can submit the case for approval.")
    elif status == "in_review":
        names = ", ".join(fmt.REVIEW_LABELS[t] for t in state["open_reviews"])
        st.warning(f"Waiting for a compliance officer: {names}.")
    elif status in ("awaiting_approval", "awaiting_second_approval"):
        st.info("Waiting for the second approver." if status == "awaiting_second_approval"
                else "Waiting for an approver.")
    elif status == "disbursed":
        d = state["disbursement"]
        st.success(f"Disbursed {fmt.rp(d['amount'])} by {d['released_by']} on {d['released_at']}. "
                   f"Voucher {d['voucher_no'] or 'none (released before vouchers existed)'}.")
    if state["approvals"]:
        last = state["approvals"][-1]
        st.caption(f"Latest decision: {last['decision']} by {last['approver']} (stage {last['stage']}) "
                   f"· approval token {approval_token.short(last['token'])}")

    # analyst: submit
    if can(user.role, "application.submit") and status == "analyzed":
        ok = bool(result and result["valid"])
        if st.button("Submit for approval", key=f"submit_{loan_id}", disabled=not ok):
            _act(lambda: workflow.submit_for_approval(conn, loan_id, user.username, user.role),
                 lambda s: f"Submitted. Status: {workflow.STATUS_LABELS[s]}.")
        if not ok:
            st.caption("Fix the input problems shown under Rule results first.")

    # compliance officer: reviews
    if status == "in_review":
        for review_type in state["open_reviews"]:
            permission = workflow.REVIEW_PERMISSION[review_type]
            if not can(user.role, permission):
                continue
            with st.form(f"review_{review_type}_{loan_id}"):
                st.markdown(f"**{fmt.REVIEW_LABELS[review_type]}**")
                finding = st.radio("Finding", ["cleared", "not_cleared"], horizontal=True,
                                   key=f"finding_{review_type}_{loan_id}")
                notes = st.text_area("Notes (required)", key=f"notes_{review_type}_{loan_id}")
                if st.form_submit_button("Record finding"):
                    _act(lambda: workflow.record_review(conn, loan_id, review_type, finding, notes,
                                                        user.username, user.role),
                         "Finding recorded.")

    # approver: decide
    if can(user.role, "application.approve") and status in ("awaiting_approval", "awaiting_second_approval"):
        allowed, why = workflow.can_decide(state, user.username)
        stage = 2 if status == "awaiting_second_approval" else 1
        if state["blocked_by_review"]:
            st.error("A reviewer did not clear this case. It can only be rejected.")
        limit = workflow.approval_limit(conn, user.username)
        within_limit, limit_message = workflow.can_approve_amount(limit, app["amount"])
        if not allowed:
            st.warning(f"You cannot decide this case: {why}")
        else:
            st.caption("Your approval limit: " + (fmt.rp(limit) if limit is not None else "none recorded"))
            if not within_limit:
                st.warning(limit_message)
            with st.form(f"decide_{loan_id}"):
                st.markdown(f"**{'Second' if stage == 2 else 'First'} approval**")
                options = ["reject"] if state["blocked_by_review"] or not within_limit else ["approve", "reject"]
                decision = st.radio("Decision", options, horizontal=True, key=f"decision_{loan_id}")
                reason = st.text_area("Written reason (required for rejections and for cases with flags)",
                                      key=f"reason_{loan_id}")
                if st.form_submit_button("Record decision"):
                    _act(lambda: workflow.decide(conn, loan_id, decision, reason, user.username, user.role),
                         lambda s: f"Decision recorded. Status: {workflow.STATUS_LABELS[s]}.")

    # supervisor: release funds / reopen
    if can(user.role, "loan.disburse") and status == "approved":
        account = workflow.verify_borrower_account(conn, loan_id)
        if account["verified"]:
            st.caption(f"Borrower account {account['masked']} matches the bank statement.")
        else:
            st.warning("Borrower account not verified: " + "; ".join(account["problems"]) + ". Release will be refused.")
        if st.button(f"Release {fmt.rp(app['amount'])}", key=f"release_{loan_id}"):
            _act(lambda: workflow.release_funds(conn, loan_id, user.username, user.role),
                 lambda amount: f"{fmt.rp(amount)} released.")
    if can(user.role, "decision.override") and status == "rejected":
        with st.form(f"reopen_{loan_id}"):
            st.markdown("**Supervisor override: reopen this application**")
            reason = st.text_area("Written reason (required)", key=f"reopen_reason_{loan_id}")
            if st.form_submit_button("Reopen"):
                _act(lambda: workflow.reopen(conn, loan_id, reason, user.username, user.role),
                     "Reopened. The analyst must run the checks again.")


# ---- rule results ------------------------------------------------------------------------------

def _results_tab(conn, user, loan_id, state):
    if can(user.role, "application.run_checks") and state["status"] in workflow.EDITABLE:
        if st.button("Run rule checks", key=f"run_checks_{loan_id}"):
            _act(lambda: checks.run_checks(conn, loan_id, user.username, user.role),
                 lambda r: "Checks run." if r.valid else "Checks run: the input has problems (see below).")
    result = state["result"]
    if not result:
        st.info("No results yet.")
        return
    if not result["valid"]:
        st.error("The application failed input validation, so nothing was scored:")
        for issue in result["issues"]:
            st.markdown(f"- {issue}")
        return

    m = result["metrics"]
    c = st.columns(4)
    c[0].metric("DSR", fmt.pct(m["dsr"]), help="Debt service ratio. Limit 40% (CR-1).")
    c[1].metric("LTV", fmt.pct(m["ltv"]), help="Loan to appraised value. Limit 80% (CR-2).")
    c[2].metric("Installment / month", fmt.rp(m["installment"]))
    c[3].metric("DSR on lowest stated income", fmt.pct(m["dsr_on_lowest_income"]),
                help="Information only: DSR if the lowest income on any document were the true income.")

    if result["flags"]:
        df = pd.DataFrame([{"": fmt.SEVERITY_ICONS[f["severity"]], "Code": f["code"], "Policy": f["policy_ref"],
                            "Finding": f["message"]} for f in result["flags"]])
        st.dataframe(df, hide_index=True, width="stretch")
        for f in result["flags"]:
            with st.expander(f"Evidence · {f['code']}"):
                st.code(fmt.masked_json(f["evidence"]), language="json")
    else:
        st.success("No rule flags were raised.")
    if result["escalations"]:
        st.warning("Required before a decision: " + ", ".join(fmt.REVIEW_LABELS[e] for e in result["escalations"]))
    sources = sorted(set(result["field_sources"].values()))
    st.caption(f"Document fields used: {', '.join(sources) or '-'} · rules {result['rules_version']} · "
               f"run #{state['check_run_id']}")


# ---- documents ---------------------------------------------------------------------------------

def _documents_tab(conn, user, loan_id, state):
    provider, ai_warning = get_ai()
    if ai_warning:
        st.warning(ai_warning)
    if can(user.role, "application.run_checks") and state["status"] in workflow.EXTRACTABLE:
        if st.button(f"Extract fields with AI ({provider.name})", key=f"extract_{loan_id}"):
            def done(outcomes):
                bad = [o.doc_type for o in outcomes if o.status != "ok" and not o.quarantined]
                held = [o.doc_type for o in outcomes if o.quarantined]
                if not bad and not held:
                    return "All documents extracted."
                return " ".join(part for part in (
                    f"Rejected extractions: {', '.join(bad)}." if bad else "",
                    f"Quarantined, not sent to any model: {', '.join(held)}." if held else "") if part)
            _act(lambda: extract_documents(conn, provider, loan_id, user.username, user.role), done,
                 warn=lambda outcomes: next((_with_reason(o.notice, o.notice_detail) for o in outcomes if o.notice),
                                            None))
    latest = {}
    for r in conn.execute("SELECT * FROM extractions WHERE application_id=? ORDER BY id", (loan_id,)):
        latest[r["doc_type"]] = dict(r)
    docs = conn.execute("SELECT doc_type, raw_text FROM documents WHERE application_id=? ORDER BY id",
                        (loan_id,)).fetchall()
    st.caption("Identifiers are shown with only their last 4 digits.")
    for d in docs:
        ex = latest.get(d["doc_type"])
        held = ex is not None and ex["provider"] == QUARANTINE_PROVIDER
        tag = ("not extracted" if ex is None else "quarantined ⚠" if held
               else "extracted ✓" if ex["status"] == "ok" else "extraction rejected ✗")
        with st.expander(f"{fmt.DOC_LABELS[d['doc_type']]} · {tag}"):
            st.text(display_mask(d["raw_text"]))
            if ex and ex["status"] == "ok":
                st.code(fmt.masked_json(json.loads(ex["fields"])), language="json")
            elif held:
                st.warning("This document contains text that looks like instructions to an AI model. It was not sent "
                           "to any model, and the case is flagged for document verification (policy DOC-9).")
            elif ex:
                st.error("; ".join(json.loads(ex["problems"])))
            if ex:
                st.caption(f"{ex['provider']} · {ex['created_by']} · {ex['created_at']}")


# ---- AI assistant ------------------------------------------------------------------------------

def _ai_tab(conn, user, loan_id, state):
    provider, ai_warning = get_ai()
    st.caption(f"Provider: {provider.name}. The AI explains rule results; it never scores, flags or decides.")
    if ai_warning:
        st.warning(ai_warning)
    if state["result"] and state["result"]["valid"]:
        if st.button("Explain these results", key=f"explain_{loan_id}"):
            _act(lambda: explain_case(conn, provider, loan_id, user.username, user.role),
                 lambda e: "Explanation written." if e.source == "provider"
                 else "The model text failed a safety check, so the standard explanation was used."
                 if not e.notice else "The standard explanation was used.",
                 warn=lambda e: _with_reason(e.notice, e.notice_detail))
    else:
        st.info("Run valid rule checks first.")
    row = conn.execute("SELECT * FROM ai_outputs WHERE kind='explanation' AND application_id=? ORDER BY id DESC LIMIT 1",
                       (loan_id,)).fetchone()
    if row:
        st.text(row["text"])
        problems = json.loads(row["problems"])
        notice = next((p for p in problems if p in (NOTICE_LIMIT, NOTICE_UNAVAILABLE)), None)
        if notice:
            st.warning(notice)
        label = ("model text, checked" if row["source"] == "provider"
                 else "standard template" if notice else "standard template (model text rejected)")
        st.caption(f"{label} · {row['provider']} · {row['created_by']} · {row['created_at']}")
        if problems and not notice:
            with st.expander("Why the model text was rejected"):
                for p in problems:
                    st.markdown(f"- {p}")


# ---- history -----------------------------------------------------------------------------------

def _history_tab(state):
    st.markdown("**Status history**")
    st.dataframe(pd.DataFrame(state["events"])[["created_at", "event", "actor", "from_status", "to_status", "note"]]
                 if state["events"] else pd.DataFrame(), hide_index=True, width="stretch")
    if state["reviews"]:
        st.markdown("**Reviews**")
        st.dataframe(pd.DataFrame(state["reviews"])[["created_at", "review_type", "finding", "reviewer", "notes"]],
                     hide_index=True, width="stretch")
    if state["approvals"]:
        st.markdown("**Approvals**")
        approvals = pd.DataFrame(state["approvals"])
        approvals["token"] = approvals["token"].map(approval_token.short)
        st.dataframe(approvals[["created_at", "stage", "decision", "approver", "reason", "token"]],
                     hide_index=True, width="stretch")
