import importlib
import tempfile
import unittest
from pathlib import Path

from core import audit, auth, checks, controls, db, reconciliation, seed, workflow
from core.ai.providers import MockProvider
from core.ai.service import ask_policy, explain_case, extract_documents

ANALYST, APPROVER1, APPROVER2 = ("analyst1", "loan_analyst"), ("approver1", "approver"), ("approver2", "approver")
COMPLIANCE, SUPERVISOR = ("compliance1", "compliance_officer"), ("supervisor1", "supervisor")
WHY = "Documented rationale for this decision."


def submit(conn, loan_id):
    checks.run_checks(conn, loan_id, *ANALYST)
    return workflow.submit_for_approval(conn, loan_id, *ANALYST)


def build_world(conn):
    """A database with applications in many different states, all reached through the real workflow."""
    # L001: clean, fully disbursed
    submit(conn, "L001")
    workflow.decide(conn, "L001", "approve", "", *APPROVER1)
    workflow.release_funds(conn, "L001", *SUPERVISOR)
    # L004: Rp 750 juta, dual approval, disbursed
    submit(conn, "L004")
    workflow.decide(conn, "L004", "approve", "", *APPROVER1)
    workflow.decide(conn, "L004", "approve", "", *APPROVER2)
    workflow.release_funds(conn, "L004", *SUPERVISOR)
    # L022: AML case cleared by compliance, approved, waiting for release
    submit(conn, "L022")
    workflow.record_review(conn, "L022", "compliance_review", "cleared", "Deposits explained by sales ledger.", *COMPLIANCE)
    workflow.decide(conn, "L022", "approve", WHY, *APPROVER1)
    # L013: flagged credit case, approved with a reason
    submit(conn, "L013")
    workflow.decide(conn, "L013", "approve", WHY, *APPROVER2)
    # L014: rejected
    submit(conn, "L014")
    workflow.decide(conn, "L014", "reject", WHY, *APPROVER1)
    # L024: not cleared, rejected, then reopened by the supervisor
    submit(conn, "L024")
    for t in ("compliance_review", "document_verification"):
        workflow.record_review(conn, "L024", t, "not_cleared", "Income evidence does not hold up.", *COMPLIANCE)
    workflow.decide(conn, "L024", "reject", WHY, *APPROVER1)
    workflow.reopen(conn, "L024", WHY, *SUPERVISOR)
    # L002: awaiting first approval; L003: checks done only
    submit(conn, "L002")
    checks.run_checks(conn, "L003", *ANALYST)
    # L005: through AI extraction, then checks, awaiting approval
    extract_documents(conn, MockProvider(), "L005", *ANALYST)
    submit(conn, "L005")
    # AI activity for monitoring
    explain_case(conn, MockProvider(), "L002", *ANALYST)
    ask_policy(conn, MockProvider(), "When is a second approver needed?", *ANALYST)
    ask_policy(conn, MockProvider(), "Does religion matter?", *ANALYST)


class FreshDb(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.conn = db.connect(Path(self._tmp.name) / "rec.db")
        db.init_schema(self.conn)
        auth.seed_demo_users(self.conn)  # approvers need a recorded approval limit
        seed.seed_synthetic_data(self.conn)

    def tearDown(self):
        self.conn.close()
        self._tmp.cleanup()

    def failed(self):
        return {c.id for c in reconciliation.run_all(self.conn, *SUPERVISOR) if not c.passed}


class ReconciliationTests(FreshDb):
    def test_untouched_seed_data_reconciles(self):
        self.assertEqual(self.failed(), set())

    def test_database_after_realistic_activity_reconciles(self):
        build_world(self.conn)
        results = reconciliation.run_all(self.conn, *SUPERVISOR)
        self.assertEqual([c.id for c in results], reconciliation.CHECK_IDS)
        self.assertEqual([(c.id, c.items) for c in results if not c.passed], [])

    def test_totals_tie_out(self):
        build_world(self.conn)
        t = reconciliation.totals(self.conn)
        self.assertEqual(t["disbursed_amount"], 30_000_000 + 750_000_000)
        self.assertEqual(t["disbursed_count"], 2)
        self.assertEqual(t["awaiting_release_amount"], 100_000_000 + 60_000_000)  # L022 and L013 approved, not released
        self.assertEqual(t["approved_amount"], t["disbursed_amount"] + t["awaiting_release_amount"])
        self.assertEqual(t["second_approver_cases"], 2)  # L004 and L025
        self.assertEqual(sum(n for n, _ in t["by_status"].values()), 27)

    def test_running_the_reconciliation_is_audited_and_permissioned(self):
        reconciliation.run_all(self.conn, *COMPLIANCE)
        last = audit.recent(self.conn, 1)[0]
        self.assertEqual((last["action"], last["actor"]), ("reconciliation.run", "compliance1"))
        for who in (ANALYST, APPROVER1):
            with self.assertRaises(PermissionError):
                reconciliation.run_all(self.conn, *who)
        self.assertEqual(audit.recent(self.conn, 1)[0]["action"], "reconciliation.denied")
        self.assertEqual(audit.verify_chain(self.conn), (True, None))

    def test_monitoring_reports_ai_behaviour_and_blocked_attempts(self):
        build_world(self.conn)
        with self.assertRaises(PermissionError):
            workflow.decide(self.conn, "L002", "approve", WHY, *ANALYST)
        m = reconciliation.monitoring(self.conn)
        self.assertEqual(m["explanations"], 1)
        self.assertEqual(m["explanation_fallbacks"], 0)
        self.assertEqual(m["policy_answers"], {"answered": 1, "refused": 1})
        self.assertEqual(m["extractions"], {"ok": 5})  # L005 is a mortgage: five documents
        self.assertEqual(m["denied_actions"], {"workflow.decide.denied": 1})


class FaultDetectionTests(FreshDb):
    """Each test damages the database the way a bug or a direct edit could, and expects the right alarm."""

    def setUp(self):
        super().setUp()
        build_world(self.conn)
        self.assertEqual(self.failed(), set())  # baseline is clean

    def drop(self, *triggers):
        for t in triggers:
            self.conn.execute(f"DROP TRIGGER {t}")

    def test_status_changed_without_history(self):
        self.conn.execute("UPDATE applications SET status='approved' WHERE id='L002'")
        self.assertTrue({"REC-01", "REC-04"} <= self.failed())

    def test_disbursed_amount_altered(self):
        self.drop("disbursements_no_update")
        self.conn.execute("UPDATE disbursements SET amount = amount + 1 WHERE application_id='L001'")
        self.assertIn("REC-08", self.failed())

    def test_disbursement_without_status_or_status_without_disbursement(self):
        self.drop("disbursements_no_delete")
        self.conn.execute("DELETE FROM disbursements WHERE application_id='L001'")
        self.assertIn("REC-08", self.failed())

    def test_second_approval_missing(self):
        self.drop("approvals_no_delete")
        self.conn.execute("DELETE FROM approvals WHERE application_id='L004' AND stage=2")
        self.assertIn("REC-04", self.failed())

    def test_one_person_gave_both_approvals(self):
        self.drop("approvals_no_update")
        self.conn.execute("UPDATE approvals SET approver='approver1' WHERE application_id='L004' AND stage=2")
        self.assertIn("REC-05", self.failed())

    def test_preparer_recorded_as_approver(self):
        self.drop("approvals_no_update")
        self.conn.execute("UPDATE approvals SET approver='analyst1' WHERE application_id='L001'")
        self.assertIn("REC-06", self.failed())

    def test_releaser_who_also_approved(self):
        self.drop("disbursements_no_update")
        self.conn.execute("UPDATE disbursements SET released_by='approver1' WHERE application_id='L001'")
        self.assertIn("REC-06", self.failed())

    def test_audit_entry_edited(self):
        self.drop("audit_log_no_update")
        self.conn.execute("UPDATE audit_log SET actor='mallory' WHERE id=3")
        self.assertIn("REC-02", self.failed())

    def test_workflow_step_without_audit_entry(self):
        self.conn.execute(
            "INSERT INTO workflow_events (application_id, event, actor, role, from_status, to_status, created_at)"
            " VALUES ('L003','checks_run','analyst1','loan_analyst','analyzed','analyzed','now')")
        self.assertEqual(self.failed(), {"REC-03"})

    def test_identifier_leaked_into_the_audit_log(self):
        audit.append(self.conn, "analyst1", "loan_analyst", "test.leak", details={"note": "9900182001810018"})
        self.assertEqual(self.failed(), {"REC-11"})

    def rec14(self):
        return next(c for c in reconciliation.run_all(self.conn, *SUPERVISOR) if c.id == "REC-14")

    def test_voucher_removed_from_a_release(self):
        self.drop("disbursements_no_update")
        self.conn.execute("UPDATE disbursements SET voucher_no=NULL WHERE application_id='L001'")
        result = self.rec14()
        self.assertFalse(result.passed)
        self.assertTrue(any("L001" in i and "missing or out of sequence" in i for i in result.items), result.items)

    def test_voucher_number_gap_after_a_deleted_release(self):
        self.drop("disbursements_no_delete")
        self.conn.execute("DELETE FROM disbursements WHERE application_id='L001'")  # DV-000001 disappears
        result = self.rec14()
        self.assertFalse(result.passed)
        self.assertTrue(any("DV-000001" in i and "missing from the sequence" in i for i in result.items), result.items)

    def test_release_to_an_account_that_is_not_the_borrowers(self):
        self.drop("disbursements_no_update")
        self.conn.execute("UPDATE disbursements SET account_no='999000000042' WHERE application_id='L001'")
        result = self.rec14()
        self.assertFalse(result.passed)
        self.assertTrue(any("not the borrower's account on file" in i for i in result.items), result.items)

    def test_borrower_account_changed_after_the_release(self):
        self.conn.execute("UPDATE applicants SET account_no='999000000042' WHERE id='A004'")
        result = self.rec14()
        self.assertFalse(result.passed)
        self.assertTrue(all(i.startswith("L004") for i in result.items), result.items)

    def test_release_without_a_recorded_account(self):
        self.drop("disbursements_no_update")
        self.conn.execute("UPDATE disbursements SET account_no=NULL WHERE application_id='L004'")
        self.assertTrue(any("no borrower account recorded" in i for i in self.rec14().items))

    def test_statement_edited_after_the_release(self):
        self.conn.execute("UPDATE documents SET fields=json_set(fields, '$.account_no', '999000000042')"
                          " WHERE application_id='L001' AND doc_type='bank_statement'")
        self.assertTrue(any("bank statement does not show the account" in i for i in self.rec14().items))

    def test_approval_reason_changed_after_the_decision(self):
        self.drop("approvals_no_update")
        self.conn.execute("UPDATE approvals SET reason='edited later, long enough' WHERE application_id='L013'")
        self.assertIn("REC-13", self.failed())

    def test_approval_token_removed(self):
        self.drop("approvals_no_update")
        self.conn.execute("UPDATE approvals SET token=NULL WHERE application_id='L001'")
        result = next(c for c in reconciliation.run_all(self.conn, *SUPERVISOR) if c.id == "REC-13")
        self.assertFalse(result.passed)
        self.assertTrue(any("L001" in item and "no approval token" in item for item in result.items), result.items)

    def test_loan_amount_changed_after_approval(self):
        self.conn.execute("UPDATE applications SET amount = amount + 1000000 WHERE id='L004'")
        result = next(c for c in reconciliation.run_all(self.conn, *SUPERVISOR) if c.id == "REC-13")
        self.assertFalse(result.passed)
        self.assertTrue(all(item.startswith("L004") for item in result.items), result.items)

    def test_approval_above_the_approvers_recorded_limit(self):
        self.drop("approvals_no_update")
        self.conn.execute("UPDATE approvals SET approver_limit=1000 WHERE application_id='L001'")
        result = next(c for c in reconciliation.run_all(self.conn, *SUPERVISOR) if c.id == "REC-13")
        self.assertFalse(result.passed)
        self.assertTrue(any("above the approver's recorded limit" in item for item in result.items), result.items)

    def test_rule_results_stay_reproducible_when_the_earlier_pledge_is_rejected_later(self):
        from core.cases import load_case
        from core.rules.engine import evaluate
        submit(self.conn, "L026")  # flagged as a duplicate of L005
        submit(self.conn, "L005")
        workflow.decide(self.conn, "L005", "reject", WHY, *APPROVER1)  # the pledge is released
        self.assertNotIn("DOC_COLLATERAL_DUPLICATE", evaluate(load_case(self.conn, "L026")).flag_codes)
        self.assertNotIn("REC-09", self.failed())

    def test_data_changed_after_the_rules_ran(self):
        self.conn.execute("UPDATE applicants SET declared_monthly_income = 1000000 WHERE id='A002'")  # L002's customer
        self.assertIn("REC-09", self.failed())

    def test_hash_values_made_of_digits_are_not_mistaken_for_identifiers(self):
        audit.append(self.conn, "analyst1", "loan_analyst", "test.hash",
                     details={"prompt_sha256": "1234567890" * 6 + "1234"})
        self.assertEqual(self.failed(), set())

    def test_protected_column_added(self):
        self.conn.execute("ALTER TABLE applicants ADD COLUMN religion TEXT")
        self.assertEqual(self.failed(), {"REC-12"})

    def test_marital_status_column_added(self):
        self.conn.execute("ALTER TABLE applicants ADD COLUMN marital_status TEXT")
        self.assertEqual(self.failed(), {"REC-12"})

    def test_stored_application_outside_the_limits(self):
        self.conn.execute("UPDATE applications SET amount = 999000000000 WHERE id='L006'")
        self.assertIn("REC-10", self.failed())

    def test_required_review_removed(self):
        self.drop("reviews_no_delete")
        self.conn.execute("DELETE FROM reviews WHERE application_id='L022'")
        self.assertIn("REC-07", self.failed())

    def test_offending_records_are_named(self):
        self.conn.execute("UPDATE applications SET status='approved' WHERE id='L002'")
        results = {c.id: c for c in reconciliation.run_all(self.conn, *SUPERVISOR)}
        self.assertTrue(any("L002" in item for item in results["REC-01"].items))


class QuarantineCheckTests(FreshDb):
    """REC-15: documents held back from the AI are audited, never used afterwards, and flagged for a human."""

    def rec15(self):
        return next(c for c in reconciliation.run_all(self.conn, *SUPERVISOR) if c.id == "REC-15")

    def quarantine_and_submit(self):
        extract_documents(self.conn, MockProvider(), "L027", *ANALYST)
        checks.run_checks(self.conn, "L027", *ANALYST)
        return workflow.submit_for_approval(self.conn, "L027", *ANALYST)

    def insert_row(self, loan="L001", doc_type="payslip"):
        self.conn.execute(
            "INSERT INTO document_quarantine (application_id, doc_type, patterns, text_sha256, scanner, quarantined_by,"
            " quarantined_at) VALUES (?,?,?,?,?,?,?)",
            (loan, doc_type, '["role_change"]', "0" * 64, "injection-1.0", "analyst1", "2026-10-15T00:00:00+00:00"))

    def test_there_are_fifteen_checks_and_a_database_with_nothing_quarantined_passes(self):
        results = reconciliation.run_all(self.conn, *SUPERVISOR)
        self.assertEqual(len(results), 15)
        self.assertEqual(reconciliation.CHECK_IDS[-1], "REC-15")
        self.assertEqual(self.failed(), set())

    def test_a_real_quarantine_through_the_whole_workflow_keeps_every_check_green(self):
        self.assertEqual(self.quarantine_and_submit(), "in_review")
        result = self.rec15()
        self.assertTrue(result.passed, result.items)
        self.assertEqual(self.failed(), set())

    def test_a_quarantine_record_without_an_audit_entry_is_reported(self):
        self.insert_row()
        result = self.rec15()
        self.assertFalse(result.passed)
        self.assertTrue(any("L001 payslip: quarantined but not audited" in i for i in result.items), result.items)
        self.assertEqual(self.failed(), {"REC-15"})

    def test_an_audit_entry_without_a_quarantine_record_is_reported(self):
        audit.append(self.conn, "analyst1", "loan_analyst", "ai.injection_blocked", "application", "L001",
                     {"doc_type": "payslip"})
        result = self.rec15()
        self.assertFalse(result.passed)
        self.assertTrue(any("audited as quarantined but no quarantine record" in i for i in result.items), result.items)

    def test_fields_accepted_from_a_document_after_it_was_quarantined_are_reported(self):
        extract_documents(self.conn, MockProvider(), "L027", *ANALYST)
        self.conn.execute("INSERT INTO extractions (application_id, doc_type, provider, status, fields, problems,"
                          " created_by, created_at) VALUES ('L027','payslip','mock','ok','{}','[]','analyst1',"
                          " '2999-01-01T00:00:00+00:00')")
        result = self.rec15()
        self.assertFalse(result.passed)
        self.assertTrue(any("L027 payslip: fields were accepted after the document was quarantined" in i
                            for i in result.items), result.items)

    def test_an_earlier_accepted_extraction_does_not_count_against_a_later_quarantine(self):
        self.conn.execute("INSERT INTO extractions (application_id, doc_type, provider, status, fields, problems,"
                          " created_by, created_at) VALUES ('L027','payslip','mock','ok','{}','[]','analyst1',"
                          " '2000-01-01T00:00:00+00:00')")
        extract_documents(self.conn, MockProvider(), "L027", *ANALYST)
        self.assertTrue(self.rec15().passed)

    def test_a_submitted_case_whose_stored_result_lost_the_flag_is_reported(self):
        self.quarantine_and_submit()
        self.drop("check_runs_no_update")
        self.conn.execute("UPDATE check_runs SET result = json_set(result, '$.flags', json('[]'))"
                          " WHERE application_id='L027'")
        result = self.rec15()
        self.assertFalse(result.passed)
        self.assertTrue(any("L027: a document is quarantined but the stored rule result has no "
                            "DOC_INJECTION_SUSPECTED flag" in i for i in result.items), result.items)

    def drop(self, *triggers):
        for t in triggers:
            self.conn.execute(f"DROP TRIGGER {t}")

    def test_a_case_not_submitted_yet_is_not_blamed(self):
        extract_documents(self.conn, MockProvider(), "L027", *ANALYST)
        checks.run_checks(self.conn, "L027", *ANALYST)  # analyzed, not submitted
        self.assertTrue(self.rec15().passed)


class ControlCatalogueTests(unittest.TestCase):
    def test_ids_are_unique(self):
        ids = [c.id for c in controls.CONTROLS]
        self.assertEqual(len(ids), len(set(ids)))

    def test_every_referenced_test_class_exists(self):
        for c in controls.CONTROLS:
            for ref in c.tests:
                module_name, class_name = ref.rsplit(".", 1)
                module = importlib.import_module(module_name)
                self.assertTrue(hasattr(module, class_name), f"{c.id}: {ref}")
                self.assertTrue(issubclass(getattr(module, class_name), unittest.TestCase), ref)

    def test_every_referenced_live_check_exists(self):
        for c in controls.CONTROLS:
            for check_id in c.live_checks:
                self.assertIn(check_id, reconciliation.CHECK_IDS, c.id)

    def test_every_live_check_backs_at_least_one_control(self):
        used = {i for c in controls.CONTROLS for i in c.live_checks}
        self.assertEqual(used, set(reconciliation.CHECK_IDS))

    def test_the_assignment_requirements_are_all_mapped(self):
        names = " | ".join(c.name for c in controls.CONTROLS)
        for term in ("Otorisasi Transaksi", "Pemisahan Tugas", "Supervisi", "Audit Trail", "Kontrol Akses",
                     "Verifikasi Independen", "Control environment", "Risk assessment", "Control activities",
                     "Information and communication", "Monitoring", "Operating system security",
                     "Database security", "Network reliability", "Input controls", "Processing controls",
                     "Output controls", "Hallucination", "Bias", "Sensitive data leak"):
            self.assertIn(term, names, term)

    def test_honesty_rules(self):
        for c in controls.CONTROLS:
            if c.status in (controls.PARTIAL, controls.LIMIT):
                self.assertTrue(c.limitation, f"{c.id} must say what is missing")
            if c.status == controls.IMPLEMENTED and c.id != "K-03":
                self.assertTrue(c.tests, f"{c.id} claims to be implemented but names no test")

    def test_markdown_export_has_one_row_per_control(self):
        md = controls.to_markdown()
        self.assertEqual(md.count("\n"), len(controls.CONTROLS) + 1)
        self.assertIn("C-02", md)


if __name__ == "__main__":
    unittest.main()
