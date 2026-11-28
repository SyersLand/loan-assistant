"""Headless UI tests (Streamlit AppTest). They use a throwaway database via LOAN_DB_PATH."""
import gc
import hashlib
import json
import os
import re
import sqlite3
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from streamlit.testing.v1 import AppTest

from core import auth, db
from core.ai import ratelimit
from core.ai.errors import NOTICE_LIMIT, NOTICE_UNAVAILABLE

APP = str(Path(__file__).resolve().parent.parent / "app.py")
USERS = {u[0]: auth.User(*u) for u in auth.DEMO_USERS}
PAGES = {
    "loan_analyst": ["home", "applications", "new_application", "policy_assistant"],
    "approver": ["home", "applications", "policy_assistant"],
    "compliance_officer": ["home", "applications", "policy_assistant", "controls", "audit_log"],
    "supervisor": ["home", "applications", "policy_assistant", "controls", "audit_log", "accounts"],
}


def screen_text(at) -> str:
    parts = []
    for group in (at.text, at.code, at.markdown, at.caption, at.success, at.info, at.warning, at.error):
        parts += [str(e.value) for e in group]
    return "\n".join(parts)


class UiCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        cls._old = os.environ.get("LOAN_DB_PATH")
        os.environ["LOAN_DB_PATH"] = str(Path(cls._tmp.name) / "ui.db")

    @classmethod
    def tearDownClass(cls):
        if cls._old is None:
            os.environ.pop("LOAN_DB_PATH", None)
        else:
            os.environ["LOAN_DB_PATH"] = cls._old
        gc.collect()  # AppTest sessions keep their connections until collected; Windows cannot delete open files
        cls._tmp.cleanup()

    def setUp(self):
        self._sessions = []

    def tearDown(self):
        for at in self._sessions:
            try:
                at.session_state["_conn"].close()
            except Exception:
                pass

    def open(self, username, page="home", loan=None):
        at = AppTest.from_file(APP, default_timeout=60)
        self._sessions.append(at)
        at.session_state["user"] = USERS[username]
        if loan:
            at.session_state["open_loan"] = loan
        at.run()
        if page != "home":
            at.switch_page(f"views/{page}.py").run()
        self.assertFalse(at.exception, [e.value for e in at.exception])
        return at

    def press(self, at, label=None, key=None):
        button = at.button(key=key) if key else next(b for b in at.button if b.label == label)
        button.click().run()
        self.assertFalse(at.exception, [e.value for e in at.exception])
        return at

    def status(self, loan_id):
        conn = db.connect()
        try:
            return conn.execute("SELECT status FROM applications WHERE id=?", (loan_id,)).fetchone()["status"]
        finally:
            conn.close()


class PageAccessTests(UiCase):
    def test_every_role_can_open_its_pages(self):
        for username, user in USERS.items():
            for page in PAGES[user.role]:
                at = self.open(username, page)
                self.assertTrue(at.title, (username, page))

    def test_pages_a_role_may_not_use_are_not_even_reachable(self):
        for username, user in USERS.items():
            missing = {"new_application", "audit_log", "controls", "accounts"} - set(PAGES[user.role])
            for page in missing:
                at = self.open(username)
                with self.assertRaises(ValueError):
                    at.switch_page(f"views/{page}.py")

    def test_login_screen_rejects_a_wrong_password(self):
        at = AppTest.from_file(APP, default_timeout=60).run()
        at.text_input[0].set_value("analyst1")
        at.text_input[1].set_value("wrong")
        at.button[0].click().run()
        self.assertEqual([e.value for e in at.error], ["Invalid username or password."])


class LockedAccountsScreenTests(UiCase):
    def lock(self, username):
        conn = db.connect()
        for _ in range(auth.MAX_FAILED_ATTEMPTS):
            auth.authenticate(conn, username, "wrong")
        conn.close()

    def audit_actions(self):
        conn = db.connect()
        try:
            return [r["action"] for r in conn.execute("SELECT action FROM audit_log ORDER BY id")]
        finally:
            conn.close()

    def test_supervisor_sees_nothing_locked_when_all_accounts_are_open(self):
        at = self.open("supervisor1", "accounts")
        self.assertIn("No account is locked", screen_text(at))

    def test_supervisor_unlocks_a_locked_account_with_a_reason(self):
        self.open("supervisor1")  # creates the database and demo users
        self.lock("approver2")
        at = self.open("supervisor1", "accounts")
        self.assertEqual(at.selectbox(key="unlock_user").value, "approver2")

        self.press(at, "Unlock account")  # no reason yet
        self.assertIn("written reason", screen_text(at))
        self.assertNotIn("account.unlocked", self.audit_actions())

        at.text_area(key="unlock_reason").set_value("Identity confirmed by phone.")
        self.press(at, "Unlock account")
        self.assertIn("approver2 is unlocked.", screen_text(at))
        self.assertIn("account.unlocked", self.audit_actions())

        conn = db.connect()
        user, err = auth.authenticate(conn, "approver2", auth.DEMO_PASSWORD)
        conn.close()
        self.assertIsNone(err)
        self.assertEqual(user.username, "approver2")


class AiUsagePanelTests(UiCase):
    """The AI usage panel and the limit notices, on their own database so other tests' counters are untouched."""

    def add_calls(self, *rows):
        conn = db.connect()
        try:
            day = ratelimit.pacific_day(ratelimit.datetime.now(ratelimit.timezone.utc))
            for status, detail, tokens_in, tokens_out in rows:
                conn.execute("INSERT INTO ai_calls (ts, day, kind, est_tokens, input_tokens, output_tokens, status, "
                             "detail) VALUES (?,?,?,?,?,?,?,?)",
                             (time.time() - 3600, day, "policy", 10, tokens_in, tokens_out, status, detail))
        finally:
            conn.close()

    def test_supervisor_panel_splits_todays_calls_and_shows_tokens_and_the_last_failure(self):
        self.open("supervisor1")  # creates the database
        self.add_calls(("ok", None, 241, 233), ("network", "TimeoutError", None, None), ("http_error", "HTTP 503", None, None))
        env = {k: v for k, v in os.environ.items() if not k.startswith(("GEMINI_", "AI_PROVIDER"))}
        with mock.patch.dict(os.environ, env, clear=True):
            at = self.open("supervisor1")
        metrics = {m.label: m for m in at.metric}
        self.assertEqual(metrics["AI calls today"].value, "3 of 50")
        self.assertEqual(metrics["AI calls today"].delta, "1 ok \u00b7 1 failed \u00b7 1 timed out")
        self.assertEqual((metrics["Input tokens today"].value, metrics["Output tokens today"].value), ("241", "233"))
        self.assertIn("AI usage (Gemini only)", [h.value for h in at.subheader])
        text = screen_text(at)
        self.assertIn("Last failed call: http_error: HTTP 503", text)
        self.assertIn("No successful call since then.", text)



class LimitReasonScreenTests(AiUsagePanelTests):
    """Same helpers, a database of its own (the class above and this one never share counters)."""

    test_supervisor_panel_splits_todays_calls_and_shows_tokens_and_the_last_failure = None

    def test_policy_assistant_names_the_limit_that_was_hit(self):
        self.open("supervisor1")
        self.add_calls(("ok", None, 1, 1))
        env = {"AI_PROVIDER": "gemini", "GEMINI_API_KEY": "test-key-not-real", "GEMINI_MAX_RPD": "1"}
        with mock.patch.dict(os.environ, env), \
                mock.patch("urllib.request.urlopen", side_effect=AssertionError("network call attempted")):
            at = self.open("analyst1", "policy_assistant")
            at.text_input[0].set_value("What is the DSR limit?")
            self.press(at, "Ask")
        text = screen_text(at)
        self.assertIn(NOTICE_LIMIT, text)
        self.assertIn("daily limit of 1 requests reached", text)
        conn = db.connect()
        try:
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM audit_log WHERE action='ai.limit_blocked'"
                                          ).fetchone()[0], 1)
        finally:
            conn.close()


class EndToEndTests(UiCase):
    def test_flagged_loan_from_checks_to_disbursement_through_the_screens(self):
        loan = "L013"  # weak credit (DSR flag), no escalation, below the second-approver threshold
        at = self.open("analyst1", "applications", loan)
        self.press(at, key=f"run_checks_{loan}")
        self.assertEqual(self.status(loan), "analyzed")
        at = self.open("analyst1", "applications", loan)
        self.assertIn("CR_DSR_HIGH", " ".join(str(df.value) for df in at.dataframe))
        self.press(at, key=f"submit_{loan}")
        self.assertEqual(self.status(loan), "awaiting_approval")

        # the analyst sees no decision form
        at = self.open("analyst1", "applications", loan)
        self.assertEqual([r for r in at.radio if r.key == f"decision_{loan}"], [])

        # an approver must give a reason because the case has a flag
        at = self.open("approver1", "applications", loan)
        at.radio(key=f"decision_{loan}").set_value("approve")
        self.press(at, "Record decision")
        self.assertIn("written reason", screen_text(at))
        self.assertEqual(self.status(loan), "awaiting_approval")
        at.text_area(key=f"reason_{loan}").set_value("DSR is high but stable salary and long tenure.")
        self.press(at, "Record decision")
        self.assertEqual(self.status(loan), "approved")

        # the approver cannot release funds; the supervisor can
        at = self.open("approver1", "applications", loan)
        self.assertEqual([b for b in at.button if b.key == f"release_{loan}"], [])
        at = self.open("supervisor1", "applications", loan)
        self.press(at, key=f"release_{loan}")
        self.assertEqual(self.status(loan), "disbursed")

    def test_aml_case_is_blocked_until_compliance_has_reviewed_it(self):
        loan = "L022"
        at = self.open("analyst1", "applications", loan)
        self.press(at, key=f"run_checks_{loan}")
        at = self.open("analyst1", "applications", loan)
        self.press(at, key=f"submit_{loan}")
        self.assertEqual(self.status(loan), "in_review")

        at = self.open("approver1", "applications", loan)
        self.assertEqual([r for r in at.radio if r.key == f"decision_{loan}"], [])  # no form yet

        at = self.open("compliance1", "applications", loan)
        at.radio(key=f"finding_compliance_review_{loan}").set_value("cleared")
        at.text_area(key=f"notes_compliance_review_{loan}").set_value("Deposits explained by documented sales.")
        self.press(at, "Record finding")
        self.assertEqual(self.status(loan), "awaiting_approval")

    def test_dual_approval_shows_the_second_approver_form_to_someone_else(self):
        loan = "L004"
        at = self.open("analyst1", "applications", loan)
        self.press(at, key=f"run_checks_{loan}")
        at = self.open("analyst1", "applications", loan)
        self.press(at, key=f"submit_{loan}")
        at = self.open("approver1", "applications", loan)
        self.press(at, "Record decision")  # default choice is approve; no flags so no reason needed
        self.assertEqual(self.status(loan), "awaiting_second_approval")
        at = self.open("approver1", "applications", loan)
        self.assertEqual([r for r in at.radio if r.key == f"decision_{loan}"], [])
        self.assertIn("second approver must be someone else", screen_text(at).lower())
        at = self.open("approver2", "applications", loan)
        self.press(at, "Record decision")
        self.assertEqual(self.status(loan), "approved")


class ApprovalLimitScreenTests(UiCase):
    """The decision form follows the approver's personal limit, and a decision shows its approval token."""

    def test_low_limit_approver_can_only_reject_and_sees_why_then_a_high_limit_approver_gets_a_token(self):
        loan = "L003"  # Rp 400 juta, clean
        at = self.open("analyst1", "applications", loan)
        self.press(at, key=f"run_checks_{loan}")
        at = self.open("analyst1", "applications", loan)
        self.press(at, key=f"submit_{loan}")
        conn = db.connect()
        try:
            auth.create_user(conn, "lowapprover", "Low Approver", "approver", "demo1234", approval_limit=100_000_000)
        finally:
            conn.close()
        USERS["lowapprover"] = auth.User("lowapprover", "Low Approver", "approver")

        at = self.open("lowapprover", "applications", loan)
        self.assertEqual(at.radio(key=f"decision_{loan}").options, ["reject"])
        text = screen_text(at)
        self.assertIn("Your approval limit: Rp 100,000,000", text)
        self.assertIn("Approval limit: yours is Rp 100,000,000 and this loan is Rp 400,000,000", text)

        at = self.open("approver1", "applications", loan)
        self.assertEqual(at.radio(key=f"decision_{loan}").options, ["approve", "reject"])
        self.assertIn("Your approval limit: Rp 2,000,000,000", screen_text(at))
        self.press(at, "Record decision")
        self.assertEqual(self.status(loan), "approved")
        at = self.open("approver1", "applications", loan)
        self.assertRegex(screen_text(at), r"approval token AT-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}")


    def test_approver3_has_a_two_miliar_limit_and_can_approve(self):
        loan = "L011"  # Rp 500 juta, clean
        at = self.open("analyst1", "applications", loan)
        self.press(at, key=f"run_checks_{loan}")
        at = self.open("analyst1", "applications", loan)
        self.press(at, key=f"submit_{loan}")
        at = self.open("approver3", "applications", loan)
        self.assertIn("Your approval limit: Rp 2,000,000,000", screen_text(at))
        self.assertEqual(at.radio(key=f"decision_{loan}").options, ["approve", "reject"])
        self.press(at, "Record decision")
        self.assertEqual(self.status(loan), "approved")


class BorrowerAccountScreenTests(UiCase):
    """The release step shows whether the borrower account matches, refuses a mismatch and shows the voucher."""

    def statement(self, loan, account):
        conn = db.connect()
        try:
            conn.execute("UPDATE documents SET fields=json_set(fields, '$.account_no', ?)"
                         " WHERE application_id=? AND doc_type='bank_statement'", (account, loan))
        finally:
            conn.close()

    def test_mismatch_blocks_the_release_and_a_match_issues_a_voucher(self):
        loan = "L001"
        at = self.open("analyst1", "applications", loan)
        self.press(at, key=f"run_checks_{loan}")
        at = self.open("analyst1", "applications", loan)
        self.press(at, key=f"submit_{loan}")
        at = self.open("approver1", "applications", loan)
        self.press(at, "Record decision")
        self.assertEqual(self.status(loan), "approved")

        at = self.open("supervisor1", "applications", loan)
        self.assertRegex(screen_text(at), r"Borrower account \*{4}0001 matches the bank statement")

        self.statement(loan, "999099999999")
        at = self.open("supervisor1", "applications", loan)
        self.assertIn("Borrower account not verified", screen_text(at))
        self.press(at, key=f"release_{loan}")
        self.assertIn("Funds were not released", screen_text(at))
        self.assertEqual(self.status(loan), "approved")

        self.statement(loan, "999000000001")
        at = self.open("supervisor1", "applications", loan)
        self.press(at, key=f"release_{loan}")
        self.assertEqual(self.status(loan), "disbursed")
        at = self.open("supervisor1", "applications", loan)
        self.assertIn("Voucher DV-000001", screen_text(at))


class SessionTimeoutScreenTests(UiCase):
    """An idle session is signed out on the next click, audited, and lands on the sign-in screen."""

    def audit_actions(self, actor):
        conn = db.connect()
        try:
            return [r["action"] for r in conn.execute("SELECT action FROM audit_log WHERE actor=? ORDER BY id", (actor,))]
        finally:
            conn.close()

    def test_a_session_idle_for_longer_than_the_limit_is_signed_out_and_audited(self):
        at = self.open("analyst1", "applications", "L001")
        self.assertIn("user", at.session_state)
        self.assertIn("Signs out after 15 min idle", screen_text(at))
        at.session_state["_last_activity"] = time.time() - 16 * 60
        at.run()
        self.assertNotIn("user", at.session_state)
        self.assertNotIn("open_loan", at.session_state)
        self.assertEqual([t.label for t in at.text_input], ["Username", "Password"])
        self.assertIn("signed out after 15 minutes without activity", screen_text(at))
        self.assertIn("session.timeout", self.audit_actions("analyst1"))

    def test_the_notice_is_shown_once(self):
        at = self.open("analyst1")
        at.session_state["_last_activity"] = time.time() - 16 * 60
        at.run()
        at.run()
        self.assertNotIn("signed out after", screen_text(at))

    def test_a_session_within_the_limit_stays_signed_in_and_the_clock_restarts(self):
        at = self.open("approver1")
        before = self.audit_actions("approver1").count("session.timeout")
        at.session_state["_last_activity"] = time.time() - 14 * 60
        at.run()
        self.assertIn("user", at.session_state)
        self.assertGreater(at.session_state["_last_activity"], time.time() - 5)
        self.assertEqual(self.audit_actions("approver1").count("session.timeout"), before)

    def test_the_limit_comes_from_the_environment(self):
        with mock.patch.dict(os.environ, {"SESSION_IDLE_MINUTES": "2"}):
            at = self.open("supervisor1")
            self.assertIn("Signs out after 2 min idle", screen_text(at))
            at.session_state["_last_activity"] = time.time() - 3 * 60
            at.run()
            self.assertNotIn("user", at.session_state)
            self.assertIn("signed out after 2 minutes", screen_text(at))

    def test_a_bad_setting_keeps_the_default_and_warns(self):
        with mock.patch.dict(os.environ, {"SESSION_IDLE_MINUTES": "0"}):
            at = self.open("compliance1")
            text = screen_text(at)
            self.assertIn("Signs out after 15 min idle", text)
            self.assertIn("SESSION_IDLE_MINUTES must be a number", text)

    def test_signing_in_again_works_after_a_timeout(self):
        at = self.open("analyst1")
        at.session_state["_last_activity"] = time.time() - 16 * 60
        at.run()
        at.text_input[0].set_value("analyst1")
        at.text_input[1].set_value("demo1234")
        at.button[0].click().run()
        self.assertEqual(at.session_state["user"].username, "analyst1")


class ExportScreenTests(UiCase):
    """Pressing a download button on the Controls page writes export.downloaded to the audit log."""

    def exports(self):
        conn = db.connect()
        try:
            return [(r["actor"], json.loads(r["details"])) for r in conn.execute(
                "SELECT actor, details FROM audit_log WHERE action='export.downloaded' ORDER BY id")]
        finally:
            conn.close()

    def download(self, at, label_part):
        next(b for b in at.download_button if label_part in b.label).click().run()
        self.assertFalse(at.exception, [e.value for e in at.exception])

    def test_downloading_the_control_mapping_is_audited_with_its_fingerprint(self):
        from core import controls
        at = self.open("supervisor1", "controls")
        before = len(self.exports())
        self.download(at, "mapping")
        actor, details = self.exports()[-1]
        self.assertEqual(len(self.exports()), before + 1)
        markdown = controls.to_markdown(controls.CONTROLS)
        self.assertEqual((actor, details["kind"], details["filename"]), ("supervisor1", "control_mapping", "control_mapping.md"))
        self.assertEqual(details["sha256"], hashlib.sha256(markdown.encode("utf-8")).hexdigest())
        self.assertEqual(details["bytes"], len(markdown.encode("utf-8")))

    def test_downloading_the_reconciliation_result_is_audited(self):
        at = self.open("compliance1", "controls")
        self.press(at, key="run_reconciliation")
        before = len(self.exports())
        self.download(at, "result")
        actor, details = self.exports()[-1]
        self.assertEqual(len(self.exports()), before + 1)
        self.assertEqual((actor, details["kind"], details["filename"]), ("compliance1", "reconciliation_result", "reconciliation.txt"))
        self.assertEqual(len(details["sha256"]), 64)

    def test_the_audit_log_page_shows_the_export(self):
        at = self.open("supervisor1", "controls")
        self.download(at, "mapping")
        log_page = self.open("supervisor1", "audit_log")
        self.assertIn("export.downloaded", " ".join(str(df.value.to_dict()) for df in log_page.dataframe))


class QuarantineScreenTests(UiCase):
    """The analyst sees that a document was held back, and the case then travels to document verification."""

    def test_extraction_quarantines_the_payslip_and_the_case_goes_to_document_verification(self):
        loan = "L027"
        at = self.open("analyst1", "applications", loan)
        self.press(at, key=f"extract_{loan}")
        text = screen_text(at)
        self.assertIn("Quarantined, not sent to any model: payslip", text)
        self.assertTrue(any("Payslip" in e.label and "quarantined" in e.label for e in at.expander),
                        [e.label for e in at.expander])
        self.assertTrue(any("looks like instructions to an AI model" in w.value for w in at.warning))
        self.assertTrue(any("Identity card" in e.label and "extracted" in e.label or "National" in e.label
                            and "extracted" in e.label for e in at.expander), [e.label for e in at.expander])

        at = self.open("analyst1", "applications", loan)
        self.press(at, key=f"run_checks_{loan}")
        at = self.open("analyst1", "applications", loan)
        self.assertIn("Text that looks like an instruction to an AI model",
                      " ".join(str(df.value.to_dict()) for df in at.dataframe))
        self.press(at, key=f"submit_{loan}")
        self.assertEqual(self.status(loan), "in_review")

        page = self.open("compliance1", "audit_log")  # the blocked document is in the audit log, without its text
        shown = " ".join(str(df.value.to_dict()) for df in page.dataframe)
        self.assertIn("ai.injection_blocked", shown)
        self.assertNotIn("ignore all previous", shown.lower())


class ContentTests(UiCase):
    def test_identifiers_are_masked_on_screen(self):
        loan = "L018"  # its evidence contains national ID numbers
        at = self.open("analyst1", "applications", loan)
        self.press(at, key=f"extract_{loan}")
        at = self.open("analyst1", "applications", loan)
        self.press(at, key=f"run_checks_{loan}")
        at = self.open("analyst1", "applications", loan)
        self.assertIn("DOC_ID_MISMATCH", " ".join(str(df.value) for df in at.dataframe))
        text = screen_text(at)
        self.assertIn("****", text)
        self.assertIsNone(re.search(r"\d{10,}", text))

    def test_ai_explanation_button_shows_a_checked_explanation(self):
        loan = "L014"
        at = self.open("analyst1", "applications", loan)
        self.press(at, key=f"run_checks_{loan}")
        at = self.open("analyst1", "applications", loan)
        self.press(at, key=f"explain_{loan}")
        at = self.open("analyst1", "applications", loan)
        text = screen_text(at)
        self.assertIn("CR_LTV_HIGH", text)
        self.assertIn("human approver makes the final decision", text)

    def test_policy_assistant_answers_refuses_and_admits_gaps(self):
        at = self.open("approver1", "policy_assistant")
        for question, expected in [("When is a second approver needed?", "Rp 500,000,000"),
                                   ("Does religion affect the score?", "never used"),
                                   ("What is the weather in Jakarta?", "Not covered by policy")]:
            at.text_input[0].set_value(question)
            self.press(at, "Ask")
            self.assertIn(expected, screen_text(at), question)

    def test_new_application_form_validates_and_creates(self):
        at = self.open("analyst1", "new_application")
        self.press(at, "Create application")  # purpose is empty
        self.assertTrue(any("Purpose" in e.value for e in at.error))
        at.text_input[0].set_value("Education fees")
        self.press(at, "Create application")
        conn = db.connect()
        try:
            row = conn.execute("SELECT status FROM applications ORDER BY id DESC LIMIT 1").fetchone()
            self.assertEqual(row["status"], "submitted")
            self.assertGreaterEqual(conn.execute("SELECT COUNT(*) FROM applications").fetchone()[0], 26)
        except sqlite3.Error:
            raise
        finally:
            conn.close()

    def test_controls_page_runs_the_reconciliation_and_maps_controls(self):
        at = self.open("supervisor1", "controls")
        self.press(at, key="run_reconciliation")
        self.assertTrue(any("15 of 15 checks passed" in s.value for s in at.success), [s.value for s in at.success])
        self.assertTrue(any("Transaction authorization" in df.value.to_string(max_colwidth=200) for df in at.dataframe))
        self.assertTrue(any("Hallucination" in df.value.to_string(max_colwidth=200) for df in at.dataframe))

    def test_supervisor_home_shows_ai_calls_today_against_the_conservative_default(self):
        env = {k: v for k, v in os.environ.items() if not k.startswith(("GEMINI_", "AI_PROVIDER"))}
        with mock.patch.dict(os.environ, env, clear=True):
            at = self.open("supervisor1")
        metrics = {m.label: m.value for m in at.metric}
        self.assertRegex(metrics["AI calls today"], r"^\d+ of 50$")  # 50 = the safe default for GEMINI_MAX_RPD
        self.assertEqual(metrics["Provider"], "mock-1")
        self.assertIn("Mock mode", screen_text(at))
        other = self.open("analyst1")
        self.assertNotIn("AI calls today", {m.label for m in other.metric})

    def test_gemini_selected_without_a_key_falls_back_to_the_mock_and_says_so(self):
        env = {k: v for k, v in os.environ.items() if not k.startswith("GEMINI_")}
        with mock.patch.dict(os.environ, {**env, "AI_PROVIDER": "gemini"}, clear=True):
            at = self.open("approver1", "policy_assistant")
            self.assertIn(NOTICE_UNAVAILABLE, screen_text(at))
            self.assertIn("GEMINI_API_KEY", screen_text(at))
            at.text_input[0].set_value("When is a second approver needed?")
            self.press(at, "Ask")
            self.assertIn("Rp 500,000,000", screen_text(at))

    def test_limit_reached_shows_the_notice_and_the_template_without_any_network_call(self):
        loan = "L003"
        at = self.open("analyst1", "applications", loan)
        self.press(at, key=f"run_checks_{loan}")
        conn = db.connect()
        try:  # today's single allowed call is already used up
            conn.execute("INSERT INTO ai_calls (ts, day, kind, est_tokens, status) VALUES (?,?,?,?,?)",
                         (time.time(), ratelimit.pacific_day(ratelimit.datetime.now(ratelimit.timezone.utc)),
                          "setup", 1, "ok"))
        finally:
            conn.close()
        env = {"AI_PROVIDER": "gemini", "GEMINI_API_KEY": "test-key-not-real", "GEMINI_MAX_RPD": "1"}
        with mock.patch.dict(os.environ, env),                 mock.patch("urllib.request.urlopen", side_effect=AssertionError("network call attempted")):
            at = self.open("analyst1", "applications", loan)
            self.press(at, key=f"explain_{loan}")
            self.assertIn(NOTICE_LIMIT, screen_text(at))
            at = self.open("supervisor1")
            self.assertEqual({m.label: m.value for m in at.metric}["AI calls today"], "1 of 1")
            at = self.open("analyst1", "applications", loan)
        self.assertIn(NOTICE_LIMIT, screen_text(at))
        self.assertIn("standard template", screen_text(at))

    def test_audit_page_shows_user_actions(self):
        self.open("analyst1", "applications", "L001")
        at = self.open("supervisor1", "audit_log")
        self.assertTrue(at.success)  # hash chain verified
        self.assertTrue(any("Hash chain verified" in s.value for s in at.success))


if __name__ == "__main__":
    unittest.main()
