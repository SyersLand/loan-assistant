import tempfile
import unittest
from pathlib import Path
from unittest import mock

from core import db, seed
from scripts import add_seed_cases, run_demo

NL = chr(10)


class DemoScriptTests(unittest.TestCase):
    def test_demo_runs_clean_and_every_control_blocks_what_it_should(self):
        lines = []
        code = run_demo.main([], out=lines.append)
        text = "\n".join(lines)
        self.assertEqual(code, 0, text[-1500:])
        self.assertNotIn("[FAIL]", text)
        self.assertGreaterEqual(text.count("[BLOCKED]"), 14)
        self.assertIn("All steps behaved as the policy requires.", text)
        self.assertEqual(text.count("PASS  REC-"), 15)

    def test_demo_refuses_to_overwrite_an_existing_database(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            existing = Path(tmp) / "mine.db"
            existing.write_bytes(b"precious")
            lines = []
            self.assertEqual(run_demo.main(["--keep", str(existing)], out=lines.append), 2)
            self.assertEqual(existing.read_bytes(), b"precious")


class AddSeedCasesScriptTests(unittest.TestCase):
    def test_adds_the_new_case_to_an_older_database_and_is_safe_to_repeat(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            path = Path(tmp) / "old.db"
            conn = db.connect(path)
            db.init_schema(conn)
            with mock.patch.object(seed, "SCENARIOS", seed.SCENARIOS[:25]):
                seed.seed_synthetic_data(conn)
            conn.close()
            lines = []
            self.assertEqual(add_seed_cases.main(["--db", str(path)], out=lines.append), 0)
            self.assertIn("Added: L026, L027", NL.join(lines))
            lines.clear()
            self.assertEqual(add_seed_cases.main(["--db", str(path)], out=lines.append), 0)
            self.assertIn("nothing (already up to date)", NL.join(lines))
            conn = db.connect(path)
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM applications").fetchone()[0], 27)
            conn.close()

    def test_refuses_to_create_a_database_that_does_not_exist(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            path = Path(tmp) / "missing.db"
            self.assertEqual(add_seed_cases.main(["--db", str(path)], out=lambda *_: None), 2)
            self.assertFalse(path.exists())


if __name__ == "__main__":
    unittest.main()
