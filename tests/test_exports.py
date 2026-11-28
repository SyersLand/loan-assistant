"""Every download is audited; the built-in table export is switched off; no stray download button exists."""
import hashlib
import json
import re
import tempfile
import tomllib
import unittest
from pathlib import Path

from streamlit import config as st_config

from core import audit, auth, db, exports, reconciliation

ROOT = Path(__file__).resolve().parent.parent
SUPERVISOR = ("supervisor1", "supervisor")
COMPLIANCE = ("compliance1", "compliance_officer")


class ExportAuditTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.conn = db.connect(Path(self._tmp.name) / "x.db")
        db.init_schema(self.conn)
        auth.seed_demo_users(self.conn)
        self.addCleanup(self._tmp.cleanup)
        self.addCleanup(self.conn.close)

    def last(self):
        return audit.recent(self.conn, 1)[0]

    def test_a_download_is_audited_with_size_and_fingerprint_but_not_the_content(self):
        content = "PASS  REC-01  Status matches history: secret-looking text 123"
        exports.record_export(self.conn, *SUPERVISOR, "reconciliation_result", "reconciliation.txt", content)
        entry = self.last()
        details = json.loads(entry["details"])
        self.assertEqual((entry["action"], entry["actor"], entry["role"]), ("export.downloaded", "supervisor1", "supervisor"))
        self.assertEqual(details, {"kind": "reconciliation_result", "filename": "reconciliation.txt",
                                   "bytes": len(content.encode()), "sha256": hashlib.sha256(content.encode()).hexdigest()})
        self.assertNotIn("secret-looking", entry["details"])
        self.assertEqual(audit.verify_chain(self.conn), (True, None))

    def test_bytes_and_text_with_the_same_content_have_the_same_fingerprint(self):
        exports.record_export(self.conn, *COMPLIANCE, "control_mapping", "m.md", "| a | b |")
        first = json.loads(self.last()["details"])
        exports.record_export(self.conn, *COMPLIANCE, "control_mapping", "m.md", "| a | b |".encode())
        self.assertEqual(json.loads(self.last()["details"]), first)

    def test_roles_without_report_access_are_refused_and_the_refusal_is_audited(self):
        for who in (("analyst1", "loan_analyst"), ("approver1", "approver")):
            with self.assertRaises(PermissionError):
                exports.record_export(self.conn, *who, "control_mapping", "m.md", "x")
            entry = self.last()
            self.assertEqual((entry["action"], entry["actor"]), ("export.denied", who[0]))
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM audit_log WHERE action='export.downloaded'").fetchone()[0], 0)

    def test_an_unknown_kind_is_a_programming_error(self):
        with self.assertRaises(ValueError):
            exports.record_export(self.conn, *SUPERVISOR, "customer_list", "c.csv", "x")

    def test_the_file_name_is_reduced_to_a_safe_base_name(self):
        for raw, expected in (("../../etc/passwd", "passwd"), ("C:\\Users\\x\\a b.txt", "a_b.txt"),
                              ("report<script>.txt", "report_script_.txt"), ("", "download"), ("..", "download")):
            self.assertEqual(exports.safe_filename(raw), expected, raw)
        exports.record_export(self.conn, *SUPERVISOR, "control_mapping", "../../secret name.md", "x")
        self.assertEqual(json.loads(self.last()["details"])["filename"], "secret_name.md")

    def test_export_entries_do_not_break_the_reconciliation(self):
        exports.record_export(self.conn, *SUPERVISOR, "reconciliation_result", "r.txt", "x" * 5000)
        results = reconciliation.run_all(self.conn, *SUPERVISOR)
        self.assertEqual([r.id for r in results if not r.passed], [])


class ExportConfigTests(unittest.TestCase):
    def test_the_built_in_table_export_is_switched_off(self):
        config = tomllib.loads((ROOT / ".streamlit" / "config.toml").read_text(encoding="utf-8"))
        self.assertIs(config["client"]["disableDataExport"], True)

    def test_the_installed_streamlit_knows_the_option(self):
        """A renamed option would be ignored silently, so check the name against the installed version."""
        self.assertIn("client.disableDataExport", st_config._config_options_template)

    def test_no_screen_calls_download_button_directly(self):
        """Only ui/session.py may create a download button, because it wraps the click in an audit entry."""
        offenders = []
        for folder in ("views", "ui"):
            for path in (ROOT / folder).rglob("*.py"):
                if path.name == "session.py" and folder == "ui":
                    continue
                if re.search(r"\bdownload_button\s*\(", path.read_text(encoding="utf-8")):
                    offenders.append(str(path.relative_to(ROOT)))
        self.assertEqual(offenders, [])
        self.assertIn("st.download_button", (ROOT / "ui" / "session.py").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
