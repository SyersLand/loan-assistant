"""Users, password hashing, login with lockout. All outcomes are written to the audit log."""
import hashlib
import hmac
import os
import sqlite3
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from core import audit
from core import policy_params as P
from core.access import ROLES, can
from core.ai.masking import PII_RUN
from core.db import transaction

MAX_FAILED_ATTEMPTS = 5
LOCK_MINUTES = 15
MIN_UNLOCK_REASON_LENGTH = 10

# Demo accounts for the local prototype only (synthetic users, no real credentials).
DEMO_PASSWORD = "demo1234"
DEMO_USERS = [
    ("analyst1", "Ayu Analyst", "loan_analyst"),
    ("approver1", "Budi Approver", "approver"),
    ("approver2", "Citra Approver", "approver"),
    ("approver3", "Gita Approver", "approver"),
    ("compliance1", "Dewi Compliance", "compliance_officer"),
    ("supervisor1", "Eko Supervisor", "supervisor"),
]


@dataclass(frozen=True)
class User:
    username: str
    display_name: str
    role: str


def _hash_password(password: str, salt: bytes) -> str:
    return hashlib.scrypt(password.encode("utf-8"), salt=salt, n=2**14, r=8, p=1).hex()


def create_user(conn: sqlite3.Connection, username: str, display_name: str, role: str, password: str,
                approval_limit: int | None = None) -> None:
    if role not in ROLES:
        raise ValueError(f"unknown role: {role}")
    salt = os.urandom(16)
    conn.execute(
        "INSERT INTO users (username, display_name, role, password_salt, password_hash, approval_limit)"
        " VALUES (?,?,?,?,?,?)",
        (username, display_name, role, salt.hex(), _hash_password(password, salt), approval_limit),
    )


def seed_demo_users(conn: sqlite3.Connection) -> None:
    """Idempotent: creates demo users that do not exist yet and gives a demo approver the limit it is missing."""
    for username, name, role in DEMO_USERS:
        if conn.execute("SELECT 1 FROM users WHERE username=?", (username,)).fetchone() is None:
            create_user(conn, username, name, role, DEMO_PASSWORD)
            audit.append(conn, "system", None, "user.seeded", "user", username, {"role": role})
    for username, limit in P.DEMO_APPROVAL_LIMITS.items():
        # fills a missing limit and replaces a previous demo default; a limit someone chose is never overwritten
        row = conn.execute("SELECT approval_limit FROM users WHERE username=? AND role='approver'", (username,)).fetchone()
        if row and (row["approval_limit"] is None or row["approval_limit"] in P.PREVIOUS_DEMO_APPROVAL_LIMITS.get(username, ())):
            conn.execute("UPDATE users SET approval_limit=? WHERE username=?", (limit, username))
            was = None if row["approval_limit"] is None else f"Rp {row['approval_limit']:,}"
            audit.append(conn, "system", None, "user.limit_set", "user", username,
                         {"approval_limit": f"Rp {limit:,}", "was": was})


def authenticate(conn: sqlite3.Connection, username: str, password: str) -> tuple[User | None, str | None]:
    """Return (user, None) on success or (None, message). Messages never reveal which part was wrong."""
    generic = "Invalid username or password."
    row = conn.execute("SELECT * FROM users WHERE username=?", (username,)).fetchone()

    if row is None:
        audit.append(conn, username or "(blank)", None, "login.failed", details={"reason": "unknown_user"})
        return None, generic

    now = datetime.now(timezone.utc)
    if row["locked_until"] and datetime.fromisoformat(row["locked_until"]) > now:
        audit.append(conn, username, row["role"], "login.blocked", "user", username, {"reason": "locked"})
        return None, f"Account locked after repeated failures. Try again in {LOCK_MINUTES} minutes."

    expected = row["password_hash"]
    given = _hash_password(password, bytes.fromhex(row["password_salt"]))
    if not row["active"] or not hmac.compare_digest(expected, given):
        attempts = row["failed_attempts"] + 1
        locked_until = None
        if attempts >= MAX_FAILED_ATTEMPTS:
            locked_until = (now + timedelta(minutes=LOCK_MINUTES)).isoformat()
            attempts = 0
        conn.execute(
            "UPDATE users SET failed_attempts=?, locked_until=? WHERE username=?",
            (attempts, locked_until, username),
        )
        reason = "inactive" if not row["active"] else "bad_password"
        audit.append(conn, username, row["role"], "login.failed", "user", username, {"reason": reason})
        if locked_until:
            audit.append(conn, username, row["role"], "account.locked", "user", username, {"minutes": LOCK_MINUTES})
        return None, generic

    conn.execute("UPDATE users SET failed_attempts=0, locked_until=NULL WHERE username=?", (username,))
    audit.append(conn, username, row["role"], "login.success", "user", username)
    return User(row["username"], row["display_name"], row["role"]), None


class UnlockError(Exception):
    """A rule stopped the unlock. The message is safe to show to the user."""


def locked_accounts(conn: sqlite3.Connection) -> list[sqlite3.Row]:
    """Accounts whose lockout has not expired yet, soonest to expire first."""
    now = datetime.now(timezone.utc)
    rows = conn.execute(
        "SELECT username, display_name, role, locked_until FROM users WHERE locked_until IS NOT NULL"
        " ORDER BY locked_until").fetchall()
    return [r for r in rows if datetime.fromisoformat(r["locked_until"]) > now]


def unlock_account(conn: sqlite3.Connection, actor: str, role: str, username: str, reason: str) -> None:
    """Supervisor override: clear the lockout of another user and reset the failed-attempt counter.

    The password is not touched. The reason is kept in the audit log, so it must not carry an identifier."""
    if not can(role, "account.unlock"):
        audit.append(conn, actor, role, "account.unlock.denied", "user", username, {"needs": "account.unlock"})
        raise PermissionError(f"role '{role}' may not unlock accounts")
    reason = (reason or "").strip()
    with transaction(conn):
        row = conn.execute("SELECT role, locked_until FROM users WHERE username=?", (username,)).fetchone()
        if row is None:
            raise UnlockError("Unknown user.")
        if username == actor:
            raise UnlockError("Segregation of duties: you cannot unlock your own account. "
                              f"The lock ends by itself after {LOCK_MINUTES} minutes.")
        if not row["locked_until"] or datetime.fromisoformat(row["locked_until"]) <= datetime.now(timezone.utc):
            raise UnlockError("This account is not locked.")
        if len(reason) < MIN_UNLOCK_REASON_LENGTH:
            raise UnlockError(f"A written reason of at least {MIN_UNLOCK_REASON_LENGTH} characters is required.")
        if PII_RUN.search(reason):
            raise UnlockError("The reason must not contain an ID or account number (it is kept in the audit log).")
        conn.execute("UPDATE users SET failed_attempts=0, locked_until=NULL WHERE username=?", (username,))
        audit.append(conn, actor, role, "account.unlocked", "user", username,
                     {"reason": reason, "was_locked_until": row["locked_until"], "user_role": row["role"]})
