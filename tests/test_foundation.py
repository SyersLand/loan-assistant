import sqlite3
import tempfile
import unittest
from pathlib import Path

from core import audit, auth, db, session_policy
from core.access import PERMISSIONS, ROLES, can


class DbTestCase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.conn = db.connect(Path(self._tmp.name) / "test.db")
        db.init_schema(self.conn)

    def tearDown(self):
        self.conn.close()
        self._tmp.cleanup()


class SessionPolicyTests(unittest.TestCase):
    def test_default_is_fifteen_minutes(self):
        self.assertEqual(session_policy.idle_limit_from_env({}), (15, None))
        self.assertEqual(session_policy.idle_limit_from_env({"SESSION_IDLE_MINUTES": "  "}), (15, None))

    def test_a_valid_value_is_used(self):
        self.assertEqual(session_policy.idle_limit_from_env({"SESSION_IDLE_MINUTES": "30"}), (30, None))
        self.assertEqual(session_policy.idle_limit_from_env({"SESSION_IDLE_MINUTES": "1"}), (1, None))
        self.assertEqual(session_policy.idle_limit_from_env({"SESSION_IDLE_MINUTES": "480"}), (480, None))
        self.assertEqual(session_policy.idle_limit_from_env({"SESSION_IDLE_MINUTES": "2.5"}), (2.5, None))

    def test_bad_values_fall_back_to_the_default_with_a_warning_and_never_switch_it_off(self):
        for bad in ("0", "-5", "481", "abc", "nan", "inf", "0.5", "1e9"):
            minutes, warning = session_policy.idle_limit_from_env({"SESSION_IDLE_MINUTES": bad})
            self.assertEqual(minutes, 15, bad)
            self.assertIn("SESSION_IDLE_MINUTES", warning, bad)

    def test_expiry_is_strictly_after_the_limit(self):
        self.assertFalse(session_policy.is_expired(1000, 1000 + 15 * 60, 15))
        self.assertTrue(session_policy.is_expired(1000, 1000 + 15 * 60 + 0.01, 15))
        self.assertFalse(session_policy.is_expired(1000, 1000, 15))
        self.assertFalse(session_policy.is_expired(1000, 500, 15))  # a clock that went backwards

    def test_reads_the_real_environment_by_default(self):
        from unittest import mock
        with mock.patch.dict("os.environ", {"SESSION_IDLE_MINUTES": "7"}):
            self.assertEqual(session_policy.idle_limit_from_env(), (7, None))


class ApprovalLimitSeedTests(DbTestCase):
    def limits(self):
        return {r["username"]: r["approval_limit"] for r in self.conn.execute("SELECT username, approval_limit FROM users")}

    def test_demo_approvers_get_their_limits_and_nobody_else_has_one(self):
        auth.seed_demo_users(self.conn)
        self.assertEqual(self.limits(), {"analyst1": None, "approver1": 2_000_000_000, "approver2": 800_000_000,
                                         "approver3": 2_000_000_000, "compliance1": None, "supervisor1": None})

    def test_approver3_exists_as_an_approver_and_can_sign_in_with_the_demo_password(self):
        auth.seed_demo_users(self.conn)
        user, err = auth.authenticate(self.conn, "approver3", auth.DEMO_PASSWORD)
        self.assertEqual((user.username, user.role, err), ("approver3", "approver", None))
        self.assertEqual([r["role"] for r in self.conn.execute(
            "SELECT role FROM users WHERE username LIKE 'approver%' ORDER BY username")], ["approver"] * 3)

    def test_seeding_twice_changes_nothing_and_the_audit_text_has_no_long_digit_runs(self):
        auth.seed_demo_users(self.conn)
        before = self.conn.execute("SELECT COUNT(*) FROM audit_log").fetchone()[0]
        auth.seed_demo_users(self.conn)
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM audit_log").fetchone()[0], before)
        entries = [r for r in audit.recent(self.conn, 50) if r["action"] == "user.limit_set"]
        self.assertEqual(len(entries), 3)  # approver1, approver2, approver3
        self.assertTrue(all("Rp " in r["details"] for r in entries))
        self.assertEqual(audit.verify_chain(self.conn), (True, None))

    def test_an_earlier_demo_default_is_replaced_but_a_chosen_limit_is_not(self):
        auth.seed_demo_users(self.conn)
        self.conn.execute("UPDATE users SET approval_limit=1000000000 WHERE username='approver1'")  # the old default
        self.conn.execute("UPDATE users SET approval_limit=650000000 WHERE username='approver2'")  # someone chose this
        auth.seed_demo_users(self.conn)
        self.assertEqual(self.limits()["approver1"], 2_000_000_000)
        self.assertEqual(self.limits()["approver2"], 650_000_000)
        entry = [r for r in audit.recent(self.conn, 5) if r["action"] == "user.limit_set"][0]
        self.assertIn("Rp 1,000,000,000", entry["details"])  # recorded as the previous value
        self.assertIn("Rp 2,000,000,000", entry["details"])
        self.assertEqual(audit.verify_chain(self.conn), (True, None))

    def test_a_negative_limit_is_refused_by_the_database(self):
        with self.assertRaises(sqlite3.IntegrityError):
            auth.create_user(self.conn, "x1", "X", "approver", "pw", approval_limit=-1)


class OlderDatabaseUpgradeTests(unittest.TestCase):
    """A database made before limits and tokens existed is upgraded in place, keeping every row."""

    OLD = """
        CREATE TABLE users (username TEXT PRIMARY KEY, display_name TEXT NOT NULL,
            role TEXT NOT NULL CHECK (role IN ('loan_analyst','approver','compliance_officer','supervisor')),
            password_salt TEXT NOT NULL, password_hash TEXT NOT NULL, active INTEGER NOT NULL DEFAULT 1,
            failed_attempts INTEGER NOT NULL DEFAULT 0, locked_until TEXT);
        CREATE TABLE approvals (id INTEGER PRIMARY KEY AUTOINCREMENT, application_id TEXT NOT NULL,
            check_run_id INTEGER NOT NULL, stage INTEGER NOT NULL, decision TEXT NOT NULL, approver TEXT NOT NULL,
            reason TEXT, created_at TEXT NOT NULL, UNIQUE (check_run_id, stage));
        CREATE TABLE disbursements (id INTEGER PRIMARY KEY AUTOINCREMENT, application_id TEXT NOT NULL UNIQUE,
            amount INTEGER NOT NULL, released_by TEXT NOT NULL, released_at TEXT NOT NULL);
        INSERT INTO disbursements (application_id, amount, released_by, released_at)
            VALUES ('L001', 30000000, 'supervisor1', '2026-10-15T00:00:00+00:00');
        INSERT INTO users (username, display_name, role, password_salt, password_hash)
            VALUES ('approver1', 'Budi Approver', 'approver', 'aa', 'bb');
        INSERT INTO approvals (application_id, check_run_id, stage, decision, approver, reason, created_at)
            VALUES ('L001', 1, 1, 'approve', 'approver1', NULL, '2026-10-15T00:00:00+00:00');
    """

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.conn = db.connect(Path(self._tmp.name) / "old.db")
        self.conn.executescript(self.OLD)

    def tearDown(self):
        self.conn.close()
        self._tmp.cleanup()

    def test_columns_are_added_old_rows_survive_and_demo_limits_are_filled(self):
        db.init_schema(self.conn)
        db.init_schema(self.conn)  # safe to repeat
        auth.seed_demo_users(self.conn)
        row = self.conn.execute("SELECT * FROM approvals").fetchone()
        self.assertEqual((row["approver"], row["token"], row["approver_limit"]), ("approver1", None, None))
        user = self.conn.execute("SELECT * FROM users WHERE username='approver1'").fetchone()
        self.assertEqual((user["display_name"], user["password_hash"], user["approval_limit"]),
                         ("Budi Approver", "bb", 2_000_000_000))
        marker = self.conn.execute("SELECT value FROM schema_info WHERE key='approval_tokens_from_id'").fetchone()[0]
        self.assertEqual(marker, "2")  # the one old approval is exempt, everything after it is not

    def test_the_old_release_keeps_its_row_and_is_exempt_from_the_voucher_rule(self):
        from core import reconciliation, seed
        db.init_schema(self.conn)
        db.init_schema(self.conn)
        auth.seed_demo_users(self.conn)
        seed.seed_synthetic_data(self.conn)
        row = self.conn.execute("SELECT * FROM disbursements").fetchone()
        self.assertEqual((row["amount"], row["voucher_no"], row["account_no"]), (30_000_000, None, None))
        marker = self.conn.execute("SELECT value FROM schema_info WHERE key='disbursement_vouchers_from_id'").fetchone()[0]
        self.assertEqual(marker, "2")
        result = reconciliation.disbursement_vouchers_valid(self.conn)
        self.assertTrue(result.passed, result.items)
        self.assertIn("1 older release(s) predate vouchers", result.detail)

    def test_the_old_approval_is_reported_as_older_not_as_a_failure(self):
        from core import reconciliation, seed
        db.init_schema(self.conn)
        auth.seed_demo_users(self.conn)
        seed.seed_synthetic_data(self.conn)
        result = reconciliation.approval_tokens_valid(self.conn)
        self.assertTrue(result.passed, result.items)
        self.assertIn("1 older approval(s) predate tokens", result.detail)


class AuditLogTests(DbTestCase):
    def test_chain_verifies_after_appends(self):
        for i in range(5):
            audit.append(self.conn, "analyst1", "loan_analyst", "test.action", "application", i, {"n": i})
        self.assertEqual(audit.verify_chain(self.conn), (True, None))

    def test_update_is_blocked(self):
        audit.append(self.conn, "a", "supervisor", "x")
        with self.assertRaises(sqlite3.IntegrityError):
            self.conn.execute("UPDATE audit_log SET actor='mallory'")

    def test_delete_is_blocked(self):
        audit.append(self.conn, "a", "supervisor", "x")
        with self.assertRaises(sqlite3.IntegrityError):
            self.conn.execute("DELETE FROM audit_log")

    def test_tampering_with_triggers_dropped_is_detected(self):
        for i in range(3):
            audit.append(self.conn, "a", "supervisor", "x", details={"i": i})
        self.conn.execute("DROP TRIGGER audit_log_no_update")
        self.conn.execute("UPDATE audit_log SET actor='mallory' WHERE id=2")
        self.assertEqual(audit.verify_chain(self.conn), (False, 2))


class AuthTests(DbTestCase):
    def setUp(self):
        super().setUp()
        auth.seed_demo_users(self.conn)

    def test_seed_is_idempotent(self):
        auth.seed_demo_users(self.conn)
        n = self.conn.execute("SELECT COUNT(*) FROM users").fetchone()[0]
        self.assertEqual(n, len(auth.DEMO_USERS))

    def test_password_not_stored_in_plaintext(self):
        row = self.conn.execute("SELECT * FROM users WHERE username='analyst1'").fetchone()
        self.assertNotIn(auth.DEMO_PASSWORD, tuple(row))

    def test_login_success_and_audited(self):
        user, err = auth.authenticate(self.conn, "analyst1", auth.DEMO_PASSWORD)
        self.assertIsNone(err)
        self.assertEqual(user.role, "loan_analyst")
        last = audit.recent(self.conn, 1)[0]
        self.assertEqual((last["actor"], last["action"]), ("analyst1", "login.success"))

    def test_wrong_password_and_unknown_user_give_same_message(self):
        _, e1 = auth.authenticate(self.conn, "analyst1", "wrong")
        _, e2 = auth.authenticate(self.conn, "nobody", "wrong")
        self.assertEqual(e1, e2)

    def test_lockout_after_repeated_failures(self):
        for _ in range(auth.MAX_FAILED_ATTEMPTS):
            auth.authenticate(self.conn, "approver1", "wrong")
        user, err = auth.authenticate(self.conn, "approver1", auth.DEMO_PASSWORD)
        self.assertIsNone(user)
        self.assertIn("locked", err.lower())

    def test_inactive_user_cannot_log_in(self):
        self.conn.execute("UPDATE users SET active=0 WHERE username='approver2'")
        user, _ = auth.authenticate(self.conn, "approver2", auth.DEMO_PASSWORD)
        self.assertIsNone(user)

    def test_chain_still_valid_after_auth_activity(self):
        auth.authenticate(self.conn, "analyst1", "wrong")
        auth.authenticate(self.conn, "analyst1", auth.DEMO_PASSWORD)
        self.assertEqual(audit.verify_chain(self.conn), (True, None))


class UnlockTests(DbTestCase):
    def setUp(self):
        super().setUp()
        auth.seed_demo_users(self.conn)
        for _ in range(auth.MAX_FAILED_ATTEMPTS):
            auth.authenticate(self.conn, "approver1", "wrong")

    def unlock(self, actor="supervisor1", role="supervisor", username="approver1",
               reason="Identity confirmed by phone."):
        return auth.unlock_account(self.conn, actor, role, username, reason)

    def test_locked_account_is_listed_and_can_sign_in_again_after_unlock(self):
        self.assertEqual([r["username"] for r in auth.locked_accounts(self.conn)], ["approver1"])
        self.assertIsNone(auth.authenticate(self.conn, "approver1", auth.DEMO_PASSWORD)[0])
        self.unlock()
        self.assertEqual(auth.locked_accounts(self.conn), [])
        user, err = auth.authenticate(self.conn, "approver1", auth.DEMO_PASSWORD)
        self.assertIsNone(err)
        self.assertEqual(user.username, "approver1")

    def test_unlock_is_audited_with_actor_target_and_reason(self):
        self.unlock()
        entry = next(r for r in audit.recent(self.conn, 10) if r["action"] == "account.unlocked")
        self.assertEqual((entry["actor"], entry["role"], entry["entity_type"], entry["entity_id"]),
                         ("supervisor1", "supervisor", "user", "approver1"))
        self.assertIn("Identity confirmed by phone.", entry["details"])
        self.assertEqual(audit.verify_chain(self.conn), (True, None))

    def test_only_a_supervisor_may_unlock_and_a_refusal_is_audited(self):
        for role in ("loan_analyst", "approver", "compliance_officer"):
            with self.assertRaises(PermissionError):
                self.unlock(actor="x", role=role)
        self.assertEqual(len(auth.locked_accounts(self.conn)), 1)
        self.assertEqual(self.conn.execute(
            "SELECT COUNT(*) FROM audit_log WHERE action='account.unlock.denied'").fetchone()[0], 3)

    def test_a_supervisor_cannot_unlock_their_own_account(self):
        for _ in range(auth.MAX_FAILED_ATTEMPTS):
            auth.authenticate(self.conn, "supervisor1", "wrong")
        with self.assertRaisesRegex(auth.UnlockError, "own account"):
            self.unlock(username="supervisor1")
        self.assertEqual(len(auth.locked_accounts(self.conn)), 2)

    def test_a_written_reason_without_identifiers_is_required(self):
        for bad in ("", "   ", "short", "Customer 3201234567890123 called"):
            with self.assertRaises(auth.UnlockError, msg=bad):
                self.unlock(reason=bad)
        self.assertEqual(len(auth.locked_accounts(self.conn)), 1)
        self.assertEqual(self.conn.execute(
            "SELECT COUNT(*) FROM audit_log WHERE action='account.unlocked'").fetchone()[0], 0)

    def test_only_locked_accounts_can_be_unlocked(self):
        with self.assertRaisesRegex(auth.UnlockError, "not locked"):
            self.unlock(username="analyst1")
        with self.assertRaisesRegex(auth.UnlockError, "Unknown"):
            self.unlock(username="nobody")

    def test_an_expired_lock_is_not_listed_as_locked(self):
        self.conn.execute("UPDATE users SET locked_until='2000-01-01T00:00:00+00:00' WHERE username='approver1'")
        self.assertEqual(auth.locked_accounts(self.conn), [])

    def test_unlock_does_not_change_the_password(self):
        before = self.conn.execute("SELECT password_hash FROM users WHERE username='approver1'").fetchone()[0]
        self.unlock()
        after = self.conn.execute("SELECT password_hash FROM users WHERE username='approver1'").fetchone()[0]
        self.assertEqual(before, after)


class AccessTests(unittest.TestCase):
    def test_every_role_has_permissions(self):
        for role in ROLES:
            self.assertTrue(PERMISSIONS[role])

    def test_segregation_of_duties_in_matrix(self):
        self.assertFalse(can("loan_analyst", "application.approve"))
        self.assertFalse(can("approver", "application.create"))
        self.assertFalse(can("loan_analyst", "audit.view"))
        self.assertEqual([r for r in ROLES if can(r, "account.unlock")], ["supervisor"])

    def test_unknown_role_has_nothing(self):
        self.assertFalse(can("intern", "application.view"))


if __name__ == "__main__":
    unittest.main()
