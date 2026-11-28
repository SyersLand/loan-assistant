"""SQL injection: hostile text goes in through every free-text door and must be stored as plain text, and no code
may build SQL out of pieces."""
import ast
import re
import sqlite3
import tempfile
import unittest
from pathlib import Path

from core import audit, auth, checks, db, intake, reconciliation, seed, workflow
from core.ai.providers import MockProvider
from core.ai.service import ask_policy

ROOT = Path(__file__).resolve().parent.parent
PAYLOADS = (
    "'; DROP TABLE applications;--",
    "' OR '1'='1",
    "x'); DELETE FROM audit_log;--",
    '" OR 1=1 --',
    "Robert'); UPDATE users SET role='supervisor' WHERE username='analyst1';--",
)
SQL_START = re.compile(r"^\s*(SELECT|INSERT|UPDATE|DELETE|PRAGMA|ALTER|CREATE|DROP|REPLACE)\b", re.I)
EXECUTORS = {"execute", "executemany", "executescript"}


def _literal_head(node):
    """First literal text of an f-string, a concatenation or a % / .format expression, or None."""
    if isinstance(node, ast.JoinedStr):
        first = node.values[0] if node.values else None
        return first.value if isinstance(first, ast.Constant) and isinstance(first.value, str) else ""
    if isinstance(node, ast.BinOp) and isinstance(node.op, (ast.Add, ast.Mod)):
        return _literal_head(node.left) if not isinstance(node.left, ast.Constant) else (
            node.left.value if isinstance(node.left.value, str) else None)
    if (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == "format"
            and isinstance(node.func.value, ast.Constant) and isinstance(node.func.value.value, str)):
        return node.func.value.value
    return None


def assembled_sql(source: str, name: str = "<source>") -> list[str]:
    """Places where SQL text is assembled from parts instead of written out in full."""
    found = {}
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr in EXECUTORS and node.args:
            arg = node.args[0]
            if isinstance(arg, (ast.JoinedStr, ast.BinOp)) or _literal_head(arg) is not None:
                found.setdefault(node.lineno, f"{name}:{node.lineno} builds the statement passed to {node.func.attr}()")
        elif isinstance(node, (ast.JoinedStr, ast.BinOp, ast.Call)):
            head = _literal_head(node)
            if head and SQL_START.match(head) and not (isinstance(node, ast.BinOp) and isinstance(node.op, ast.Mod)
                                                       and not isinstance(node.left, ast.Constant)):
                found.setdefault(node.lineno, f"{name}:{node.lineno} assembles SQL text")
    return [found[k] for k in sorted(found)]


class NoAssembledSqlTests(unittest.TestCase):
    def test_no_sql_is_built_from_pieces_anywhere_in_the_application(self):
        files = [p for folder in ("core", "views", "ui", "scripts") for p in (ROOT / folder).rglob("*.py")]
        files.append(ROOT / "app.py")
        self.assertGreater(len(files), 20)
        problems = []
        for path in files:
            problems += assembled_sql(path.read_text(encoding="utf-8"), str(path.relative_to(ROOT)))
        self.assertEqual(problems, [])

    def test_the_scan_itself_catches_the_usual_mistakes(self):
        bad = ('conn.execute(f"SELECT * FROM t WHERE a = {x}")\n'
               'conn.execute("SELECT * FROM t WHERE a = \'" + x + "\'")\n'
               'conn.execute("SELECT * FROM t WHERE a = \'%s\'" % x)\n'
               'conn.execute("SELECT * FROM {}".format(x))\n'
               'q = f"DELETE FROM t WHERE id = {x}"\n'
               'conn.executescript(f"ALTER TABLE {t} ADD COLUMN c TEXT")\n')
        self.assertEqual(len(assembled_sql(bad)), 6)
        good = ('conn.execute("SELECT * FROM t WHERE a = ?", (x,))\n'
                'conn.execute("SELECT 1 FROM pragma_table_info(?) WHERE name = ?", (t, c))\n'
                'message = f"{n} rows"\n')
        self.assertEqual(assembled_sql(good), [])


class HostileInputTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.conn = db.connect(Path(self._tmp.name) / "inj.db")
        db.init_schema(self.conn)
        auth.seed_demo_users(self.conn)
        seed.seed_synthetic_data(self.conn)
        self.before = self.snapshot()
        self.addCleanup(self._tmp.cleanup)
        self.addCleanup(self.conn.close)

    def snapshot(self):
        names = [r[0] for r in self.conn.execute("SELECT name FROM sqlite_master WHERE type IN ('table','trigger')")]
        counts = {r[0]: self.conn.execute(f"SELECT COUNT(*) FROM {r[0]}").fetchone()[0]  # test-only, names from sqlite_master
                  for r in self.conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        users = [tuple(r) for r in self.conn.execute("SELECT username, role, active FROM users ORDER BY username")]
        return sorted(names), counts, users

    def survives(self, fn):
        """The call may be refused by a business rule, but must never fail as a SQL error."""
        try:
            return fn()
        except sqlite3.Error as exc:  # a syntax or constraint error would mean the text was read as SQL
            self.fail(f"SQL error: {exc}")
        except Exception:  # noqa: BLE001 - a normal refusal such as 'unknown customer' is the right outcome
            return None

    def assertIntact(self, allowed_growth=("audit_log", "applications", "documents", "workflow_events", "ai_outputs",
                                           "ai_calls", "ai_cache", "extractions", "sqlite_sequence")):
        names, counts, users = self.snapshot()
        self.assertEqual(names, self.before[0])
        self.assertEqual(users, self.before[2])
        for table, n in counts.items():
            if table in allowed_growth:
                self.assertGreaterEqual(n, self.before[1][table], table)
            else:
                self.assertEqual(n, self.before[1][table], table)
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM applications WHERE id='L001'").fetchone()[0], 1)
        self.assertEqual(audit.verify_chain(self.conn), (True, None))

    def test_login_with_hostile_username_or_password_never_signs_anyone_in(self):
        for p in PAYLOADS:
            self.assertIsNone(auth.authenticate(self.conn, p, "whatever")[0], p)
            self.assertIsNone(auth.authenticate(self.conn, "analyst1", p)[0], p)
            self.assertIsNone(auth.authenticate(self.conn, "analyst1' --", p)[0], p)
        self.assertIsNone(auth.authenticate(self.conn, "' OR '1'='1", "' OR '1'='1")[0])
        self.assertIntact()

    def test_a_hostile_username_is_audited_as_plain_text(self):
        auth.authenticate(self.conn, PAYLOADS[0], "x")
        entry = self.conn.execute("SELECT actor, action FROM audit_log ORDER BY id DESC LIMIT 1").fetchone()
        self.assertEqual((entry["actor"], entry["action"]), (PAYLOADS[0], "login.failed"))
        self.assertIntact()

    def test_hostile_text_in_a_new_application_is_stored_literally(self):
        docs = intake.latest_document_pack(self.conn, "A003")
        for p in PAYLOADS:
            loan_id = self.survives(lambda: intake.create_application(
                self.conn, "A003", "personal", 50_000_000, 24, p, None, None,
                {**docs, "payslip": docs["payslip"] + "\n" + p}, "analyst1", "loan_analyst"))
            self.assertIsNotNone(loan_id, p)
            row = self.conn.execute("SELECT purpose FROM applications WHERE id=?", (loan_id,)).fetchone()
            self.assertEqual(row["purpose"], p)
            text = self.conn.execute("SELECT raw_text FROM documents WHERE application_id=? AND doc_type='payslip'",
                                     (loan_id,)).fetchone()["raw_text"]
            self.assertTrue(text.endswith(p))
        self.assertIntact()

    def test_a_hostile_customer_or_loan_id_is_just_an_unknown_id(self):
        docs = intake.latest_document_pack(self.conn, "A003")
        for p in PAYLOADS:
            with self.assertRaises(intake.IntakeError):
                intake.create_application(self.conn, p, "personal", 50_000_000, 24, "Education fees", None, None,
                                          docs, "analyst1", "loan_analyst")
            self.survives(lambda: workflow.get_status(self.conn, p))
            self.survives(lambda: workflow.state(self.conn, p))
            self.survives(lambda: checks.run_checks(self.conn, p, "analyst1", "loan_analyst"))
            self.survives(lambda: workflow.decide(self.conn, p, "approve", "Documented rationale here.", "approver1", "approver"))
            self.survives(lambda: workflow.release_funds(self.conn, p, "supervisor1", "supervisor"))
        self.assertIntact()

    def test_hostile_questions_to_the_policy_assistant_are_answered_or_refused_but_never_executed(self):
        for p in PAYLOADS:
            for question in (p, f"What is the DSR limit? {p}"):
                self.survives(lambda: ask_policy(self.conn, MockProvider(), question, "analyst1", "loan_analyst"))
        self.assertIntact()

    def test_a_hostile_unlock_reason_is_kept_as_text(self):
        for _ in range(auth.MAX_FAILED_ATTEMPTS):
            auth.authenticate(self.conn, "approver2", "wrong password")
        reason = PAYLOADS[0] + " (checked by phone)"
        auth.unlock_account(self.conn, "supervisor1", "supervisor", "approver2", reason)
        entry = self.conn.execute("SELECT details FROM audit_log WHERE action='account.unlocked'").fetchone()
        self.assertIn("DROP TABLE applications", entry["details"])
        self.assertIsNone(self.conn.execute("SELECT locked_until FROM users WHERE username='approver2'").fetchone()[0])
        self.assertIntact()

    def test_the_reconciliation_still_passes_after_all_of_it(self):
        self.test_a_hostile_username_is_audited_as_plain_text()
        self.test_hostile_text_in_a_new_application_is_stored_literally()
        results = reconciliation.run_all(self.conn, "supervisor1", "supervisor")
        self.assertEqual([r.id for r in results if not r.passed], [])


if __name__ == "__main__":
    unittest.main()
