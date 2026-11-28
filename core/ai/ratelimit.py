"""Rate-limit guard for metered AI calls. Counters live in SQLite so every session and restart shares them.

A call is only made after `reserve()` succeeds. Requests per minute, input tokens per minute and requests per
day are all checked in one transaction. The daily counter is keyed by the Pacific-time calendar date, so it
resets at midnight Pacific (US daylight-saving rules, computed here because Windows has no time zone database).
"""
import math
import os
import sqlite3
import time
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone

# Very conservative until the real limits are entered (see README).
DEFAULT_RPM, DEFAULT_TPM, DEFAULT_RPD = 5, 10_000, 50
WINDOW_SECONDS = 60
TIMEOUT_DETAIL = "TimeoutError"  # what the adapter writes into the ledger when a request timed out


@dataclass(frozen=True)
class Limits:
    rpm: int = DEFAULT_RPM
    tpm: int = DEFAULT_TPM
    rpd: int = DEFAULT_RPD
    warnings: tuple = ()


def limits_from_env(env=None) -> Limits:
    """GEMINI_MAX_RPM / GEMINI_MAX_TPM / GEMINI_MAX_RPD. Missing or invalid values fall back to the safe default."""
    env = os.environ if env is None else env
    values, warnings = {}, []
    for field, var, default in (("rpm", "GEMINI_MAX_RPM", DEFAULT_RPM), ("tpm", "GEMINI_MAX_TPM", DEFAULT_TPM),
                                ("rpd", "GEMINI_MAX_RPD", DEFAULT_RPD)):
        raw = (env.get(var) or "").strip()
        if not raw:
            values[field] = default
            continue
        try:
            number = int(raw)
            if number < 1:
                raise ValueError
            values[field] = number
        except ValueError:
            values[field] = default
            warnings.append(f"{var} must be a whole number of at least 1; using the safe default {default:,}")
    return Limits(warnings=tuple(warnings), **values)


class LimitReached(Exception):
    """A limit would be exceeded, so no call was made."""

    def __init__(self, reason: str, message: str):
        super().__init__(message)
        self.reason = reason  # 'rpm', 'tpm' or 'rpd'


# ---- Pacific time ------------------------------------------------------------------------------

def _nth_sunday(year: int, month: int, n: int) -> int:
    first = date(year, month, 1)
    return 1 + (6 - first.weekday()) % 7 + 7 * (n - 1)


def pacific_offset_hours(now_utc: datetime) -> int:
    """-7 during US daylight time (second Sunday of March 2:00 to first Sunday of November 2:00), else -8."""
    y = now_utc.year
    starts = datetime(y, 3, _nth_sunday(y, 3, 2), 10, tzinfo=timezone.utc)  # 02:00 PST
    ends = datetime(y, 11, _nth_sunday(y, 11, 1), 9, tzinfo=timezone.utc)  # 02:00 PDT
    return -7 if starts <= now_utc < ends else -8


def pacific_day(now_utc: datetime) -> str:
    return (now_utc + timedelta(hours=pacific_offset_hours(now_utc))).date().isoformat()


def next_reset_utc(now_utc: datetime) -> datetime:
    """The next midnight Pacific, as a UTC time."""
    local = now_utc + timedelta(hours=pacific_offset_hours(now_utc))
    midnight_local = datetime(local.year, local.month, local.day, tzinfo=timezone.utc) + timedelta(days=1)
    guess = midnight_local - timedelta(hours=pacific_offset_hours(now_utc))
    return midnight_local - timedelta(hours=pacific_offset_hours(guess))


# ---- the guard ---------------------------------------------------------------------------------

def estimate_tokens(text: str) -> int:
    """Deliberately generous (about 3 characters per token) so the guard errs on the safe side."""
    return math.ceil(len(text) / 3) + 20


class RateLimitGuard:
    def __init__(self, conn: sqlite3.Connection, limits: Limits | None = None, clock=time.time):
        self.conn, self.limits, self.clock = conn, limits or limits_from_env(), clock

    def _now_utc(self) -> datetime:
        return datetime.fromtimestamp(self.clock(), timezone.utc)

    def reserve(self, kind: str, est_tokens: int) -> int:
        """Check all limits and record the call. Returns the ledger id, or raises LimitReached (nothing recorded)."""
        own = not self.conn.in_transaction
        if own:
            self.conn.execute("BEGIN IMMEDIATE")
        try:
            now = self.clock()
            day = pacific_day(self._now_utc())
            calls_min, tokens_min = self.conn.execute(
                "SELECT COUNT(*), COALESCE(SUM(COALESCE(input_tokens, est_tokens)), 0) FROM ai_calls WHERE ts > ?",
                (now - WINDOW_SECONDS,)).fetchone()
            calls_day = self.conn.execute("SELECT COUNT(*) FROM ai_calls WHERE day = ?", (day,)).fetchone()[0]

            denied = None
            if calls_day + 1 > self.limits.rpd:
                denied = ("rpd", f"daily limit of {self.limits.rpd:,} requests reached")
            elif calls_min + 1 > self.limits.rpm:
                denied = ("rpm", f"limit of {self.limits.rpm:,} requests per minute reached")
            elif tokens_min + est_tokens > self.limits.tpm:
                denied = ("tpm", f"limit of {self.limits.tpm:,} tokens per minute would be exceeded "
                                 f"({tokens_min:,} used + about {est_tokens:,} needed)")
            call_id = None
            if denied is None:
                call_id = self.conn.execute(
                    "INSERT INTO ai_calls (ts, day, kind, est_tokens, status) VALUES (?,?,?,?, 'sent')",
                    (now, day, kind, est_tokens)).lastrowid
            if own:
                self.conn.execute("COMMIT")
        except BaseException:
            if own:
                self.conn.execute("ROLLBACK")
            raise
        if denied:
            raise LimitReached(*denied)
        return call_id

    def finish(self, call_id: int, status: str, input_tokens=None, output_tokens=None, detail=None) -> None:
        self.conn.execute(
            "UPDATE ai_calls SET status=?, input_tokens=COALESCE(?, input_tokens), output_tokens=?, detail=? WHERE id=?",
            (status, input_tokens, output_tokens, (detail or "")[:300] or None, call_id))

    def usage(self) -> dict:
        now = self.clock()
        now_utc = self._now_utc()
        day = pacific_day(now_utc)
        calls_min, tokens_min = self.conn.execute(
            "SELECT COUNT(*), COALESCE(SUM(COALESCE(input_tokens, est_tokens)), 0) FROM ai_calls WHERE ts > ?",
            (now - WINDOW_SECONDS,)).fetchone()
        used_day = self.conn.execute("SELECT COUNT(*) FROM ai_calls WHERE day = ?", (day,)).fetchone()[0]
        last_error = self.conn.execute(
            "SELECT id, ts, status, detail FROM ai_calls WHERE status NOT IN ('sent','ok') ORDER BY id DESC LIMIT 1"
        ).fetchone()
        ok_since = (self.conn.execute("SELECT COUNT(*) FROM ai_calls WHERE status='ok' AND id > ?",
                                      (last_error["id"],)).fetchone()[0] if last_error else 0)
        today = {"ok": 0, "timed_out": 0, "failed": 0, "pending": 0}
        tokens_in = tokens_out = 0
        for r in self.conn.execute("SELECT status, detail, input_tokens, output_tokens FROM ai_calls WHERE day = ?",
                                   (day,)):
            if r["status"] == "ok":
                today["ok"] += 1
            elif r["status"] == "sent":
                today["pending"] += 1  # still running, or the app stopped before the call finished
            elif r["status"] == "network" and r["detail"] == TIMEOUT_DETAIL:
                today["timed_out"] += 1
            else:
                today["failed"] += 1
            tokens_in += r["input_tokens"] or 0  # only what Gemini reported; failed requests report nothing
            tokens_out += r["output_tokens"] or 0
        return {
            "day": day, "used_today": used_day, "limit_day": self.limits.rpd,
            "calls_last_minute": calls_min, "limit_minute": self.limits.rpm,
            "tokens_last_minute": tokens_min, "limit_tokens": self.limits.tpm,
            "resets_at_utc": next_reset_utc(now_utc).isoformat(timespec="minutes"),
            "last_problem": f"{last_error['status']}: {last_error['detail'] or ''}".strip(": ") if last_error else None,
            "last_problem_at": (datetime.fromtimestamp(last_error["ts"], timezone.utc).isoformat(timespec="seconds")
                                if last_error else None),  # when the request was sent
            "ok_since_problem": ok_since,
            "today": today, "tokens_in_today": tokens_in, "tokens_out_today": tokens_out,
            "warnings": list(self.limits.warnings),
        }
