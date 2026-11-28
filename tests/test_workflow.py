import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import json
import re

from core import approval_token, audit, auth, checks, db, intake, seed, workflow
from core.ai.providers import MockProvider
from core.ai.service import extract_documents
from core.workflow import WorkflowError

ANALYST = ("analyst1", "loan_analyst")
APPROVER1 = ("approver1", "approver")
APPROVER2 = ("approver2", "approver")
APPROVER3 = ("approver3", "approver")
COMPLIANCE = ("compliance1", "compliance_officer")
SUPERVISOR = ("supervisor1", "supervisor")
REASON = "Documented rationale for this decision."


class WorkflowCase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.conn = db.connect(Path(self._tmp.name) / "wf.db")
        db.init_schema(self.conn)
        auth.seed_demo_users(self.conn)  # approvers need a recorded approval limit
        seed.seed_synthetic_data(self.conn)

    def tearDown(self):
        self.conn.close()
        self._tmp.cleanup()

    def status(self, loan_id):
        return workflow.get_status(self.conn, loan_id)

    def prepare(self, loan_id):
        """Checks run and submitted by the analyst; returns the new status."""
        checks.run_checks(self.conn, loan_id, *ANALYST)
        return workflow.submit_for_approval(self.conn, loan_id, *ANALYST)

    def review_all(self, loan_id, finding="cleared"):
        for t in workflow.state(self.conn, loan_id)["open_reviews"]:
            workflow.record_review(self.conn, loan_id, t, finding, "Reviewed all evidence carefully.", *COMPLIANCE)

    def decide(self, loan_id, who, decision="approve", reason=REASON):
        return workflow.decide(self.conn, loan_id, decision, reason, *who)

    def assertChainValid(self):
        self.assertEqual(audit.verify_chain(self.conn), (True, None))


class HappyPathTests(WorkflowCase):
    def test_clean_loan_goes_all_the_way_to_disbursement(self):
        self.assertEqual(self.status("L001"), "submitted")
        checks.run_checks(self.conn, "L001", *ANALYST)
        self.assertEqual(self.status("L001"), "analyzed")
        self.assertEqual(workflow.submit_for_approval(self.conn, "L001", *ANALYST), "awaiting_approval")
        self.assertEqual(self.decide("L001", APPROVER1, reason=""), "approved")  # no flags: reason optional
        self.assertEqual(workflow.release_funds(self.conn, "L001", *SUPERVISOR), 30_000_000)
        st = workflow.state(self.conn, "L001")
        self.assertEqual(st["status"], "disbursed")
        self.assertEqual(st["disbursement"]["released_by"], "supervisor1")
        self.assertEqual([e["to_status"] for e in st["events"]],
                         ["submitted", "analyzed", "awaiting_approval", "approved", "disbursed"])
        self.assertChainValid()

    def test_history_status_and_audit_agree(self):
        self.prepare("L001")
        last_event = workflow.state(self.conn, "L001")["events"][-1]
        self.assertEqual(last_event["to_status"], self.status("L001"))
        self.assertEqual(audit.recent(self.conn, 1)[0]["action"], "workflow.submitted")


class DualApprovalTests(WorkflowCase):
    def test_above_threshold_needs_a_different_second_approver(self):
        self.prepare("L004")  # Rp 750 juta
        self.assertEqual(self.decide("L004", APPROVER1), "awaiting_second_approval")
        with self.assertRaisesRegex(WorkflowError, "different person"):
            self.decide("L004", APPROVER1)
        self.assertEqual(self.status("L004"), "awaiting_second_approval")
        self.assertEqual(self.decide("L004", APPROVER2), "approved")
        self.assertEqual([a["stage"] for a in workflow.state(self.conn, "L004")["approvals"]], [1, 2])

    def test_exactly_the_threshold_needs_only_one_approver(self):
        self.prepare("L011")  # exactly Rp 500 juta
        self.assertEqual(self.decide("L011", APPROVER1), "approved")

    def test_second_approver_can_reject(self):
        self.prepare("L004")
        self.decide("L004", APPROVER1)
        self.assertEqual(self.decide("L004", APPROVER2, "reject"), "rejected")


class ApprovalLimitTests(WorkflowCase):
    """Each approver has a personal limit. Approving above it is refused; rejecting is always allowed."""

    def new_approver(self, name, limit):
        auth.create_user(self.conn, name, name.title(), "approver", "demo1234", approval_limit=limit)
        return (name, "approver")

    def approvals(self, loan_id):
        return self.conn.execute("SELECT * FROM approvals WHERE application_id=?", (loan_id,)).fetchall()

    def test_demo_approvers_cover_every_seeded_loan(self):
        self.assertEqual(workflow.approval_limit(self.conn, "approver1"), 2_000_000_000)
        self.assertEqual(workflow.approval_limit(self.conn, "approver2"), 800_000_000)
        self.assertEqual(workflow.approval_limit(self.conn, "approver3"), 2_000_000_000)
        self.assertEqual(max(r[0] for r in self.conn.execute("SELECT amount FROM applications")), 750_000_000)

    def test_approving_above_the_limit_is_refused_audited_and_leaves_no_trace(self):
        low = self.new_approver("extra1", 500_000_000)
        self.prepare("L004")  # Rp 750 juta
        with self.assertRaisesRegex(WorkflowError, "Approval limit: yours is Rp 500,000,000 and this loan is Rp 750,000,000"):
            self.decide("L004", low)
        self.assertEqual(self.status("L004"), "awaiting_approval")
        self.assertEqual(self.approvals("L004"), [])
        denied = [r for r in audit.recent(self.conn, 10) if r["action"] == "workflow.decide.denied"]
        self.assertEqual(len(denied), 1)
        self.assertIn('"reason":"approval_limit"', denied[0]["details"])
        self.assertIn("Rp 750,000,000", denied[0]["details"])
        self.assertChainValid()

    def test_the_same_approver_may_still_reject_above_the_limit(self):
        low = self.new_approver("extra1", 500_000_000)
        self.prepare("L004")
        self.assertEqual(self.decide("L004", low, "reject"), "rejected")
        self.assertIsNotNone(self.approvals("L004")[0]["token"])

    def test_limit_boundary_is_inclusive(self):
        exact = self.new_approver("extra1", 750_000_000)
        under = self.new_approver("extra2", 749_999_999)
        self.prepare("L004")
        with self.assertRaisesRegex(WorkflowError, "Approval limit"):
            self.decide("L004", under)
        self.assertEqual(self.decide("L004", exact), "awaiting_second_approval")

    def test_no_recorded_limit_means_no_authority_to_approve(self):
        self.prepare("L001")
        none = self.new_approver("extra1", None)
        with self.assertRaisesRegex(WorkflowError, "No approval limit is recorded"):
            self.decide("L001", none)
        with self.assertRaisesRegex(WorkflowError, "No approval limit is recorded"):
            self.decide("L001", ("ghost", "approver"))  # not a user at all
        self.assertEqual(self.status("L001"), "awaiting_approval")

    def test_the_second_approver_is_checked_against_their_own_limit(self):
        low = self.new_approver("extra1", 600_000_000)
        self.prepare("L004")
        self.decide("L004", APPROVER1)
        with self.assertRaisesRegex(WorkflowError, "Approval limit"):
            self.decide("L004", low)
        self.assertEqual(self.decide("L004", APPROVER2), "approved")

    def dual_approval_with_approver1_and_approver3(self, loan, amount):
        """approver2 (Rp 800 juta) cannot be the second approver above its limit; approver3 (Rp 2 miliar) can."""
        self.conn.execute("UPDATE applications SET amount=? WHERE id=?", (amount, loan))
        self.prepare(loan)
        self.assertEqual(self.decide(loan, APPROVER1), "awaiting_second_approval")
        with self.assertRaisesRegex(WorkflowError, "Approval limit: yours is Rp 800,000,000"):
            self.decide(loan, APPROVER2)
        self.assertEqual(self.status(loan), "awaiting_second_approval")
        self.assertEqual(self.decide(loan, APPROVER3), "approved")
        rows = self.approvals(loan)
        self.assertEqual(sorted((r["approver"], r["stage"], r["approver_limit"]) for r in rows),
                         [("approver1", 1, 2_000_000_000), ("approver3", 2, 2_000_000_000)])
        self.assertTrue(all(r["token"] for r in rows))
        self.assertChainValid()

    def test_a_loan_just_above_800_juta_completes_dual_approval_with_approver1_and_approver3(self):
        self.dual_approval_with_approver1_and_approver3("L011", 800_000_001)
        self.assertEqual(workflow.release_funds(self.conn, "L011", *SUPERVISOR), 800_000_001)
        from core import reconciliation
        self.assertEqual([c.id for c in reconciliation.run_all(self.conn, *SUPERVISOR) if not c.passed], [])

    def test_a_loan_of_1_5_miliar_completes_dual_approval_with_approver1_and_approver3(self):
        self.dual_approval_with_approver1_and_approver3("L003", 1_500_000_000)

    def test_a_loan_of_exactly_2_miliar_completes_dual_approval_because_the_limit_is_inclusive(self):
        self.dual_approval_with_approver1_and_approver3("L003", 2_000_000_000)

    def test_the_largest_loan_the_product_rules_allow_is_within_every_2_miliar_approver_limit(self):
        from core import policy_params as P
        self.assertEqual(max(a for a, _ in P.PRODUCT_LIMITS.values()), 2_000_000_000)
        self.assertEqual(P.DEMO_APPROVAL_LIMITS["approver1"], P.DEMO_APPROVAL_LIMITS["approver3"])
        self.assertGreaterEqual(P.DEMO_APPROVAL_LIMITS["approver3"], max(a for a, _ in P.PRODUCT_LIMITS.values()))

    def test_can_approve_amount_boundaries(self):
        self.assertEqual(workflow.can_approve_amount(100, 100), (True, ""))
        self.assertFalse(workflow.can_approve_amount(100, 101)[0])
        self.assertFalse(workflow.can_approve_amount(None, 1)[0])
        self.assertEqual(workflow.can_approve_amount(0, 0), (True, ""))

    def test_the_limit_in_force_is_stored_with_the_decision(self):
        self.prepare("L001")
        self.decide("L001", APPROVER1)
        self.assertEqual(self.approvals("L001")[0]["approver_limit"], 2_000_000_000)


class DisbursementVoucherTests(WorkflowCase):
    def release(self, loan_id):
        self.prepare(loan_id)
        self.decide(loan_id, APPROVER1)
        return workflow.release_funds(self.conn, loan_id, *SUPERVISOR)

    def disbursements(self):
        return self.conn.execute("SELECT * FROM disbursements ORDER BY id").fetchall()

    def test_vouchers_are_issued_in_sequence_and_record_the_borrower_account(self):
        self.release("L001")
        self.release("L002")
        rows = self.disbursements()
        self.assertEqual([r["voucher_no"] for r in rows], ["DV-000001", "DV-000002"])
        for r in rows:
            loan = self.conn.execute("SELECT applicant_id FROM applications WHERE id=?", (r["application_id"],)).fetchone()
            on_file = self.conn.execute("SELECT account_no FROM applicants WHERE id=?", (loan[0],)).fetchone()[0]
            self.assertEqual(r["account_no"], on_file)

    def test_the_voucher_is_in_the_history_and_audit_but_the_full_account_number_is_not(self):
        self.release("L001")
        entry = next(r for r in audit.recent(self.conn, 10) if r["action"] == "workflow.disbursed")
        self.assertIn("DV-000001", entry["details"])
        self.assertIn("Rp 30,000,000", entry["details"])
        account = self.disbursements()[0]["account_no"]
        self.assertNotIn(account, entry["details"])
        self.assertIn("****" + account[-4:], entry["details"])
        note = workflow.state(self.conn, "L001")["events"][-1]["note"]
        self.assertIn("DV-000001", note)
        self.assertChainValid()

    def test_a_large_amount_never_appears_as_a_long_digit_run_in_the_audit_log(self):
        self.conn.execute("UPDATE applications SET amount=1000000000 WHERE id='L011'")  # exactly Rp 1 miliar
        self.prepare("L011")
        self.decide("L011", APPROVER1)  # above Rp 500 juta: a second approver is needed
        self.decide("L011", APPROVER3)
        workflow.release_funds(self.conn, "L011", *SUPERVISOR)
        entry = next(r for r in audit.recent(self.conn, 10) if r["action"] == "workflow.disbursed")
        self.assertIn("Rp 1,000,000,000", entry["details"])
        self.assertIsNone(re.search(r"(?<![0-9a-f])\d{10,}(?![0-9a-f])", entry["details"]))

    def test_the_state_exposes_the_voucher(self):
        self.release("L001")
        self.assertEqual(workflow.state(self.conn, "L001")["disbursement"]["voucher_no"], "DV-000001")

    def test_a_loan_cannot_be_released_twice_or_before_approval(self):
        self.release("L001")
        with self.assertRaisesRegex(WorkflowError, "Only approved loans"):
            workflow.release_funds(self.conn, "L001", *SUPERVISOR)
        self.prepare("L002")
        with self.assertRaisesRegex(WorkflowError, "Only approved loans"):
            workflow.release_funds(self.conn, "L002", *SUPERVISOR)
        self.assertEqual(len(self.disbursements()), 1)


class BorrowerAccountTests(WorkflowCase):
    """Funds go only to the borrower's own account: the account on file must match the bank statement."""

    def approved(self, loan_id):
        self.prepare(loan_id)
        self.decide(loan_id, APPROVER1)

    def change_statement(self, loan_id, **fields):
        row = self.conn.execute("SELECT fields FROM documents WHERE application_id=? AND doc_type='bank_statement'",
                                (loan_id,)).fetchone()
        data = json.loads(row[0])
        data.update(fields)
        self.conn.execute("UPDATE documents SET fields=? WHERE application_id=? AND doc_type='bank_statement'",
                          (json.dumps(data), loan_id))

    def refused(self, loan_id, pattern):
        with self.assertRaisesRegex(WorkflowError, pattern):
            workflow.release_funds(self.conn, loan_id, *SUPERVISOR)
        self.assertEqual(self.status(loan_id), "approved")
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM disbursements").fetchone()[0], 0)
        denied = [r for r in audit.recent(self.conn, 10) if r["action"] == "workflow.disburse.denied"]
        self.assertEqual(len(denied), 1)
        self.assertIn("borrower_account_not_verified", denied[0]["details"])
        self.assertChainValid()

    def test_a_matching_account_verifies_and_shows_only_the_last_four_digits(self):
        self.approved("L001")
        check = workflow.verify_borrower_account(self.conn, "L001")
        self.assertTrue(check["verified"])
        self.assertRegex(check["masked"], r"^\*{4}\d{4}$")

    def test_a_statement_for_another_account_blocks_the_release(self):
        self.approved("L001")
        self.change_statement("L001", account_no="999099999999")
        self.refused("L001", "bank statement is for account \\*\\*\\*\\*9999, not \\*\\*\\*\\*0001")

    def test_a_statement_in_someone_elses_name_blocks_the_release(self):
        self.approved("L001")
        self.change_statement("L001", holder_name="Budi Santoso")
        self.refused("L001", "account holder on the bank statement is not the applicant")

    def test_no_account_on_file_blocks_the_release(self):
        self.approved("L001")
        self.conn.execute("UPDATE applicants SET account_no='12' WHERE id='A001'")
        self.refused("L001", "no valid account number on file")

    def test_spaces_and_dashes_in_the_statement_account_do_not_matter(self):
        self.approved("L001")
        account = self.conn.execute("SELECT account_no FROM applicants WHERE id='A001'").fetchone()[0]
        self.change_statement("L001", account_no=f"{account[:4]}-{account[4:8]} {account[8:]}")
        self.assertEqual(workflow.release_funds(self.conn, "L001", *SUPERVISOR), 30_000_000)

    def test_the_refusal_message_never_contains_a_full_account_number(self):
        self.approved("L001")
        self.change_statement("L001", account_no="999099999999")
        account = self.conn.execute("SELECT account_no FROM applicants WHERE id='A001'").fetchone()[0]
        with self.assertRaises(WorkflowError) as caught:
            workflow.release_funds(self.conn, "L001", *SUPERVISOR)
        self.assertNotIn(account, str(caught.exception))
        self.assertNotIn("999099999999", str(caught.exception))

    def test_the_segregation_and_status_checks_still_come_first(self):
        self.approved("L001")
        with self.assertRaisesRegex(WorkflowError, "took part"):
            workflow.release_funds(self.conn, "L001", "approver1", "supervisor")


class ApprovalTokenTests(WorkflowCase):
    def approvals(self, loan_id):
        return self.conn.execute("SELECT * FROM approvals WHERE application_id=? ORDER BY stage", (loan_id,)).fetchall()

    def test_every_decision_gets_a_64_hex_token_that_recomputes(self):
        self.prepare("L001")
        self.decide("L001", APPROVER1)
        row = self.approvals("L001")[0]
        self.assertRegex(row["token"], r"^[0-9a-f]{64}$")
        self.assertEqual(row["token"], approval_token.expected_for(self.conn, row))

    def test_rejections_get_tokens_too_and_differ_from_approvals(self):
        self.prepare("L001")
        self.prepare("L002")
        self.decide("L001", APPROVER1)
        self.decide("L002", APPROVER1, "reject")
        self.assertNotEqual(self.approvals("L001")[0]["token"], self.approvals("L002")[0]["token"])
        self.assertEqual(self.approvals("L002")[0]["decision"], "reject")

    def test_the_second_token_is_bound_to_the_first(self):
        self.prepare("L004")
        self.decide("L004", APPROVER1)
        self.decide("L004", APPROVER2)
        first, second = self.approvals("L004")
        self.assertEqual(second["token"], approval_token.expected_for(self.conn, second))
        self.conn.execute("DROP TRIGGER approvals_no_update")
        self.conn.execute("UPDATE approvals SET token=? WHERE id=?", ("0" * 64, first["id"]))
        self.assertNotEqual(second["token"], approval_token.expected_for(self.conn, second))

    def test_changing_the_reason_or_the_amount_afterwards_breaks_the_token(self):
        self.prepare("L013")
        self.decide("L013", APPROVER1)
        row = self.approvals("L013")[0]
        self.conn.execute("UPDATE applications SET amount = amount + 1 WHERE id='L013'")
        self.assertNotEqual(row["token"], approval_token.expected_for(self.conn, row))
        self.conn.execute("UPDATE applications SET amount = amount - 1 WHERE id='L013'")
        self.assertEqual(row["token"], approval_token.expected_for(self.conn, row))
        self.conn.execute("DROP TRIGGER approvals_no_update")
        self.conn.execute("UPDATE approvals SET reason='something else entirely' WHERE id=?", (row["id"],))
        changed = self.approvals("L013")[0]
        self.assertNotEqual(changed["token"], approval_token.expected_for(self.conn, changed))

    def test_short_form_is_grouped_and_never_a_long_digit_run(self):
        self.assertRegex(approval_token.short("1234567890123456" + "a" * 48), r"^AT-\d{4}-\d{4}-\d{4}-\d{4}$")
        self.assertNotRegex(approval_token.short("1234567890123456" + "a" * 48), r"\d{10}")
        self.assertIn("recorded before tokens existed", approval_token.short(None))

    def test_the_audit_entry_carries_the_token_and_the_limit_as_text(self):
        self.prepare("L001")
        self.decide("L001", APPROVER1)
        entry = next(r for r in audit.recent(self.conn, 10) if r["action"] == "workflow.approve_stage1")
        token = self.approvals("L001")[0]["token"]
        self.assertIn(token, entry["details"])
        self.assertIn("Rp 2,000,000,000", entry["details"])
        self.assertIsNone(re.search(r"(?<![0-9a-f])\d{10,}(?![0-9a-f])", entry["details"].replace(token, "")))


class SegregationOfDutiesTests(WorkflowCase):
    def test_roles_without_the_permission_are_refused_and_audited(self):
        checks.run_checks(self.conn, "L001", *ANALYST)
        attempts = [
            lambda: workflow.submit_for_approval(self.conn, "L001", *APPROVER1),
            lambda: workflow.decide(self.conn, "L001", "approve", REASON, *ANALYST),
            lambda: workflow.decide(self.conn, "L001", "approve", REASON, *SUPERVISOR),
            lambda: workflow.decide(self.conn, "L001", "approve", REASON, *COMPLIANCE),
            lambda: workflow.record_review(self.conn, "L001", "compliance_review", "cleared", REASON, *ANALYST),
            lambda: workflow.record_review(self.conn, "L001", "compliance_review", "cleared", REASON, *APPROVER1),
            lambda: workflow.release_funds(self.conn, "L001", *COMPLIANCE),
            lambda: workflow.reopen(self.conn, "L001", REASON, *APPROVER1),
        ]
        for attempt in attempts:
            with self.assertRaises(PermissionError):
                attempt()
            self.assertTrue(audit.recent(self.conn, 1)[0]["action"].endswith(".denied"))
        self.assertEqual(self.status("L001"), "analyzed")

    def test_someone_who_prepared_the_case_cannot_approve_it(self):
        self.prepare("L001")
        with self.assertRaisesRegex(WorkflowError, "Segregation of duties"):
            self.decide("L001", ("analyst1", "approver"))  # same person, even with an approver role
        self.assertEqual(self.status("L001"), "awaiting_approval")

    def test_someone_who_prepared_the_case_cannot_review_it(self):
        checks.run_checks(self.conn, "L022", "pat", "loan_analyst")
        workflow.submit_for_approval(self.conn, "L022", "pat", "loan_analyst")
        with self.assertRaisesRegex(WorkflowError, "Segregation of duties"):
            workflow.record_review(self.conn, "L022", "compliance_review", "cleared", REASON, "pat", "compliance_officer")

    def test_releaser_must_not_be_an_approver(self):
        self.prepare("L001")
        self.decide("L001", APPROVER1)
        with self.assertRaisesRegex(WorkflowError, "Segregation of duties"):
            workflow.release_funds(self.conn, "L001", "approver1", "supervisor")
        with self.assertRaisesRegex(WorkflowError, "only approved|Only approved"):
            workflow.release_funds(self.conn, "L002", *SUPERVISOR)


class ReviewGateTests(WorkflowCase):
    def test_flagged_case_waits_for_the_compliance_review(self):
        self.assertEqual(self.prepare("L022"), "in_review")
        with self.assertRaisesRegex(WorkflowError, "not waiting for a decision"):
            self.decide("L022", APPROVER1)
        self.assertEqual(workflow.queue_for(self.conn, "compliance_officer", "compliance1"), ["L022"])
        self.assertEqual(workflow.queue_for(self.conn, "approver", "approver1"), [])
        self.review_all("L022")
        self.assertEqual(self.status("L022"), "awaiting_approval")
        self.assertEqual(workflow.queue_for(self.conn, "approver", "approver1"), ["L022"])

    def test_case_with_aml_and_document_flags_needs_both_reviews(self):
        self.assertEqual(self.prepare("L024"), "in_review")
        workflow.record_review(self.conn, "L024", "compliance_review", "cleared", REASON, *COMPLIANCE)
        self.assertEqual(self.status("L024"), "in_review")
        self.assertEqual(workflow.state(self.conn, "L024")["open_reviews"], ["document_verification"])
        workflow.record_review(self.conn, "L024", "document_verification", "cleared", REASON, *COMPLIANCE)
        self.assertEqual(self.status("L024"), "awaiting_approval")

    def test_review_needs_real_notes_and_cannot_be_repeated_or_unneeded(self):
        self.prepare("L022")
        with self.assertRaisesRegex(WorkflowError, "notes"):
            workflow.record_review(self.conn, "L022", "compliance_review", "cleared", "ok", *COMPLIANCE)
        with self.assertRaisesRegex(WorkflowError, "not required"):
            workflow.record_review(self.conn, "L022", "document_verification", "cleared", REASON, *COMPLIANCE)
        self.review_all("L022")
        with self.assertRaisesRegex(WorkflowError, "No review is open"):
            workflow.record_review(self.conn, "L022", "compliance_review", "cleared", REASON, *COMPLIANCE)

    def test_not_cleared_case_can_be_rejected_but_not_approved(self):
        self.prepare("L022")
        self.review_all("L022", "not_cleared")
        self.assertTrue(workflow.state(self.conn, "L022")["blocked_by_review"])
        with self.assertRaisesRegex(WorkflowError, "did not clear"):
            self.decide("L022", APPROVER1)
        self.assertEqual(self.decide("L022", APPROVER1, "reject"), "rejected")

    def test_reasons_are_required_for_rejections_and_flagged_approvals(self):
        self.prepare("L013")  # DSR flag only, no escalation
        with self.assertRaisesRegex(WorkflowError, "written reason"):
            self.decide("L013", APPROVER1, "approve", "")
        with self.assertRaisesRegex(WorkflowError, "written reason"):
            self.decide("L013", APPROVER1, "reject", "no")
        self.assertEqual(self.decide("L013", APPROVER1, "approve", REASON), "approved")


class StaleStateTests(WorkflowCase):
    def test_rerunning_checks_resets_the_case_and_its_reviews(self):
        self.prepare("L022")
        self.review_all("L022")
        checks.run_checks(self.conn, "L022", *ANALYST)
        self.assertEqual(self.status("L022"), "analyzed")
        self.assertEqual(workflow.submit_for_approval(self.conn, "L022", *ANALYST), "in_review")
        self.assertEqual(workflow.state(self.conn, "L022")["open_reviews"], ["compliance_review"])

    def test_checks_and_extraction_are_locked_after_decisions(self):
        self.prepare("L001")
        self.decide("L001", APPROVER1)
        with self.assertRaises(WorkflowError):
            checks.run_checks(self.conn, "L001", *ANALYST)
        with self.assertRaises(WorkflowError):
            extract_documents(self.conn, MockProvider(), "L001", *ANALYST)

    def test_extraction_is_locked_once_submitted(self):
        self.prepare("L001")
        with self.assertRaisesRegex(WorkflowError, "no longer be changed"):
            extract_documents(self.conn, MockProvider(), "L001", *ANALYST)

    def test_submitting_twice_or_before_checks_is_refused(self):
        with self.assertRaises(WorkflowError):
            workflow.submit_for_approval(self.conn, "L001", *ANALYST)
        self.prepare("L001")
        with self.assertRaises(WorkflowError):
            workflow.submit_for_approval(self.conn, "L001", *ANALYST)

    def test_reopened_application_needs_fresh_checks_and_fresh_approvals(self):
        self.prepare("L001")
        self.decide("L001", APPROVER1, "reject", REASON)
        with self.assertRaisesRegex(WorkflowError, "written reason"):
            workflow.reopen(self.conn, "L001", "no", *SUPERVISOR)
        self.assertEqual(workflow.reopen(self.conn, "L001", REASON, *SUPERVISOR), "analyzed")
        with self.assertRaisesRegex(WorkflowError, "run the rule checks again"):
            workflow.submit_for_approval(self.conn, "L001", *ANALYST)
        self.prepare("L001")
        self.assertEqual(self.decide("L001", APPROVER1), "approved")
        self.assertEqual(len(workflow.state(self.conn, "L001")["approvals"]), 2)  # both runs kept

    def test_only_rejected_applications_can_be_reopened(self):
        with self.assertRaises(WorkflowError):
            workflow.reopen(self.conn, "L001", REASON, *SUPERVISOR)


class IntegrityTests(WorkflowCase):
    def test_a_failure_midway_leaves_no_partial_state(self):
        self.prepare("L001")
        with mock.patch("core.workflow.audit.append", side_effect=RuntimeError("disk full")):
            with self.assertRaises(RuntimeError):
                self.decide("L001", APPROVER1)
        self.assertEqual(self.status("L001"), "awaiting_approval")
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM approvals").fetchone()[0], 0)
        self.assertFalse(self.conn.in_transaction)
        self.assertEqual(self.decide("L001", APPROVER1), "approved")  # and it still works afterwards

    def test_workflow_tables_are_append_only(self):
        self.prepare("L001")
        self.decide("L001", APPROVER1)
        workflow.release_funds(self.conn, "L001", *SUPERVISOR)
        for table in ("approvals", "workflow_events", "disbursements"):
            with self.assertRaises(sqlite3.IntegrityError):
                self.conn.execute(f"UPDATE {table} SET id=id")
            with self.assertRaises(sqlite3.IntegrityError):
                self.conn.execute(f"DELETE FROM {table}")

    def test_every_seeded_application_has_a_registered_event(self):
        n = self.conn.execute("SELECT COUNT(*) FROM workflow_events WHERE event='registered'").fetchone()[0]
        self.assertEqual(n, 27)

    def test_one_approval_per_stage_per_run_is_enforced_by_the_database(self):
        self.prepare("L001")
        self.decide("L001", APPROVER1)
        run_id = workflow.latest_run(self.conn, "L001")[0]
        with self.assertRaises(sqlite3.IntegrityError):
            self.conn.execute("INSERT INTO approvals (application_id, check_run_id, stage, decision, approver,"
                              " created_at) VALUES ('L001', ?, 1, 'approve', 'x', 'now')", (run_id,))


class QueueTests(WorkflowCase):
    def test_queues_follow_the_role(self):
        self.assertEqual(len(workflow.queue_for(self.conn, "loan_analyst", "analyst1")), 27)
        self.assertEqual(workflow.queue_for(self.conn, "supervisor", "supervisor1"), [])
        self.prepare("L001")
        self.assertEqual(workflow.queue_for(self.conn, "approver", "approver1"), ["L001"])
        self.assertEqual(workflow.queue_for(self.conn, "approver", "analyst1"), [])  # prepared it
        self.decide("L001", APPROVER1)
        self.assertEqual(workflow.queue_for(self.conn, "supervisor", "supervisor1"), ["L001"])

    def test_second_approver_queue_excludes_the_first_approver(self):
        self.prepare("L004")
        self.decide("L004", APPROVER1)
        self.assertEqual(workflow.queue_for(self.conn, "approver", "approver1"), [])
        self.assertEqual(workflow.queue_for(self.conn, "approver", "approver2"), ["L004"])


class IntakeTests(WorkflowCase):
    def docs_of(self, loan_id):
        return {r["doc_type"]: r["raw_text"] for r in self.conn.execute(
            "SELECT doc_type, raw_text FROM documents WHERE application_id=?", (loan_id,))}

    def create(self, **over):
        args = dict(applicant_id="A003", product="personal", amount=50_000_000, tenor_months=24,
                    purpose="Education fees", collateral_type=None, collateral_value=None,
                    doc_texts=self.docs_of("L003"), actor="analyst1", role="loan_analyst")
        args.update(over)
        return intake.create_application(self.conn, **args)

    def test_new_application_needs_extraction_before_the_rules_can_run(self):
        loan_id = self.create()
        self.assertEqual((loan_id, self.status(loan_id)), ("L028", "submitted"))
        result = checks.run_checks(self.conn, loan_id, *ANALYST)
        self.assertFalse(result.valid)
        self.assertTrue(any("not extracted" in i for i in result.issues))
        with self.assertRaisesRegex(WorkflowError, "input problems"):
            workflow.submit_for_approval(self.conn, loan_id, *ANALYST)

        outcomes = extract_documents(self.conn, MockProvider(), loan_id, *ANALYST)
        self.assertTrue(all(o.status == "ok" for o in outcomes), outcomes)
        result = checks.run_checks(self.conn, loan_id, *ANALYST)
        self.assertTrue(result.valid, result.issues)
        self.assertEqual(workflow.submit_for_approval(self.conn, loan_id, *ANALYST), "awaiting_approval")
        self.assertChainValid()

    def test_entry_validation_rejects_bad_requests(self):
        bad = [dict(amount=0), dict(amount=999_000_000), dict(tenor_months=500), dict(purpose="x"),
               dict(product="mortgage"), dict(product="boat"), dict(applicant_id="A999"),
               dict(doc_texts={"passport": "x"}), dict(doc_texts={"payslip": "x" * 6000})]
        for over in bad:
            with self.assertRaises(intake.IntakeError, msg=over):
                self.create(**over)
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM applications").fetchone()[0], 27)

    def test_only_analysts_may_create_applications(self):
        with self.assertRaises(PermissionError):
            self.create(actor="approver1", role="approver")
        self.assertEqual(audit.recent(self.conn, 1)[0]["action"], "application.create.denied")

    def test_creation_is_audited_without_document_text(self):
        loan_id = self.create()
        last = audit.recent(self.conn, 1)[0]
        self.assertEqual((last["action"], last["entity_id"]), ("application.created", loan_id))
        self.assertNotRegex(last["details"], r"\d{10,}")

    def test_a_large_loan_does_not_put_a_long_digit_run_in_the_audit_log(self):
        from core import reconciliation
        for amount in (1_000_000_000, 1_500_000_000, 2_000_000_000):
            loan_id = self.create(product="mortgage", amount=amount, tenor_months=180, purpose="Home purchase",
                                  collateral_type="property", collateral_value=3_000_000_000,
                                  doc_texts=self.docs_of("L003"))
            entry = next(r for r in audit.recent(self.conn, 5)
                         if r["action"] == "application.created" and r["entity_id"] == loan_id)
            self.assertIn(f"Rp {amount:,}", entry["details"])
            self.assertNotRegex(entry["details"], r"\d{10,}")
        rec11 = next(c for c in reconciliation.run_all(self.conn, "supervisor1", "supervisor") if c.id == "REC-11")
        self.assertTrue(rec11.passed, rec11.items)
        self.assertChainValid()

    def test_unsecured_loan_ignores_stray_collateral_document(self):
        docs = self.docs_of("L003")  # a mortgage customer's pack, including a collateral certificate
        loan_id = self.create(doc_texts=docs)
        extract_documents(self.conn, MockProvider(), loan_id, *ANALYST)
        self.assertTrue(checks.run_checks(self.conn, loan_id, *ANALYST).valid)


if __name__ == "__main__":
    unittest.main()
