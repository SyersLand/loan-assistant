import copy
import dataclasses
import sqlite3
import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path

from core import audit, checks, db, seed
from core import policy_params as P
from core.ai.providers import MockProvider
from core.ai.service import extract_documents
from core.cases import load_case, pledge_hash
from core.rules import credit, documents
from core.rules.engine import evaluate
from core.rules.types import FLAG_META

POLICY = (Path(__file__).resolve().parent.parent / "policy" / "credit_aml_policy.md").read_text(encoding="utf-8")


class RulesTestCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory()
        cls.conn = db.connect(Path(cls._tmp.name) / "rules.db")
        db.init_schema(cls.conn)
        seed.seed_synthetic_data(cls.conn)
        cls.loan_ids = [r["id"] for r in cls.conn.execute("SELECT id FROM applications ORDER BY id")]

    @classmethod
    def tearDownClass(cls):
        cls.conn.close()
        cls._tmp.cleanup()

    def case(self, loan_id="L001", **changes):
        """A deep copy of a seeded case; changes is {'applicant': {...}, 'application': {...}, 'docs': {...}, ...}."""
        c = load_case(self.conn, loan_id)
        c = dataclasses.replace(c, application=copy.deepcopy(c.application), applicant=copy.deepcopy(c.applicant),
                                docs=copy.deepcopy(c.docs), transactions=copy.deepcopy(c.transactions))
        for part, edits in changes.items():
            target = getattr(c, part)
            for k, v in edits.items():
                if part == "docs":
                    target[k].update(v)
                else:
                    target[k] = v
        return c


class SeededCaseTests(RulesTestCase):
    def test_every_loan_raises_exactly_the_expected_flags(self):
        for loan_id in self.loan_ids:
            result = evaluate(load_case(self.conn, loan_id))
            self.assertTrue(result.valid, (loan_id, result.issues))
            self.assertEqual(result.flag_codes, seed.EXPECTED_FLAGS.get(loan_id, set()), loan_id)

    def test_second_approver_only_for_above_threshold(self):
        got = {i for i in self.loan_ids if evaluate(load_case(self.conn, i)).needs_second_approver}
        self.assertEqual(got, seed.NEEDS_SECOND_APPROVER)

    def test_clean_loans_are_low_risk_with_no_escalation(self):
        for i in range(1, 13):
            r = evaluate(load_case(self.conn, f"L{i:03d}"))
            self.assertEqual((r.risk_level, r.escalations), ("low", []), r.loan_id)
            self.assertIn(r.grade, ("A", "B"), r.loan_id)

    def test_aml_flags_escalate_to_compliance_and_document_flags_to_verification(self):
        self.assertEqual(evaluate(load_case(self.conn, "L022")).escalations, ["compliance_review"])
        self.assertEqual(evaluate(load_case(self.conn, "L017")).escalations, ["document_verification"])
        self.assertEqual(evaluate(load_case(self.conn, "L024")).escalations,
                         ["compliance_review", "document_verification"])

    def test_credit_score_examples(self):
        # L013: DSR over 60% (-45) -> 55 (C); L015: 4 late (-20) and 1 default (-30) -> 50 (C)
        # L006: unsecured, DSR under 30% -> 100 (A); L003: same but LTV 64.5% (-10) -> 90 (A)
        got = {i: evaluate(load_case(self.conn, i)) for i in ("L013", "L015", "L006", "L003")}
        self.assertEqual([(r.score, r.grade) for r in got.values()],
                         [(55, "C"), (50, "C"), (100, "A"), (90, "A")])

    def test_lowest_income_dsr_is_information_only(self):
        r = evaluate(load_case(self.conn, "L016"))
        self.assertNotIn("CR_DSR_HIGH", r.flag_codes)
        self.assertGreater(r.metrics["dsr_on_lowest_income"], P.DSR_MAX)

    def test_every_flag_has_message_evidence_and_known_policy_section(self):
        for loan_id in self.loan_ids:
            for f in evaluate(load_case(self.conn, loan_id)).flags:
                self.assertTrue(f.message)
                self.assertIn(f.code, FLAG_META)
                self.assertRegex(POLICY, rf"\*\*{f.policy_ref} ")

    def test_expected_codes_are_all_in_the_catalogue_and_every_code_is_exercised(self):
        used = set().union(*seed.EXPECTED_FLAGS.values(), *seed.EXPECTED_FLAGS_AFTER_EXTRACTION.values())
        self.assertEqual(used, set(FLAG_META))


class ValidationTests(RulesTestCase):
    def issues(self, **changes):
        return evaluate(self.case(**changes)).issues

    def test_valid_case_has_no_issues(self):
        self.assertEqual(self.issues(), [])

    def test_amount_and_tenor_limits(self):
        self.assertTrue(self.issues(application={"amount": 0}))
        self.assertTrue(self.issues(application={"amount": 250_000_000}))  # personal max is 200 juta
        self.assertTrue(self.issues(application={"tenor_months": 61}))

    def test_secured_product_needs_collateral(self):
        self.assertTrue(evaluate(self.case("L002", application={"collateral_type": None})).issues)

    def test_bad_national_id_income_and_age(self):
        self.assertTrue(self.issues(applicant={"national_id": "123"}))
        self.assertTrue(self.issues(applicant={"national_id": "99" + "a" * 14}))
        self.assertTrue(self.issues(applicant={"declared_monthly_income": 0}))
        self.assertTrue(self.issues(applicant={"date_of_birth": "2015-01-01"}))
        self.assertTrue(self.issues(applicant={"date_of_birth": "1940-01-01"}))
        self.assertTrue(self.issues(applicant={"date_of_birth": "not-a-date"}))

    def test_missing_document_is_rejected_and_stops_other_rules(self):
        c = self.case()
        del c.docs["payslip"]
        r = evaluate(c)
        self.assertFalse(r.valid)
        self.assertTrue(any("payslip" in i for i in r.issues))
        self.assertEqual((r.flags, r.score), ([], None))

    def test_age_boundaries(self):
        self.assertEqual(self.issues(applicant={"date_of_birth": "2005-10-15"}), [])  # exactly 21
        self.assertTrue(self.issues(applicant={"date_of_birth": "2005-10-16"}))  # one day short of 21


class RuleBoundaryTests(RulesTestCase):
    def codes(self, loan="L001", **changes):
        return evaluate(self.case(loan, **changes)).flag_codes

    def test_dsr_just_over_limit_is_flagged_and_just_under_is_not(self):
        # L001 installment is about Rp 1,412,000: income 3.5 juta gives DSR 40.3%, 3.6 juta gives 39.2%
        for income, expect in ((3_500_000, True), (3_600_000, False)):
            self.assertEqual("CR_DSR_HIGH" in self.codes(applicant={"declared_monthly_income": income,
                                                                     "existing_monthly_debt": 0}), expect, income)

    def test_late_payment_limit_is_more_than_two(self):
        self.assertNotIn("CR_LATE_PAYMENTS", self.codes(applicant={"late_payments_12m": 2}))
        self.assertIn("CR_LATE_PAYMENTS", self.codes(applicant={"late_payments_12m": 3}))

    def test_income_tolerance_boundary(self):
        # declared 9,000,000: a payslip exactly 10% below is fine, 11.1% below is not
        self.assertNotIn("DOC_INCOME_MISMATCH", self.codes(docs={"payslip": {"net_income": 8_100_000}}))
        self.assertIn("DOC_INCOME_MISMATCH", self.codes(docs={"payslip": {"net_income": 8_000_000}}))

    def test_the_old_fifteen_percent_gap_is_now_a_flag(self):
        self.assertEqual(P.INCOME_TOLERANCE, 0.10)
        self.assertIn("DOC_INCOME_MISMATCH", self.codes(docs={"payslip": {"net_income": 7_650_000}}))  # 15% below

    def test_every_income_source_uses_the_same_tolerance(self):
        for doc, key in (("employment_letter", "monthly_salary"), ("bank_statement", "avg_monthly_salary_credit")):
            self.assertNotIn("DOC_INCOME_MISMATCH", self.codes(docs={doc: {key: 8_100_000}}), doc)
            self.assertIn("DOC_INCOME_MISMATCH", self.codes(docs={doc: {key: 8_000_000}}), doc)

    def test_the_flag_reports_the_tolerance_in_force(self):
        flag = next(f for f in evaluate(self.case(docs={"payslip": {"net_income": 7_000_000}})).flags
                    if f.code == "DOC_INCOME_MISMATCH")
        self.assertEqual(flag.evidence["tolerance"], 0.10)
        self.assertIn("tolerance is 10%", flag.message)

    def test_id_valid_on_application_date_is_not_expired(self):
        self.assertNotIn("DOC_ID_EXPIRED", self.codes(docs={"national_id": {"valid_until": "2026-10-15"}}))
        self.assertIn("DOC_ID_EXPIRED", self.codes(docs={"national_id": {"valid_until": "2026-10-14"}}))

    def test_payslip_age_boundary(self):
        # application 2026-10-15; period 2026-07 ends 07-31 = 76 days (ok); 2026-06 ends 06-30 = 107 days (stale)
        self.assertNotIn("DOC_STALE", self.codes(docs={"payslip": {"period": "2026-07"}}))
        self.assertIn("DOC_STALE", self.codes(docs={"payslip": {"period": "2026-06"}}))

    def test_statement_age_boundary(self):
        self.assertNotIn("DOC_STALE", self.codes(docs={"bank_statement": {"period_end": "2026-09-15"}}))  # 30 days
        self.assertIn("DOC_STALE", self.codes(docs={"bank_statement": {"period_end": "2026-09-14"}}))  # 31 days

    def test_collateral_value_tolerance(self):
        # L002 claims 230 juta: 20% below = 184 juta is accepted, 183 juta is not
        self.assertNotIn("DOC_COLLATERAL_VALUE", self.codes("L002", docs={"collateral_cert": {"appraised_value": 184_000_000}}))
        self.assertIn("DOC_COLLATERAL_VALUE", self.codes("L002", docs={"collateral_cert": {"appraised_value": 183_000_000}}))

    def test_cash_threshold_is_inclusive_and_structuring_needs_three(self):
        c = self.case("L010")
        for t in c.transactions:
            if t["type"] == "cash_deposit":
                t["amount"] = P.CASH_REPORT_THRESHOLD
        self.assertIn("AML_CASH_REPORTABLE", evaluate(c).flag_codes)

    def test_structuring_needs_three_deposits(self):
        def with_days_removed(*days):
            c = self.case("L022")
            c.transactions[:] = [t for t in c.transactions
                                 if not (t["type"] == "cash_deposit" and t["date"].day in days)]
            return evaluate(c).flag_codes
        self.assertIn("AML_STRUCTURING", with_days_removed(10))  # 3 of 4 left
        self.assertNotIn("AML_STRUCTURING", with_days_removed(9, 10))  # 2 left

    def test_structuring_deposits_spread_over_more_than_a_week_do_not_count(self):
        c = self.case("L022")
        shift = [8, 16, 24]
        deposits = [t for t in c.transactions if t["type"] == "cash_deposit"]
        for t, days in zip(deposits, [0] + shift):
            t["date"] = date(2026, 8, 1) + timedelta(days=days)
        self.assertNotIn("AML_STRUCTURING", evaluate(c).flag_codes)


class DuplicatePledgeTests(RulesTestCase):
    """DOC-8: the same collateral certificate on an earlier, active application."""

    def flags(self, loan="L026", **changes):
        return {f.code: f for f in evaluate(self.case(loan, **changes)).flags}

    def test_later_application_with_the_same_certificate_is_flagged_and_names_the_earlier_one(self):
        flag = self.flags()["DOC_COLLATERAL_DUPLICATE"]
        self.assertEqual(flag.evidence["earlier_applications"], ["L005"])
        self.assertEqual((flag.category, flag.severity, flag.policy_ref), ("document", "high", "DOC-8"))
        self.assertEqual(evaluate(self.case("L026")).escalations, ["document_verification"])

    def test_the_first_application_keeps_the_pledge(self):
        self.assertNotIn("DOC_COLLATERAL_DUPLICATE", self.flags("L005"))

    def test_evidence_carries_a_hash_prefix_and_never_the_certificate_number(self):
        flag = self.flags()["DOC_COLLATERAL_DUPLICATE"]
        self.assertEqual(flag.evidence["pledge_sha256"], pledge_hash("CERT-0005")[:16])
        self.assertNotIn("CERT", repr(flag.to_dict()))

    def test_hash_ignores_case_spaces_and_punctuation_but_not_digits(self):
        import hashlib
        self.assertEqual(pledge_hash("CERT-0005"), hashlib.sha256(b"CERT0005").hexdigest())
        self.assertEqual(pledge_hash("cert 0005"), pledge_hash(" Cert.0005 "))
        self.assertNotEqual(pledge_hash("CERT-0005"), pledge_hash("CERT-0006"))
        self.assertIsNone(pledge_hash(""))
        self.assertIsNone(pledge_hash(None))

    def test_formatting_changes_do_not_hide_the_duplicate(self):
        self.assertIn("DOC_COLLATERAL_DUPLICATE", self.flags(docs={"collateral_cert": {"certificate_no": "cert 0005"}}))

    def test_a_different_certificate_is_not_flagged(self):
        self.assertNotIn("DOC_COLLATERAL_DUPLICATE",
                         self.flags(docs={"collateral_cert": {"certificate_no": "CERT-9999"}}))

    def test_nothing_is_flagged_when_there_are_no_earlier_pledges(self):
        case = dataclasses.replace(self.case("L026"), other_pledges={})
        self.assertNotIn("DOC_COLLATERAL_DUPLICATE", evaluate(case).flag_codes)

    def test_unsecured_loans_ignore_the_check(self):
        self.assertNotIn("DOC_COLLATERAL_DUPLICATE", self.flags("L001"))


class DuplicatePledgeStatusTests(unittest.TestCase):
    """Rejected applications give the pledge back; each test changes data, so each gets its own database."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.conn = db.connect(Path(self._tmp.name) / "dup.db")
        db.init_schema(self.conn)
        seed.seed_synthetic_data(self.conn)

    def tearDown(self):
        self.conn.close()
        self._tmp.cleanup()

    def flagged(self, loan="L026"):
        return "DOC_COLLATERAL_DUPLICATE" in evaluate(load_case(self.conn, loan)).flag_codes

    def test_a_rejected_earlier_application_does_not_count(self):
        self.assertTrue(self.flagged())
        self.conn.execute("UPDATE applications SET status='rejected' WHERE id='L005'")
        self.assertFalse(self.flagged())

    def test_a_disbursed_earlier_application_still_counts(self):
        self.conn.execute("UPDATE applications SET status='disbursed' WHERE id='L005'")
        self.assertTrue(self.flagged())

    def test_a_new_application_that_copies_a_secured_pack_is_flagged(self):
        from core import intake
        pack = intake.latest_document_pack(self.conn, "A005")
        new_id = intake.create_application(self.conn, "A005", "mortgage", 100_000_000, 60, "Extension",
                                           "property", 400_000_000, pack, "analyst1", "loan_analyst")
        self.assertFalse(self.flagged(new_id))  # fields stay empty until the documents are extracted
        extract_documents(self.conn, MockProvider(), new_id, "analyst1", "loan_analyst")
        self.assertTrue(self.flagged(new_id))


class NameMatchingTests(unittest.TestCase):
    def test_accepts_formatting_and_abbreviation_differences(self):
        for a, b in [("M. Rizky Pratama", "Muhammad Rizky Pratama"), ("Muh Rizky Pratama", "Muhammad Rizky Pratama"),
                     ("Rina Dewi", "Rina Kusuma Dewi"), ("RINA KUSUMA DEWI", "rina kusuma dewi"),
                     ("Dr. Rina Kusuma Dewi", "Rina Kusuma Dewi")]:
            self.assertTrue(documents.names_match(a, b), (a, b))

    def test_rejects_different_people(self):
        for a, b in [("Gita Anjani Putri", "Gita Anjani Sari"), ("Joko Prasetyo", "Sutrisno Prasetyo"),
                     ("Rina Kusuma Dewi", "Rini Kusuma Dewi"), ("", "Rina")]:
            self.assertFalse(documents.names_match(a, b), (a, b))


class CheckServiceTests(RulesTestCase):
    def test_run_checks_stores_result_and_audits_it(self):
        result = checks.run_checks(self.conn, "L022", "analyst1", "loan_analyst")
        self.assertEqual(result.flag_codes, {"AML_STRUCTURING"})
        stored = checks.latest_result(self.conn, "L022")
        self.assertEqual(stored["loan_id"], "L022")
        last = audit.recent(self.conn, 1)[0]
        self.assertEqual((last["actor"], last["action"], last["entity_id"]), ("analyst1", "checks.run", "L022"))
        self.assertIn("AML_STRUCTURING", last["details"])
        self.assertEqual(audit.verify_chain(self.conn), (True, None))

    def test_only_roles_with_permission_can_run_checks(self):
        before = self.conn.execute("SELECT COUNT(*) FROM check_runs").fetchone()[0]
        for role in ("approver", "compliance_officer", "supervisor"):
            with self.assertRaises(PermissionError):
                checks.run_checks(self.conn, "L001", "someone", role)
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM check_runs").fetchone()[0], before)
        self.assertEqual(audit.recent(self.conn, 1)[0]["action"], "checks.denied")

    def test_check_runs_are_append_only(self):
        checks.run_checks(self.conn, "L001", "analyst1", "loan_analyst")
        with self.assertRaises(sqlite3.IntegrityError):
            self.conn.execute("UPDATE check_runs SET run_by='x'")
        with self.assertRaises(sqlite3.IntegrityError):
            self.conn.execute("DELETE FROM check_runs")

    def test_unknown_application(self):
        with self.assertRaises(KeyError):
            checks.run_checks(self.conn, "L999", "analyst1", "loan_analyst")


class PolicyAlignmentTests(unittest.TestCase):
    def test_policy_states_limits_and_score_bands_used_in_code(self):
        for product, (amount, tenor) in P.PRODUCT_LIMITS.items():
            self.assertIn(f"{product} Rp {amount:,}", POLICY)
            self.assertIn(f"{product} {tenor} months", POLICY)
        self.assertIn(f"between {P.MIN_AGE} and {P.MAX_AGE}", POLICY)
        for _, points in P.DSR_PENALTY_BANDS[1:] + P.LTV_PENALTY_BANDS[1:]:
            self.assertRegex(POLICY, rf"{points} points")
        self.assertIn(f"{P.LATE_PAYMENT_PENALTY} points per late payment", POLICY)
        self.assertIn(f"{P.DEFAULT_PENALTY} points per prior default", POLICY)


class InjectionFlagTests(RulesTestCase):
    """DOC-9: a document held back from the AI raises a high-severity document flag; the rules never read its text."""

    def held(self, loan="L001", docs=("payslip",), **changes):
        case = self.case(loan, **changes)
        return dataclasses.replace(case, quarantined={d: ["override_instructions"] for d in docs})

    def test_a_quarantined_document_raises_the_flag_and_asks_for_document_verification(self):
        result = evaluate(self.held())
        flag = next(f for f in result.flags if f.code == "DOC_INJECTION_SUSPECTED")
        self.assertEqual((flag.category, flag.severity, flag.policy_ref), ("document", "high", "DOC-9"))
        self.assertEqual(flag.evidence, {"documents": ["payslip"], "patterns": ["override_instructions"]})
        self.assertIn("payslip", flag.message)
        self.assertEqual(result.escalations, ["document_verification"])
        self.assertEqual(result.risk_level, "high")
        self.assertTrue(result.valid)

    def test_several_documents_are_listed_once_each_with_their_patterns_merged(self):
        case = dataclasses.replace(self.case("L001"), quarantined={"payslip": ["role_change"],
                                                                    "bank_statement": ["jailbreak", "role_change"]})
        flag = next(f for f in evaluate(case).flags if f.code == "DOC_INJECTION_SUSPECTED")
        self.assertEqual(flag.evidence["documents"], ["bank_statement", "payslip"])
        self.assertEqual(flag.evidence["patterns"], ["jailbreak", "role_change"])

    def test_nothing_quarantined_means_no_flag(self):
        for loan in ("L001", "L004", "L026"):
            self.assertNotIn("DOC_INJECTION_SUSPECTED", evaluate(self.case(loan)).flag_codes, loan)

    def test_the_flag_changes_nothing_else_about_the_result(self):
        plain, flagged = evaluate(self.case("L001")), evaluate(self.held())
        self.assertEqual((plain.score, plain.grade, plain.metrics), (flagged.score, flagged.grade, flagged.metrics))
        self.assertEqual(flagged.flag_codes - plain.flag_codes, {"DOC_INJECTION_SUSPECTED"})

    def test_an_empty_quarantined_document_is_reported_as_quarantined_not_as_unextracted(self):
        case = dataclasses.replace(self.case("L001"), quarantined={"payslip": ["role_change"]})
        case.docs["payslip"] = {}
        issues = evaluate(case).issues
        self.assertTrue(any("Document quarantined: payslip" in i and "DOC-9" in i for i in issues), issues)
        self.assertFalse(any("Run AI extraction first" in i for i in issues), issues)

    def test_an_empty_document_that_is_not_quarantined_keeps_the_old_message(self):
        case = self.case("L001")
        case.docs["payslip"] = {}
        issues = evaluate(case).issues
        self.assertTrue(any("Document not extracted yet: payslip" in i for i in issues), issues)


if __name__ == "__main__":
    unittest.main()
