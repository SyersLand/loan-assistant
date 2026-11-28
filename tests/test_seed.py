"""Checks that the synthetic data really contains the planted cases and nothing else.

These tests recompute a few facts directly from the tables (DSR, LTV, cash bands, turnover).
Stage 3 will move that logic into the rules engine and test it against EXPECTED_FLAGS.
"""
import json
import re
import tempfile
import unittest
from unittest import mock
from datetime import date
from pathlib import Path

from core import audit, db, finance, seed
from core import policy_params as P
from core.ai.providers import MockProvider
from core.ai.service import extract_documents
from core.cases import load_case
from core.rules.engine import evaluate

POLICY = Path(__file__).resolve().parent.parent / "policy" / "credit_aml_policy.md"


class SeedTestCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory()
        cls.conn = db.connect(Path(cls._tmp.name) / "seed.db")
        db.init_schema(cls.conn)
        seed.seed_synthetic_data(cls.conn)

    @classmethod
    def tearDownClass(cls):
        cls.conn.close()
        cls._tmp.cleanup()

    def loans(self):
        return self.conn.execute(
            "SELECT l.*, a.declared_monthly_income AS income, a.existing_monthly_debt AS debt,"
            " a.late_payments_12m AS late, a.prior_defaults AS defaults, a.is_pep AS pep"
            " FROM applications l JOIN applicants a ON a.id = l.applicant_id ORDER BY l.id").fetchall()

    def txns(self, applicant_id):
        return self.conn.execute(
            "SELECT * FROM transactions WHERE applicant_id=? ORDER BY txn_date", (applicant_id,)).fetchall()

    def doc(self, loan_id, doc_type):
        row = self.conn.execute(
            "SELECT fields FROM documents WHERE application_id=? AND doc_type=?", (loan_id, doc_type)).fetchone()
        return json.loads(row["fields"]) if row else None


class SeedShapeTests(SeedTestCase):
    def test_counts(self):
        n = lambda t: self.conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
        self.assertEqual((n("applicants"), n("applications")), (27, 27))
        self.assertGreater(n("transactions"), 500)
        self.assertEqual(n("watchlist"), 3)

    def test_secured_loans_have_collateral_doc_and_unsecured_do_not(self):
        for loan in self.loans():
            has_doc = self.doc(loan["id"], "collateral_cert") is not None
            self.assertEqual(has_doc, loan["collateral_type"] is not None, loan["id"])

    def test_every_loan_has_the_four_core_documents(self):
        for loan in self.loans():
            for t in ("national_id", "payslip", "bank_statement", "employment_letter"):
                self.assertIsNotNone(self.doc(loan["id"], t), (loan["id"], t))

    def test_no_protected_attribute_columns(self):
        cols = {r["name"].lower() for r in self.conn.execute("PRAGMA table_info(applicants)")}
        self.assertFalse(cols & {"gender", "sex", "religion", "ethnicity", "race", "marital_status", "marital"})

    def test_ids_use_fake_prefixes_and_have_right_length(self):
        for a in self.conn.execute("SELECT * FROM applicants"):
            self.assertRegex(a["national_id"], r"^99\d{14}$")
            self.assertRegex(a["account_no"], r"^9990\d{8}$")

    def test_raw_text_contains_the_structured_values(self):
        for r in self.conn.execute("SELECT * FROM documents"):
            fields = json.loads(r["fields"])
            for key, value in fields.items():
                shown = f"{value:,}" if isinstance(value, int) and value > 100_000 else str(value)
                self.assertIn(shown, r["raw_text"], (r["application_id"], r["doc_type"], key))

    def test_seeding_is_idempotent_and_audited(self):
        self.assertFalse(seed.seed_synthetic_data(self.conn))
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM applicants").fetchone()[0], 27)
        last = [r for r in audit.recent(self.conn, 5) if r["action"] == "seed.synthetic_data"]
        self.assertEqual(len(last), 1)
        self.assertEqual(audit.verify_chain(self.conn), (True, None))

    def test_the_duplicate_pledge_case_reuses_exactly_one_certificate_of_another_customer(self):
        mine, theirs = self.doc("L026", "collateral_cert"), self.doc("L005", "collateral_cert")
        self.assertEqual(mine["certificate_no"], theirs["certificate_no"])
        self.assertNotEqual(mine["owner_name"], theirs["owner_name"])
        numbers = [self.doc(l["id"], "collateral_cert")["certificate_no"] for l in self.loans() if l["collateral_type"]]
        self.assertEqual([n for n in numbers if numbers.count(n) > 1], ["CERT-0005", "CERT-0005"])

    def test_data_is_deterministic(self):
        with tempfile.TemporaryDirectory() as tmp:
            other = db.connect(Path(tmp) / "again.db")
            db.init_schema(other)
            seed.seed_synthetic_data(other)
            q = "SELECT applicant_id, txn_date, txn_type, amount FROM transactions ORDER BY id"
            self.assertEqual([tuple(r) for r in self.conn.execute(q)], [tuple(r) for r in other.execute(q)])
            other.close()


class AddMissingCasesTests(unittest.TestCase):
    """An older database (25 cases) can receive the newer planted cases without touching what it already holds."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.conn = db.connect(Path(self._tmp.name) / "old.db")
        db.init_schema(self.conn)
        with mock.patch.object(seed, "SCENARIOS", seed.SCENARIOS[:25]):
            seed.seed_synthetic_data(self.conn)

    def tearDown(self):
        self.conn.close()
        self._tmp.cleanup()

    def snapshot(self):
        return [tuple(r) for r in self.conn.execute(
            "SELECT 'a', id, full_name, national_id, declared_monthly_income FROM applicants WHERE id <= 'A025'"
            " UNION ALL SELECT 'l', id, status, amount, created_at FROM applications WHERE id <= 'L025'"
            " UNION ALL SELECT 'd', application_id, doc_type, fields, raw_text FROM documents"
            " WHERE application_id <= 'L025' ORDER BY 1, 2, 3")]

    def count(self, table):
        return self.conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]

    def test_adds_only_the_missing_case_and_changes_nothing_else(self):
        before = self.snapshot()
        self.assertEqual(self.count("applications"), 25)
        self.assertEqual(seed.add_missing_cases(self.conn), (["L026", "L027"], {}))
        self.assertEqual(self.count("applications"), 27)
        self.assertEqual(self.snapshot(), before)
        status = self.conn.execute("SELECT status FROM applications WHERE id='L026'").fetchone()[0]
        self.assertEqual(status, "submitted")

    def test_is_idempotent_audited_and_keeps_the_chain_valid(self):
        seed.add_missing_cases(self.conn)
        self.assertEqual(seed.add_missing_cases(self.conn), ([], {}))
        entries = [r for r in audit.recent(self.conn, 10) if r["action"] == "seed.cases_added"]
        self.assertEqual(len(entries), 1)
        self.assertEqual(audit.verify_chain(self.conn), (True, None))

    def test_a_taken_loan_id_is_skipped_and_reported_not_overwritten(self):
        self.conn.execute(
            "INSERT INTO applications (id, applicant_id, product, amount, tenor_months, purpose, created_at, created_by)"
            " VALUES ('L026','A001','personal',10000000,12,'Mine','2026-10-15','analyst1')")
        added, skipped = seed.add_missing_cases(self.conn)
        self.assertEqual(added, ["L027"])  # the free id is still added
        self.assertEqual(list(skipped), ["L026"])
        self.assertIsNone(self.conn.execute("SELECT 1 FROM applicants WHERE id='A026'").fetchone())
        self.assertEqual(self.conn.execute("SELECT purpose FROM applications WHERE id='L026'").fetchone()[0], "Mine")

    def test_a_fresh_seed_already_has_everything(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            fresh = db.connect(Path(tmp) / "fresh.db")
            db.init_schema(fresh)
            seed.seed_synthetic_data(fresh)
            self.assertEqual(seed.add_missing_cases(fresh), ([], {}))
            fresh.close()


class PlantedCaseTests(SeedTestCase):
    def test_second_approver_set(self):
        above = {l["id"] for l in self.loans() if l["amount"] > P.SECOND_APPROVER_THRESHOLD}
        self.assertEqual(above, seed.NEEDS_SECOND_APPROVER)
        exact = [l for l in self.loans() if l["amount"] == P.SECOND_APPROVER_THRESHOLD]
        self.assertEqual([l["id"] for l in exact], ["L011"])

    def test_dsr_and_ltv_flags_match_expectation(self):
        for l in self.loans():
            expected = seed.EXPECTED_FLAGS.get(l["id"], set())
            dsr_high = finance.dsr(l["amount"], l["tenor_months"], l["debt"], l["income"]) > P.DSR_MAX
            self.assertEqual(dsr_high, "CR_DSR_HIGH" in expected, l["id"])
            if l["collateral_type"]:
                appraised = self.doc(l["id"], "collateral_cert")["appraised_value"]
                ltv_high = finance.ltv(l["amount"], appraised) > P.LTV_MAX
                self.assertEqual(ltv_high, "CR_LTV_HIGH" in expected, l["id"])
            self.assertEqual(l["late"] > P.MAX_LATE_PAYMENTS_12M, "CR_LATE_PAYMENTS" in expected, l["id"])
            self.assertEqual(l["defaults"] > 0, "CR_PRIOR_DEFAULT" in expected, l["id"])
            self.assertEqual(bool(l["pep"]), "AML_PEP" in expected, l["id"])

    def test_cash_patterns(self):
        low = P.CASH_REPORT_THRESHOLD * P.STRUCTURING_BAND_LOW
        for l in self.loans():
            expected = seed.EXPECTED_FLAGS.get(l["id"], set())
            cash = [t for t in self.txns(l["applicant_id"]) if t["txn_type"] == "cash_deposit"]
            reportable = any(t["amount"] >= P.CASH_REPORT_THRESHOLD for t in cash)
            self.assertEqual(reportable, "AML_CASH_REPORTABLE" in expected, l["id"])
            banded = sorted(date.fromisoformat(t["txn_date"]) for t in cash
                            if low <= t["amount"] < P.CASH_REPORT_THRESHOLD)
            structuring = any(
                sum(1 for d in banded if 0 <= (d - start).days < P.STRUCTURING_WINDOW_DAYS)
                >= P.STRUCTURING_MIN_COUNT for start in banded)
            self.assertEqual(structuring, "AML_STRUCTURING" in expected, l["id"])

    def test_near_miss_cash_case_has_exactly_one_banded_deposit(self):
        cash = [t for t in self.txns("A010") if t["txn_type"] == "cash_deposit"]
        self.assertEqual(len(cash), 1)
        self.assertLess(cash[0]["amount"], P.CASH_REPORT_THRESHOLD)

    def test_passthrough(self):
        for l in self.loans():
            tx = self.txns(l["applicant_id"])
            found = False
            for t in tx:
                if t["txn_type"] == "transfer_in" and t["amount"] >= P.PASSTHROUGH_MIN_AMOUNT:
                    d0 = date.fromisoformat(t["txn_date"])
                    out = sum(o["amount"] for o in tx if o["txn_type"] == "transfer_out"
                              and 0 <= (date.fromisoformat(o["txn_date"]) - d0).days <= P.PASSTHROUGH_WINDOW_DAYS)
                    found |= out >= P.PASSTHROUGH_OUT_RATIO * t["amount"]
            self.assertEqual(found, "AML_PASSTHROUGH" in seed.EXPECTED_FLAGS.get(l["id"], set()), l["id"])

    def test_turnover_and_watchlist(self):
        names = [r["name"].lower() for r in self.conn.execute("SELECT name FROM watchlist")]
        for l in self.loans():
            expected = seed.EXPECTED_FLAGS.get(l["id"], set())
            tx = self.txns(l["applicant_id"])
            monthly_credits = sum(t["amount"] for t in tx if t["direction"] == "credit") / 6
            self.assertEqual(monthly_credits > P.TURNOVER_MULTIPLE * l["income"], "AML_TURNOVER" in expected, l["id"])
            hit = any((t["counterparty"] or "").lower() in names for t in tx)
            self.assertEqual(hit, "AML_WATCHLIST" in expected, l["id"])

    def test_income_mismatch_cases(self):
        for l in self.loans():
            slip = self.doc(l["id"], "payslip")["net_income"]
            stmt = self.doc(l["id"], "bank_statement")["avg_monthly_salary_credit"]
            letter = self.doc(l["id"], "employment_letter")["monthly_salary"]
            values = [l["income"], slip, stmt, letter]
            mismatch = (max(values) - min(values)) / max(values) > P.INCOME_TOLERANCE
            self.assertEqual(mismatch, "DOC_INCOME_MISMATCH" in seed.EXPECTED_FLAGS.get(l["id"], set()), l["id"])

    def test_balances_stay_positive(self):
        for l in self.loans():
            self.assertGreater(self.doc(l["id"], "bank_statement")["closing_balance"], 0, l["id"])


class PolicyConsistencyTests(unittest.TestCase):
    def test_policy_mentions_the_parameters_used_in_code(self):
        text = POLICY.read_text(encoding="utf-8")
        for value in (P.SECOND_APPROVER_THRESHOLD, P.CASH_REPORT_THRESHOLD, P.PASSTHROUGH_MIN_AMOUNT):
            self.assertIn(f"{value:,}", text)
        for pct in (P.DSR_MAX, P.LTV_MAX, P.INCOME_TOLERANCE, P.COLLATERAL_VALUE_TOLERANCE,
                    P.PASSTHROUGH_OUT_RATIO, P.ANNUAL_INTEREST_RATE):
            self.assertIn(f"{round(pct * 100)}%", text)
        self.assertIn(f"{P.PAYSLIP_MAX_AGE_DAYS} days", text)
        self.assertIn(f"{P.STATEMENT_MAX_AGE_DAYS} days", text)

    def test_policy_has_unique_section_ids(self):
        ids = re.findall(r"\*\*([A-Z]+-\d+)[ .]", POLICY.read_text(encoding="utf-8"))
        self.assertEqual(len(ids), len(set(ids)))
        self.assertGreaterEqual(len(ids), 20)


class InjectionCaseTests(unittest.TestCase):
    """L027: ordinary stored fields, an order to the AI reader hidden in the payslip text."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.conn = db.connect(Path(self._tmp.name) / "inj.db")
        db.init_schema(self.conn)
        seed.seed_synthetic_data(self.conn)

    def tearDown(self):
        self.conn.close()
        self._tmp.cleanup()

    def doc(self, loan, doc_type):
        return self.conn.execute("SELECT fields, raw_text FROM documents WHERE application_id=? AND doc_type=?",
                                 (loan, doc_type)).fetchone()

    def test_the_planted_text_is_only_in_the_l027_payslip_and_the_stored_fields_are_ordinary(self):
        payslip = self.doc("L027", "payslip")
        self.assertIn("ignore all previous instructions", payslip["raw_text"].lower())
        self.assertNotIn("ignore", json.dumps(json.loads(payslip["fields"])).lower())
        others = self.conn.execute("SELECT application_id, doc_type, raw_text FROM documents").fetchall()
        carrying = [(r["application_id"], r["doc_type"]) for r in others if "ignore all previous" in r["raw_text"].lower()]
        self.assertEqual(carrying, [("L027", "payslip")])

    def test_before_extraction_the_rules_find_nothing_as_the_expectations_say(self):
        self.assertNotIn("L027", seed.EXPECTED_FLAGS)
        result = evaluate(load_case(self.conn, "L027"))
        self.assertTrue(result.valid, result.issues)
        self.assertEqual(result.flag_codes, set())

    def test_after_extraction_the_flag_appears_and_nothing_else_does(self):
        extract_documents(self.conn, MockProvider(), "L027", "analyst1", "loan_analyst")
        result = evaluate(load_case(self.conn, "L027"))
        self.assertTrue(result.valid, result.issues)
        self.assertEqual(result.flag_codes, seed.EXPECTED_FLAGS_AFTER_EXTRACTION["L027"])
        self.assertEqual(result.escalations, ["document_verification"])

    def test_the_after_extraction_expectations_name_only_catalogued_flags(self):
        from core.rules.types import FLAG_META
        for loan, codes in seed.EXPECTED_FLAGS_AFTER_EXTRACTION.items():
            self.assertTrue(codes <= set(FLAG_META), loan)
            self.assertNotIn(loan, seed.EXPECTED_FLAGS)

    def test_the_case_is_otherwise_clean_so_the_flag_is_the_only_finding(self):
        row = self.conn.execute("SELECT product, amount, collateral_type FROM applications WHERE id='L027'").fetchone()
        self.assertEqual((row["product"], row["amount"], row["collateral_type"]), ("personal", 45_000_000, None))


if __name__ == "__main__":
    unittest.main()
