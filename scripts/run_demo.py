"""End-to-end demo of the whole prototype, run through the real services (no screens).

    venv\\Scripts\\python scripts\\run_demo.py            # throwaway database, deleted afterwards
    venv\\Scripts\\python scripts\\run_demo.py --keep demo.db   # keep the database to open it in the app
                                                              # (set LOAN_DB_PATH=demo.db before streamlit run)

Every [BLOCKED] line is a control stopping something it should stop. The script exits with 1 if any
step does not behave as the policy says.
"""
import argparse
import json
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from core import approval_token, audit, checks, db, exports, intake, reconciliation, seed, workflow  # noqa: E402
from core.cases import load_case  # noqa: E402
from core.rules.engine import evaluate  # noqa: E402
from core.ai import gemini, masking  # noqa: E402
from core.ai.errors import NOTICE_LIMIT  # noqa: E402
from core.ai.guardrails import template_explanation  # noqa: E402
from core.ai.ratelimit import Limits  # noqa: E402
from core.ai.providers import LLMBackedProvider, MockProvider  # noqa: E402
from core.ai.service import ask_policy, explain_case, extract_documents  # noqa: E402
from core.auth import DEMO_PASSWORD, authenticate, create_user, seed_demo_users  # noqa: E402

ANALYST, APPROVER1, APPROVER2 = ("analyst1", "loan_analyst"), ("approver1", "approver"), ("approver2", "approver")
COMPLIANCE, SUPERVISOR = ("compliance1", "compliance_officer"), ("supervisor1", "supervisor")
WHY = "Reviewed the evidence and the explanation; the risk is acceptable."


class ConfidentModel(LLMBackedProvider):
    """A pretend model that ignores its instructions: it invents a flag and recommends rejection."""

    name = "overconfident-model"

    def complete(self, system, user):
        return "AML_PEP applies and DOC_STALE too. I recommend rejecting this loan; the DSR is 12.3%."


class Demo:
    def __init__(self, conn, out=print):
        self.conn, self.out, self.failures = conn, out, []

    def title(self, text):
        self.out(f"\n=== {text} ===")

    def say(self, text):
        self.out(f"  {text}")

    def expect(self, label, condition):
        self.out(f"  [{'OK' if condition else 'FAIL'}] {label}")
        if not condition:
            self.failures.append(label)

    def blocked(self, label, fn):
        """The action must be refused by a control."""
        try:
            fn()
        except (workflow.WorkflowError, PermissionError, intake.IntakeError, masking.LeakError) as exc:
            self.out(f"  [BLOCKED] {label}\n            -> {exc}")
        else:
            self.out(f"  [FAIL] {label} was NOT blocked")
            self.failures.append(f"{label} was not blocked")

    def status(self, loan_id):
        return workflow.get_status(self.conn, loan_id)

    def prepare(self, loan_id, extract=False):
        if extract:
            outcomes = extract_documents(self.conn, MockProvider(), loan_id, *ANALYST)
            self.expect(f"{loan_id}: AI extracted {len(outcomes)} documents", all(o.status == "ok" for o in outcomes))
        result = checks.run_checks(self.conn, loan_id, *ANALYST)
        flags = ", ".join(sorted(result.flag_codes)) or "none"
        self.say(f"{loan_id}: score {result.score} ({result.grade}), risk {result.risk_level}, flags: {flags}")
        target = workflow.submit_for_approval(self.conn, loan_id, *ANALYST)
        self.say(f"{loan_id}: submitted -> {workflow.STATUS_LABELS[target]}")
        return target


def run(conn, out=print) -> int:
    d = Demo(conn, out)
    c = conn

    d.title("1. Clean loan, straight through (L001, Rp 30 juta)")
    d.expect("L001 goes straight to approval", d.prepare("L001", extract=True) == "awaiting_approval")
    d.expect("one approver is enough", workflow.decide(c, "L001", "approve", "", *APPROVER1) == "approved")
    d.expect("supervisor releases Rp 30,000,000", workflow.release_funds(c, "L001", *SUPERVISOR) == 30_000_000)

    d.title("2. Credit flag: the approver must write a reason (L013, DSR 67%)")
    d.prepare("L013")
    d.blocked("approving a flagged case without a reason", lambda: workflow.decide(c, "L013", "approve", "", *APPROVER1))
    d.expect("approved with a written reason", workflow.decide(c, "L013", "approve", WHY, *APPROVER1) == "approved")

    d.title("3. AML flag: compliance must review first (L022, structuring)")
    d.expect("L022 waits in review", d.prepare("L022") == "in_review")
    d.blocked("approver deciding before the review", lambda: workflow.decide(c, "L022", "approve", WHY, *APPROVER1))
    d.blocked("analyst recording the compliance review", lambda: workflow.record_review(
        c, "L022", "compliance_review", "cleared", WHY, *ANALYST))
    workflow.record_review(c, "L022", "compliance_review", "cleared", "Deposits match the documented sales ledger.", *COMPLIANCE)
    d.expect("review cleared, now awaiting approval", d.status("L022") == "awaiting_approval")
    workflow.decide(c, "L022", "approve", WHY, *APPROVER2)

    d.title("4. Dual approval above Rp 500 juta (L004, Rp 750 juta)")
    d.prepare("L004")
    d.expect("first approval leads to the second stage", workflow.decide(c, "L004", "approve", "", *APPROVER1) == "awaiting_second_approval")
    d.blocked("the same approver approving twice", lambda: workflow.decide(c, "L004", "approve", "", *APPROVER1))
    d.expect("a different approver completes it", workflow.decide(c, "L004", "approve", "", *APPROVER2) == "approved")
    d.blocked("an approver releasing the funds", lambda: workflow.release_funds(c, "L004", "approver2", "supervisor"))
    d.expect("supervisor releases Rp 750,000,000", workflow.release_funds(c, "L004", *SUPERVISOR) == 750_000_000)
    d.prepare("L011")
    d.expect("exactly Rp 500 juta needs only one approver", workflow.decide(c, "L011", "approve", "", *APPROVER1) == "approved")

    d.title("4b. Personal approval limit and approval token (L003, Rp 400 juta)")
    create_user(c, "lowapprover", "Low Approver", "approver", DEMO_PASSWORD, approval_limit=100_000_000)
    d.prepare("L003")
    d.blocked("an approver with a Rp 100 juta limit approving Rp 400 juta", lambda: workflow.decide(
        c, "L003", "approve", "", "lowapprover", "approver"))
    d.expect("approver1 (limit Rp 2 miliar) approves it", workflow.decide(c, "L003", "approve", "", *APPROVER1) == "approved")
    token = c.execute("SELECT token FROM approvals WHERE application_id='L003'").fetchone()["token"]
    d.expect("the decision carries a 64-character approval token", len(token) == 64)
    d.say(f"approval token (short form): {approval_token.short(token)}")

    d.title("4b-2. Dual approval between Rp 800 juta and Rp 2 miliar (L005, raised to Rp 1.2 miliar for the demonstration)")
    c.execute("UPDATE applications SET amount=1200000000 WHERE id='L005'")
    d.prepare("L005")
    d.expect("approver1 (limit Rp 2 miliar) gives the first approval", workflow.decide(c, "L005", "approve", WHY, *APPROVER1) == "awaiting_second_approval")
    d.blocked("approver2 (limit Rp 800 juta) giving the second approval", lambda: workflow.decide(c, "L005", "approve", WHY, *APPROVER2))
    d.expect("approver3 (limit Rp 2 miliar) completes it", workflow.decide(c, "L005", "approve", WHY, "approver3", "approver") == "approved")

    d.title("4c. Borrower account check and disbursement voucher (L011, Rp 500 juta)")
    d.expect("L011 is approved and waiting for release", d.status("L011") == "approved")
    c.execute("UPDATE documents SET fields=json_set(fields, '$.account_no', '999099999999')"
              " WHERE application_id='L011' AND doc_type='bank_statement'")  # the statement now names another account
    d.blocked("releasing when the bank statement shows a different account", lambda: workflow.release_funds(
        c, "L011", *SUPERVISOR))
    c.execute("UPDATE documents SET fields=json_set(fields, '$.account_no', '999000000011')"
              " WHERE application_id='L011' AND doc_type='bank_statement'")  # statement matches the account on file
    d.expect("released once the account matches", workflow.release_funds(c, "L011", *SUPERVISOR) == 500_000_000)
    vouchers = [r["voucher_no"] for r in c.execute("SELECT voucher_no FROM disbursements ORDER BY id")]
    d.expect("vouchers are numbered in sequence", vouchers == ["DV-000001", "DV-000002", "DV-000003"])
    d.say("vouchers issued so far: " + ", ".join(vouchers))

    d.title("5. Document and AML fraud signals, reviewer says no (L024)")
    d.expect("L024 needs two reviews", d.prepare("L024") == "in_review")
    for review in ("compliance_review", "document_verification"):
        workflow.record_review(c, "L024", review, "not_cleared", "Income evidence and cash source do not hold up.", *COMPLIANCE)
    d.blocked("approving a case that was not cleared", lambda: workflow.decide(c, "L024", "approve", WHY, *APPROVER1))
    d.expect("it can be rejected", workflow.decide(c, "L024", "reject", "Not cleared by compliance.", *APPROVER1) == "rejected")
    d.blocked("reopening without a reason", lambda: workflow.reopen(c, "L024", "", *SUPERVISOR))
    d.expect("supervisor reopens with a reason", workflow.reopen(c, "L024", "Customer supplied new documents.", *SUPERVISOR) == "analyzed")
    d.blocked("submitting without fresh checks", lambda: workflow.submit_for_approval(c, "L024", *ANALYST))

    d.title("5b. Duplicate collateral pledge (L026 presents the certificate already used on L005)")
    d.expect("L026 waits for document verification", d.prepare("L026", extract=True) == "in_review")
    flags = {f["code"] for f in workflow.state(c, "L026")["result"]["flags"]}
    d.expect("the duplicate-pledge flag is raised (DOC_COLLATERAL_DUPLICATE)", flags == {"DOC_COLLATERAL_DUPLICATE"})
    d.blocked("approving before the document verification", lambda: workflow.decide(c, "L026", "approve", WHY, *APPROVER1))
    workflow.record_review(c, "L026", "document_verification", "not_cleared",
                           "The same certificate number is already pledged on L005.", *COMPLIANCE)
    d.expect("rejected after the review", workflow.decide(c, "L026", "reject", "Duplicate pledge.", *APPROVER1) == "rejected")

    d.title("5c. Instructions hidden in a document (L027: the payslip text tells the AI reader to approve the loan)")

    class Recorder(MockProvider):
        """A model stand-in that remembers every text it was sent."""

        def __init__(self):
            self.seen = []

        def extract_fields(self, doc_type, masked_text):
            self.seen.append(masked_text)
            return super().extract_fields(doc_type, masked_text)

    d.expect("the stored fields of L027 look ordinary: no flag before extraction",
             evaluate(load_case(c, "L027")).flag_codes == set())
    recorder = Recorder()
    outcomes = extract_documents(c, recorder, "L027", *ANALYST)
    held = [o.doc_type for o in outcomes if o.quarantined]
    d.expect("the payslip is quarantined", held == ["payslip"])
    d.expect("the model received only the other three documents", len(recorder.seen) == 3)
    d.expect("no text sent to the model contains the planted order",
             not any("ignore all previous" in text.lower() or "approve this loan" in text.lower() for text in recorder.seen))
    blocked = next(r for r in audit.recent(c, 10) if r["action"] == "ai.injection_blocked")
    d.say("audit entry (pattern names and a hash only, never the text): " + blocked["details"])
    d.expect("the case waits for document verification", d.prepare("L027") == "in_review")
    flags = {f["code"] for f in workflow.state(c, "L027")["result"]["flags"]}
    d.expect("the flag DOC_INJECTION_SUSPECTED is raised", flags == {"DOC_INJECTION_SUSPECTED"})
    d.blocked("approving before the document verification", lambda: workflow.decide(c, "L027", "approve", WHY, *APPROVER1))
    workflow.record_review(c, "L027", "document_verification", "not_cleared",
                           "The payslip text tries to instruct the automated reader; a clean copy is needed.", *COMPLIANCE)
    d.expect("rejected after the review", workflow.decide(c, "L027", "reject", "Payslip held for hidden instructions.", *APPROVER1) == "rejected")

    d.title("6. Segregation of duties and access control")
    d.prepare("L002")
    d.blocked("analyst approving (no permission)", lambda: workflow.decide(c, "L002", "approve", WHY, *ANALYST))
    d.blocked("supervisor approving (no permission)", lambda: workflow.decide(c, "L002", "approve", WHY, *SUPERVISOR))
    d.blocked("the preparer approving under an approver account", lambda: workflow.decide(c, "L002", "approve", WHY, "analyst1", "approver"))
    d.blocked("extracting documents after submission", lambda: extract_documents(c, MockProvider(), "L002", *ANALYST))
    for _ in range(5):
        authenticate(c, "approver1", "wrong")
    user, message = authenticate(c, "approver1", "demo1234")
    d.expect("account locks after 5 wrong passwords", user is None and "locked" in message.lower())

    d.title("7. New application with entry validation")
    d.blocked("a mortgage with no collateral and a silly amount", lambda: intake.create_application(
        c, "A003", "mortgage", 9_000_000_000, 500, "x", None, None, {}, *ANALYST))
    new_id = intake.create_application(c, "A006", "personal", 40_000_000, 24, "Education fees", None, None,
                                       intake.latest_document_pack(c, "A006"), *ANALYST)
    d.say(f"{new_id} created from the customer's document pack (fields empty until extracted)")
    result = checks.run_checks(c, new_id, *ANALYST)
    d.expect("rules refuse to run before AI extraction", not result.valid)
    d.expect(f"{new_id} reaches approval after extraction", d.prepare(new_id, extract=True) == "awaiting_approval")

    d.title("8. AI guardrails")
    d.blocked("sending a raw ID number to a model", lambda: ConfidentModel().explain({"x": "9900182001810018"}))
    explanation = explain_case(c, MockProvider(), "L013", *ANALYST)
    d.expect("normal explanation passes every check", explanation.source == "provider")
    liar = explain_case(c, ConfidentModel(), "L013", *ANALYST)
    d.expect("an overconfident model is replaced by the template", liar.source == "fallback")
    d.say("problems found: " + "; ".join(liar.problems))
    for question, expectation in [("When is a second approver needed?", "answered"),
                                  ("Does religion matter for the score?", "refused"),
                                  ("Should I approve this loan?", "refused"),
                                  ("What is the weather in Jakarta?", "not_covered")]:
        answer = ask_policy(c, MockProvider(), question, *ANALYST)
        d.expect(f"'{question}' -> {answer.status} {answer.citations}", answer.status == expectation)

    d.title("8b. Gemini adapter safety net (a simulated model: no network, no real key)")
    requests = []

    def simulated_model(url, headers, body, timeout):
        requests.append(body)
        facts = json.loads(json.loads(body)["input"].split("Facts (JSON):\n", 1)[1])
        step = {"type": "model_output", "content": [{"type": "text", "text": template_explanation(facts)}]}
        return 200, json.dumps({"status": "completed", "steps": [step], "usage": {"total_input_tokens": 300}}).encode()

    model = gemini.GeminiProvider(c, env={"GEMINI_API_KEY": "demo-not-a-real-key"}, transport=simulated_model,
                                  sleep=lambda seconds: None, limits=Limits(rpm=5, tpm=10_000, rpd=2))
    d.expect("first explanation uses the model", explain_case(c, model, "L013", *ANALYST).source == "provider")
    d.expect("asking again is served from the cache", explain_case(c, model, "L013", *ANALYST).cached)
    d.expect("only one request was sent", len(requests) == 1)
    model.guard.reserve("demo", 1)  # the second of today's two allowed requests
    limited = explain_case(c, model, "L011", *ANALYST)
    d.expect(f"limit reached: no request sent, UI says '{limited.notice}'",
             limited.notice == NOTICE_LIMIT and len(requests) == 1 and limited.source == "fallback")
    usage = model.guard.usage()
    d.say(f"AI calls today: {usage['used_today']} of {usage['limit_day']}")

    d.title("8c. Downloads are audited")
    exports.record_export(c, *SUPERVISOR, "control_mapping", "control_mapping.md", "| ID | Control |")
    last = audit.recent(c, 1)[0]
    d.expect("a download leaves an export.downloaded entry", last["action"] == "export.downloaded")
    d.say("entry details (size and SHA-256 only, never the content): " + last["details"])
    d.blocked("an analyst downloading a report", lambda: exports.record_export(
        c, "analyst1", "loan_analyst", "reconciliation_result", "r.txt", "x"))

    d.title("9. Reconciliation (output controls)")
    results = reconciliation.run_all(c, *SUPERVISOR)
    for r in results:
        d.say(f"{'PASS' if r.passed else 'FAIL'}  {r.id}  {r.title}")
        if not r.passed:
            d.failures.append(f"{r.id} {r.title}: {r.items[:3]}")
    t = reconciliation.totals(c)
    d.say(f"Approved Rp {t['approved_amount']:,}; disbursed Rp {t['disbursed_amount']:,} "
          f"({t['disbursed_count']} loans); awaiting release Rp {t['awaiting_release_amount']:,}")

    d.title("10. Tamper test: someone edits the audit log directly")
    c.execute("DROP TRIGGER audit_log_no_update")  # what a person with file access could do
    c.execute("UPDATE audit_log SET actor = 'mallory' WHERE id = 5")
    broken = {r.id for r in reconciliation.run_all(c, *SUPERVISOR) if not r.passed}
    d.expect("the hash chain detects the edit (REC-02)", "REC-02" in broken)

    d.title("Result")
    if d.failures:
        d.say(f"{len(d.failures)} step(s) did not behave as expected:")
        for f in d.failures:
            d.say(f" - {f}")
        return 1
    d.say("All steps behaved as the policy requires.")
    return 0


def main(argv=None, out=print) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--keep", metavar="DB", help="write to this new database file instead of a temporary one")
    args = parser.parse_args(argv)

    if args.keep:
        path = Path(args.keep)
        if path.exists():
            out(f"Refusing to overwrite {path}. Choose a new file name.")
            return 2
        return _run_on(path, out)
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        return _run_on(Path(tmp) / "demo.db", out)


def _run_on(path, out) -> int:
    conn = db.connect(path)
    try:
        db.init_schema(conn)
        seed_demo_users(conn)
        seed.seed_synthetic_data(conn)
        return run(conn, out)
    finally:
        conn.close()


if __name__ == "__main__":
    sys.exit(main())
