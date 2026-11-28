"""Gemini adapter, rate-limit guard and cache. Every test uses a fake transport; urlopen is replaced by a
function that fails the test, so nothing here can reach the real API."""
import json
import re
import sqlite3
import tempfile
import threading
import unittest
import urllib.error
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock

from core import audit, db, seed
from core.ai import gemini, ratelimit
from core.ai.errors import NOTICE_LIMIT, NOTICE_UNAVAILABLE, AIUnavailable
from core.ai.guardrails import template_explanation
from core.ai.masking import LeakError
from core.ai.providers import MockProvider, get_provider
from core.ai.ratelimit import Limits, LimitReached, RateLimitGuard
from core.ai.service import ask_policy, explain_case, extract_documents

ROOT = Path(__file__).resolve().parent.parent
ANALYST = ("analyst1", "loan_analyst")
KEY = "test-key-0123456789abcdef"
ENV = {"GEMINI_API_KEY": KEY}
ASK = "When is a second approver needed?"


def utc(*args) -> float:
    return datetime(*args, tzinfo=timezone.utc).timestamp()


def reply(text, tokens_in=100, tokens_out=40, status="completed"):
    body = {"status": status, "steps": [{"type": "model_output", "content": [{"type": "text", "text": text}]}],
            "usage": {"total_input_tokens": tokens_in, "total_output_tokens": tokens_out}}
    return 200, json.dumps(body).encode()


class FakeTransport:
    """Records requests and plays back scripted replies (the last one repeats). An Exception is raised."""

    def __init__(self, *replies):
        self.replies, self.requests = list(replies), []

    def __call__(self, url, headers, body, timeout):
        self.requests.append({"url": url, "headers": headers, "body": json.loads(body)})
        item = self.replies.pop(0) if len(self.replies) > 1 else self.replies[0]
        if isinstance(item, Exception):
            raise item
        return item


class WellBehavedModel:
    """A transport that answers like a good model, using the mock's logic. mode: ok / down / junk."""

    def __init__(self, mode="ok"):
        self.mode, self.requests = mode, []

    def __call__(self, url, headers, body, timeout):
        payload = json.loads(body)
        self.requests.append(payload)
        if self.mode == "down":
            return 503, b"{}"
        if self.mode == "junk":
            return reply("I am sorry, I cannot help with that.")
        user = payload["input"]
        if user.startswith("Document type:"):
            doc_type = user.split("\n", 1)[0].split(": ", 1)[1]
            text = user.split("<document>\n", 1)[1].rsplit("\n</document>", 1)[0]
            return reply(json.dumps(MockProvider().extract_fields(doc_type, text)))
        if user.startswith("Facts (JSON):"):
            return reply(template_explanation(json.loads(user.split("Facts (JSON):\n", 1)[1])))
        return reply(user.split("Policy sections:\n", 1)[1].split("\n\n<question>", 1)[0])


class NoNetwork(unittest.TestCase):
    def setUp(self):
        patcher = mock.patch("urllib.request.urlopen", side_effect=AssertionError("network call attempted"))
        patcher.start()
        self.addCleanup(patcher.stop)


class MemoryDb(NoNetwork):
    def setUp(self):
        super().setUp()
        self.conn = db.connect(":memory:")
        db.init_schema(self.conn)
        self.addCleanup(self.conn.close)


class SeededDb(NoNetwork):
    def setUp(self):
        super().setUp()
        self._tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.conn = db.connect(Path(self._tmp.name) / "g.db")
        db.init_schema(self.conn)
        seed.seed_synthetic_data(self.conn)
        self.sleeps = []

    def tearDown(self):
        self.conn.close()
        self._tmp.cleanup()

    def provider(self, transport, **limits):
        return gemini.GeminiProvider(self.conn, env=ENV, transport=transport, sleep=self.sleeps.append,
                                     limits=Limits(**{"rpm": 100, "tpm": 1_000_000, "rpd": 1000, **limits}))

    def calls(self):
        return self.conn.execute("SELECT COUNT(*) FROM ai_calls").fetchone()[0]


# ---- limits ---------------------------------------------------------------------------------------

class LimitConfigTests(unittest.TestCase):
    def test_conservative_defaults_when_nothing_is_set(self):
        limits = ratelimit.limits_from_env({})
        self.assertEqual((limits.rpm, limits.rpd), (5, 50))
        self.assertGreater(limits.tpm, 0)
        self.assertEqual(limits.warnings, ())

    def test_limits_are_read_from_the_environment(self):
        limits = ratelimit.limits_from_env({"GEMINI_MAX_RPM": "12", "GEMINI_MAX_TPM": "90000", "GEMINI_MAX_RPD": "300"})
        self.assertEqual((limits.rpm, limits.tpm, limits.rpd), (12, 90_000, 300))

    def test_invalid_values_fall_back_to_the_safe_default_with_a_warning(self):
        for bad in ("abc", "0", "-5", "1.5"):
            limits = ratelimit.limits_from_env({"GEMINI_MAX_RPM": bad})
            self.assertEqual(limits.rpm, 5, bad)
            self.assertEqual(len(limits.warnings), 1, bad)
            self.assertIn("GEMINI_MAX_RPM", limits.warnings[0])


class TimeoutConfigTests(unittest.TestCase):
    def test_default_and_valid_values(self):
        self.assertEqual(gemini.timeout_from_env({}), (60, None))
        self.assertEqual(gemini.timeout_from_env({"GEMINI_TIMEOUT_SECONDS": "  "}), (60, None))
        self.assertEqual(gemini.timeout_from_env({"GEMINI_TIMEOUT_SECONDS": "90"}), (90.0, None))
        self.assertEqual(gemini.timeout_from_env({"GEMINI_TIMEOUT_SECONDS": "7.5"}), (7.5, None))

    def test_invalid_values_fall_back_to_the_default_with_a_warning(self):
        for bad in ("abc", "0", "-5", "301", "nan", "inf", "1e999"):
            seconds, warning = gemini.timeout_from_env({"GEMINI_TIMEOUT_SECONDS": bad})
            self.assertEqual(seconds, 60, bad)
            self.assertIn("GEMINI_TIMEOUT_SECONDS", warning)

    def test_the_provider_exposes_the_warning_for_the_status_panel(self):
        conn = db.connect(":memory:")
        db.init_schema(conn)
        self.addCleanup(conn.close)
        provider = gemini.GeminiProvider(conn, env={**ENV, "GEMINI_TIMEOUT_SECONDS": "soon"},
                                         transport=FakeTransport(reply("x")))
        self.assertEqual(provider.timeout, 60)
        self.assertEqual(len(provider.warnings), 1)


class PacificTimeTests(unittest.TestCase):
    def test_daylight_saving_switch_dates_in_2026(self):
        off = lambda *a: ratelimit.pacific_offset_hours(datetime(*a, tzinfo=timezone.utc))
        self.assertEqual(off(2026, 3, 8, 9, 59), -8)
        self.assertEqual(off(2026, 3, 8, 10, 0), -7)
        self.assertEqual(off(2026, 11, 1, 8, 59), -7)
        self.assertEqual(off(2026, 11, 1, 9, 0), -8)

    def test_day_changes_at_midnight_pacific_not_midnight_utc(self):
        day = lambda *a: ratelimit.pacific_day(datetime(*a, tzinfo=timezone.utc))
        self.assertEqual(day(2026, 10, 26, 6, 59), "2026-10-25")  # 23:59 PDT
        self.assertEqual(day(2026, 10, 26, 7, 0), "2026-10-26")  # 00:00 PDT
        self.assertEqual(day(2026, 12, 1, 7, 59), "2026-11-30")  # 23:59 PST
        self.assertEqual(day(2026, 12, 1, 8, 0), "2026-12-01")  # 00:00 PST

    def test_next_reset_is_the_following_midnight_pacific(self):
        nxt = lambda *a: ratelimit.next_reset_utc(datetime(*a, tzinfo=timezone.utc))
        self.assertEqual(nxt(2026, 10, 26, 12, 0), datetime(2026, 10, 27, 7, 0, tzinfo=timezone.utc))
        self.assertEqual(nxt(2026, 12, 1, 12, 0), datetime(2026, 12, 2, 8, 0, tzinfo=timezone.utc))
        self.assertEqual(nxt(2026, 10, 31, 12, 0), datetime(2026, 11, 1, 7, 0, tzinfo=timezone.utc))


class RateLimitGuardTests(MemoryDb):
    def guard(self, clock, **limits):
        return RateLimitGuard(self.conn, Limits(**{"rpm": 5, "tpm": 10_000, "rpd": 50, **limits}), clock=clock)

    def rows(self):
        return self.conn.execute("SELECT COUNT(*) FROM ai_calls").fetchone()[0]

    def test_the_sixth_request_in_a_minute_is_blocked_and_not_recorded(self):
        now = [utc(2026, 10, 26, 12, 0, 0)]
        guard = self.guard(lambda: now[0])
        for _ in range(5):
            guard.reserve("t", 10)
            now[0] += 1
        with self.assertRaises(LimitReached) as ctx:
            guard.reserve("t", 10)
        self.assertEqual(ctx.exception.reason, "rpm")
        self.assertEqual(self.rows(), 5)
        now[0] += 60
        guard.reserve("t", 10)  # the window has moved on
        self.assertEqual(self.rows(), 6)

    def test_daily_limit_blocks_until_midnight_pacific(self):
        now = [utc(2026, 10, 26, 6, 0, 0)]  # 23:00 PDT on the 25th
        guard = self.guard(lambda: now[0], rpd=3)
        for _ in range(3):
            guard.reserve("t", 10)
            now[0] += 61
        with self.assertRaises(LimitReached) as ctx:
            guard.reserve("t", 10)
        self.assertEqual(ctx.exception.reason, "rpd")
        self.assertEqual(guard.usage()["used_today"], 3)
        now[0] = utc(2026, 10, 26, 7, 0, 1)  # just after midnight Pacific
        guard.reserve("t", 10)
        self.assertEqual(guard.usage()["used_today"], 1)
        self.assertEqual(guard.usage()["day"], "2026-10-26")

    def test_token_limit_counts_estimated_input_tokens(self):
        now = [utc(2026, 10, 26, 12, 0, 0)]
        guard = self.guard(lambda: now[0], tpm=1000)
        guard.reserve("t", 600)
        with self.assertRaises(LimitReached) as ctx:
            guard.reserve("t", 600)
        self.assertEqual(ctx.exception.reason, "tpm")
        guard.reserve("t", 400)  # exactly at the limit is allowed
        with self.assertRaises(LimitReached):
            guard.reserve("t", 1)
        now[0] += 61
        guard.reserve("t", 900)

    def test_a_single_request_larger_than_the_token_limit_is_never_sent(self):
        with self.assertRaises(LimitReached):
            self.guard(lambda: utc(2026, 10, 26, 12), tpm=500).reserve("t", 501)
        self.assertEqual(self.rows(), 0)

    def test_actual_token_usage_replaces_the_estimate(self):
        now = [utc(2026, 10, 26, 12, 0, 0)]
        guard = self.guard(lambda: now[0], tpm=1000)
        call_id = guard.reserve("t", 900)
        guard.finish(call_id, "ok", input_tokens=100, output_tokens=20)
        self.assertEqual(guard.usage()["tokens_last_minute"], 100)
        guard.reserve("t", 800)

    def test_usage_splits_today_into_ok_failed_timed_out_and_unfinished_with_real_tokens(self):
        now = [utc(2026, 10, 26, 12, 0, 0)]
        guard = self.guard(lambda: now[0])
        for status, detail, tin, tout in (("ok", None, 241, 233), ("ok", None, 279, 32),
                                          ("network", "TimeoutError", None, None),
                                          ("network", "OSError", None, None), ("http_error", "HTTP 503", None, None),
                                          ("malformed", "reply is empty", 50, 0), (None, None, None, None)):
            call_id = guard.reserve("t", 10)
            if status:
                guard.finish(call_id, status, tin, tout, detail)
            now[0] += 100  # keep the per-minute window out of the way
        usage = guard.usage()
        self.assertEqual(usage["today"], {"ok": 2, "timed_out": 1, "failed": 3, "pending": 1})
        self.assertEqual(usage["used_today"], 7)
        self.assertEqual((usage["tokens_in_today"], usage["tokens_out_today"]), (241 + 279 + 50, 233 + 32))

    def test_usage_dates_the_last_failure_and_counts_the_successes_since(self):
        now = [utc(2026, 10, 26, 12, 0, 0)]
        guard = self.guard(lambda: now[0])
        self.assertIsNone(guard.usage()["last_problem"])
        guard.finish(guard.reserve("t", 10), "network", detail="TimeoutError")
        self.assertEqual(guard.usage()["ok_since_problem"], 0)
        now[0] += 100
        guard.finish(guard.reserve("t", 10), "ok", 5, 5)
        now[0] += 100
        usage = guard.usage()
        self.assertEqual(usage["last_problem"], "network: TimeoutError")
        self.assertEqual(usage["last_problem_at"], "2026-10-26T12:00:00+00:00")
        self.assertEqual(usage["ok_since_problem"], 1)

    def test_the_counters_are_shared_by_every_guard_on_the_same_database(self):
        now = lambda: utc(2026, 10, 26, 12)
        for _ in range(5):
            self.guard(now).reserve("t", 10)
        with self.assertRaises(LimitReached):
            self.guard(now).reserve("t", 10)  # a different session, same database

    def test_counters_cannot_be_rewritten_or_erased(self):
        self.guard(lambda: utc(2026, 10, 26, 12)).reserve("t", 10)
        for sql in ("DELETE FROM ai_calls", "UPDATE ai_calls SET ts = 0", "UPDATE ai_calls SET day = '2000-01-01'",
                    "UPDATE ai_calls SET est_tokens = 0"):
            with self.assertRaises(sqlite3.DatabaseError, msg=sql):
                self.conn.execute(sql)

    def test_a_blocked_request_inside_a_transaction_does_not_break_the_transaction(self):
        guard = self.guard(lambda: utc(2026, 10, 26, 12), rpd=1)
        with db.transaction(self.conn):
            guard.reserve("t", 10)
            with self.assertRaises(LimitReached):
                guard.reserve("t", 10)
        self.assertEqual(self.rows(), 1)


# ---- the adapter ----------------------------------------------------------------------------------

class GeminiAdapterTests(SeededDb):
    GOOD = json.dumps({"name": "x", "nik": "y", "date_of_birth": "d", "issue_date": "d", "valid_until": "d"})

    def test_a_missing_or_blank_key_is_an_error_that_names_the_variable(self):
        for env in ({}, {"GEMINI_API_KEY": "   "}):
            with self.assertRaises(RuntimeError) as ctx:
                gemini.GeminiProvider(self.conn, env=env, transport=FakeTransport(reply("x")))
            self.assertIn("GEMINI_API_KEY", str(ctx.exception))

    def test_model_defaults_and_can_be_changed_by_environment(self):
        self.assertEqual(self.provider(FakeTransport(reply("x"))).model, "gemini-3.8-flash")
        other = gemini.GeminiProvider(self.conn, env={**ENV, "GEMINI_MODEL": "gemini-3.6-flash"},
                                      transport=FakeTransport(reply("x")))
        self.assertEqual(other.model, "gemini-3.6-flash")
        self.assertEqual(other.name, "gemini:gemini-3.6-flash")

    def test_a_model_name_cannot_smuggle_in_other_characters(self):
        for bad in ("../x", "model name", "a" * 100, "x?key=1"):
            with self.assertRaises(RuntimeError, msg=bad):
                gemini.GeminiProvider(self.conn, env={**ENV, "GEMINI_MODEL": bad}, transport=FakeTransport(reply("x")))

    def test_get_provider_builds_the_adapter_from_the_environment(self):
        with mock.patch.dict("os.environ", ENV):
            self.assertIsInstance(get_provider("gemini", conn=self.conn), gemini.GeminiProvider)
        with self.assertRaises(ValueError):
            get_provider("gemini")  # needs the connection for its counters

    def test_request_shape_caps_output_sets_low_thinking_and_keeps_the_key_in_the_header_only(self):
        transport = FakeTransport(reply("A short answer."))
        self.provider(transport).complete("system text", "user text")
        sent = transport.requests[0]
        self.assertEqual(sent["url"], "https://generativelanguage.googleapis.com/v1beta/interactions")
        self.assertEqual(sent["headers"]["x-goog-api-key"], KEY)
        body = sent["body"]
        self.assertEqual(body["model"], "gemini-3.8-flash")
        self.assertEqual(body["generation_config"], {"max_output_tokens": 1024, "thinking_level": "low"})
        self.assertIs(body["store"], False)
        self.assertNotIn(KEY, json.dumps(body))

    def test_no_sampling_parameters_are_sent_for_any_kind_of_request(self):
        """Gemini 3.6+ ignores temperature, top_p and top_k (and a future model may reject them), so none is sent."""
        transport = FakeTransport(reply("A short answer."))
        provider = self.provider(transport)
        provider.complete("system text", "user text")
        provider.explain({"loan_id": "L1", "flags": [], "applicant": "x"})
        provider.answer_policy("What is the DSR limit?", [])
        self.assertGreaterEqual(len(transport.requests), 3)

        def keys(value):
            if isinstance(value, dict):
                for k, v in value.items():
                    yield k
                    yield from keys(v)
            elif isinstance(value, list):
                for v in value:
                    yield from keys(v)

        for sent in transport.requests:
            found = set(keys(sent["body"]))
            self.assertFalse(found & {"temperature", "top_p", "top_k"}, found)
            self.assertEqual(set(sent["body"]["generation_config"]), {"max_output_tokens", "thinking_level"})

    def test_the_adapter_source_sets_no_sampling_parameter(self):
        import re
        source = Path(gemini.__file__).read_text(encoding="utf-8")
        code = "\n".join(line for line in source.splitlines() if not line.lstrip().startswith("#"))
        code = re.sub(r'"""[\s\S]*?"""', "", code)  # the module docstring explains why; code must not set them
        self.assertNotRegex(code, r"(?i)temperature|top_p|top_k")

    def test_the_key_never_appears_in_repr_errors_ledger_or_audit_log(self):
        provider = self.provider(FakeTransport(RuntimeError(f"connection failed for key {KEY}")))
        self.assertNotIn(KEY, repr(provider))
        with self.assertRaises(AIUnavailable) as ctx:
            provider.complete("s", "u")
        self.assertNotIn(KEY, str(ctx.exception))
        extract_documents(self.conn, provider, "L001", *ANALYST)
        for table, column in (("ai_calls", "detail"), ("audit_log", "details"), ("ai_outputs", "text"),
                              ("ai_cache", "value"), ("extractions", "problems")):
            for (value,) in self.conn.execute(f"SELECT {column} FROM {table}"):
                self.assertNotIn(KEY, value or "", table)

    def test_good_extraction_passes_with_or_without_a_code_fence(self):
        for text in (self.GOOD, f"```json\n{self.GOOD}\n```"):
            provider = self.provider(FakeTransport(reply(text)))
            self.assertEqual(provider.extract_fields("national_id", "NIK: [NIK_1]")["nik"], "y")

    def test_malformed_output_is_retried_once_after_a_wait_then_accepted(self):
        transport = FakeTransport(reply("not json"), reply(self.GOOD))
        provider = self.provider(transport)
        self.assertEqual(provider.extract_fields("national_id", "t")["name"], "x")
        self.assertEqual(len(transport.requests), 2)
        self.assertEqual(self.sleeps, [gemini.RETRY_WAIT_SECONDS])

    def test_malformed_twice_gives_up_after_exactly_two_requests(self):
        transport = FakeTransport(reply("not json"))
        provider = self.provider(transport)
        with self.assertRaises(AIUnavailable):
            provider.extract_fields("national_id", "t")
        self.assertEqual(len(transport.requests), 2)
        self.assertEqual(len(self.sleeps), 1)
        self.assertEqual(self.calls(), 2)

    def test_strict_format_rejects_wrong_keys_and_types(self):
        schema = {"name": "x", "nik": "y", "date_of_birth": "d", "issue_date": "d", "valid_until": "d"}
        bad_cases = {
            "extra key": {**schema, "religion": "z"},
            "missing key": {k: v for k, v in schema.items() if k != "nik"},
            "number for text": {**schema, "name": 5},
            "list": [schema],
        }
        for label, payload in bad_cases.items():
            with self.assertRaises(gemini.MalformedOutput, msg=label):
                gemini.parse_extraction("national_id", json.dumps(payload))
        pay = {"employer": "e", "name": "n", "period": "2026-09", "gross_income": 1, "net_income": 1, "issue_date": "d"}
        gemini.parse_extraction("payslip", json.dumps(pay))
        for bad in ("5", True, 5.5, None):
            with self.assertRaises(gemini.MalformedOutput, msg=repr(bad)):
                gemini.parse_extraction("payslip", json.dumps({**pay, "gross_income": bad}))

    def test_text_replies_must_be_non_empty_plain_and_not_huge(self):
        for bad in ("", "   ", "```code```", "x" * 5000):
            with self.assertRaises(gemini.MalformedOutput, msg=bad[:10]):
                gemini.parse_text(bad)
        self.assertEqual(gemini.parse_text("  fine  "), "fine")

    def test_an_incomplete_interaction_counts_as_malformed(self):
        transport = FakeTransport(reply("cut off", status="incomplete"))
        with self.assertRaises(AIUnavailable):
            self.provider(transport).explain({"x": 1})
        self.assertEqual(len(transport.requests), 2)

    def test_server_errors_and_rate_limit_replies_are_retried_once(self):
        for status in (429, 500, 503):
            transport = FakeTransport((status, b"{}"), reply("fine"))
            self.assertEqual(self.provider(transport).complete("s", "u"), "fine", status)
            self.assertEqual(len(transport.requests), 2, status)

    def test_client_errors_are_not_retried(self):
        for status in (400, 401, 403, 404):
            transport = FakeTransport((status, b"{}"))
            with self.assertRaises(AIUnavailable, msg=status):
                self.provider(transport).complete("s", "u")
            self.assertEqual(len(transport.requests), 1, status)

    def test_timeouts_are_retried_once_then_reported_without_their_message(self):
        for error in (TimeoutError("secret detail"), urllib.error.URLError(TimeoutError("secret detail"))):
            transport = FakeTransport(error)
            with self.assertRaises(AIUnavailable) as ctx:
                self.provider(transport).complete("s", "u")
            self.assertEqual(len(transport.requests), 2, error)
            self.assertNotIn("secret detail", str(ctx.exception))
        details = {r[0] for r in self.conn.execute("SELECT detail FROM ai_calls")}
        self.assertEqual(details, {"TimeoutError"})  # a wrapped timeout is recorded as a timeout too

    def test_other_network_errors_are_not_retried(self):
        for error in (OSError("secret detail"), ConnectionRefusedError("x"), urllib.error.URLError("dns")):
            transport = FakeTransport(error)
            with self.assertRaises(AIUnavailable, msg=repr(error)) as ctx:
                self.provider(transport).complete("s", "u")
            self.assertEqual(len(transport.requests), 1, error)
            self.assertNotIn("secret detail", str(ctx.exception))
        self.assertEqual(self.sleeps, [])

    def test_a_timeout_followed_by_a_good_reply_succeeds_after_the_wait(self):
        transport = FakeTransport(TimeoutError(), reply("fine"))
        self.assertEqual(self.provider(transport).complete("s", "u"), "fine")
        self.assertEqual((len(transport.requests), self.sleeps), (2, [gemini.RETRY_WAIT_SECONDS]))

    def test_the_request_timeout_defaults_to_60_seconds_and_follows_the_environment(self):
        seen = []

        def transport(url, headers, body, timeout):
            seen.append(timeout)
            return reply("fine")
        self.provider(transport).complete("s", "u")
        gemini.GeminiProvider(self.conn, env={**ENV, "GEMINI_TIMEOUT_SECONDS": "90"}, transport=transport,
                              limits=Limits(rpm=100, tpm=1_000_000, rpd=1000)).complete("s", "u2")
        self.assertEqual(seen, [60, 90])

    def test_the_retry_goes_through_the_guard_too(self):
        transport = FakeTransport(reply("not json"), reply(self.GOOD))
        provider = self.provider(transport, rpm=1)
        with self.assertRaises(LimitReached):
            provider.extract_fields("national_id", "t")
        self.assertEqual(len(transport.requests), 1)  # the retry was refused before any request

    def test_real_token_usage_is_recorded_in_the_ledger(self):
        self.provider(FakeTransport(reply("fine", tokens_in=321, tokens_out=45))).complete("s", "u")
        row = self.conn.execute("SELECT status, input_tokens, output_tokens FROM ai_calls").fetchone()
        self.assertEqual(tuple(row), ("ok", 321, 45))

    def test_unmasked_identifiers_are_stopped_before_any_request_or_ledger_entry(self):
        transport = FakeTransport(reply("x"))
        provider = self.provider(transport)
        with self.assertRaises(LeakError):
            provider.complete("s", "customer 3171234567890001 asks")
        with self.assertRaises(LeakError):
            provider.explain({"account": "1234567890123"})
        self.assertEqual((len(transport.requests), self.calls()), (0, 0))

    def test_no_real_connection_is_ever_opened_by_these_tests(self):
        self.provider(FakeTransport(reply("fine"))).complete("s", "u")  # urlopen is patched to fail the test

    def test_no_google_style_key_is_written_in_the_source(self):
        pattern = re.compile(r"AIza[0-9A-Za-z_-]{30,}")
        for path in ROOT.rglob("*"):
            if path.suffix in (".py", ".md", ".toml", ".txt") and "venv" not in path.parts:
                self.assertIsNone(pattern.search(path.read_text(encoding="utf-8", errors="ignore")), path)


# ---- the same request sent twice at once -------------------------------------------------------------

class Slow:
    """A transport that holds every request until the test releases it."""

    def __init__(self, *replies):
        self.started, self.release, self.requests, self.replies = threading.Event(), threading.Event(), 0, replies

    def __call__(self, url, headers, body, timeout):
        self.requests += 1
        self.started.set()
        self.release.wait(10)
        item = self.replies[min(self.requests, len(self.replies)) - 1]
        if isinstance(item, Exception):
            raise item
        return item


class SingleFlightTests(SeededDb):
    """Two browser tabs (or a refresh) can send the same question while the first is still waiting."""

    def run_pair(self, transport, second_is_identical=True):
        """Start one request, hold it inside the transport, start another, then let both finish."""
        path = Path(self._tmp.name) / "g.db"
        outcome = []

        def ask(user):
            conn = db.connect(path)  # each thread, like each browser session, has its own connection
            try:
                provider = gemini.GeminiProvider(conn, env=ENV, transport=transport,
                                                 limits=Limits(rpm=100, tpm=1_000_000, rpd=1000), sleep=lambda s: None)
                outcome.append(("ok", provider.complete("s", user)))
            except Exception as exc:
                outcome.append(("error", type(exc).__name__))
            finally:
                conn.close()

        first = threading.Thread(target=ask, args=("question",))
        first.start()
        self.assertTrue(transport.started.wait(5), "the first request never reached the transport")
        second = threading.Thread(target=ask, args=("question" if second_is_identical else "another question",))
        second.start()
        if second_is_identical:
            for _ in range(500):  # wait until the second caller is registered as waiting for the first
                if any(f.waiters for f in list(gemini._INFLIGHT.values())):
                    break
                threading.Event().wait(0.01)
            else:
                self.fail("the second caller never started waiting")
        transport.release.set()
        first.join(10)
        second.join(10)
        return outcome

    def test_the_same_request_in_flight_twice_is_sent_once_and_both_callers_get_the_answer(self):
        transport = Slow(reply("one answer"))
        outcome = self.run_pair(transport)
        self.assertEqual(sorted(outcome), [("ok", "one answer"), ("ok", "one answer")])
        self.assertEqual(transport.requests, 1)
        self.assertEqual(self.calls(), 1)  # the waiting caller used none of the limits
        self.assertEqual(gemini._INFLIGHT, {})

    def test_a_failure_is_shared_and_does_not_double_the_requests(self):
        transport = Slow((503, b"{}"))
        outcome = self.run_pair(transport)
        self.assertEqual(outcome, [("error", "AIUnavailable"), ("error", "AIUnavailable")])
        self.assertEqual(transport.requests, 2)  # one request and its one retry, for both callers together
        self.assertEqual(self.calls(), 2)
        self.assertEqual(gemini._INFLIGHT, {})

    def test_different_requests_are_not_merged(self):
        transport = Slow(reply("a"), reply("b"))
        outcome = self.run_pair(transport, second_is_identical=False)
        self.assertEqual(sorted(o[0] for o in outcome), ["ok", "ok"])
        self.assertEqual(transport.requests, 2)

    def test_asking_again_after_the_first_finished_sends_a_new_request(self):
        transport = FakeTransport(reply("one"), reply("two"))
        provider = self.provider(transport)
        self.assertEqual((provider.complete("s", "u"), provider.complete("s", "u")), ("one", "two"))
        self.assertEqual(len(transport.requests), 2)


# ---- the service layer: fallback, notices, cache ----------------------------------------------------

class ServiceFallbackTests(SeededDb):
    def test_a_good_model_extracts_every_document_and_the_rules_agree(self):
        model = WellBehavedModel()
        outcomes = extract_documents(self.conn, self.provider(model), "L013", *ANALYST)
        self.assertTrue(all(o.status == "ok" and o.notice is None and not o.cached for o in outcomes))
        self.assertEqual(len(model.requests), len(outcomes))
        self.assertTrue(all(o.engine.startswith("gemini:") for o in outcomes))

    def test_only_masked_text_is_sent_to_the_model(self):
        model = WellBehavedModel()
        extract_documents(self.conn, self.provider(model), "L001", *ANALYST)
        sent = "\n".join(r["input"] for r in model.requests)
        nik = self.conn.execute("SELECT national_id FROM applicants WHERE id = (SELECT applicant_id FROM applications "
                                "WHERE id='L001')").fetchone()["national_id"]
        self.assertNotIn(nik, sent)
        self.assertIn("[NIK_1]", sent)

    def test_limit_reached_makes_no_request_and_uses_the_template_with_a_notice(self):
        model = WellBehavedModel()
        provider = self.provider(model, rpd=1)
        provider.guard.reserve("setup", 1)  # today's single request is already used
        outcomes = extract_documents(self.conn, provider, "L001", *ANALYST)
        self.assertEqual(model.requests, [])
        self.assertTrue(all(o.status == "ok" and o.notice == NOTICE_LIMIT and o.engine == "mock-1" for o in outcomes))
        self.assertEqual(NOTICE_LIMIT, "AI limit reached, using template")

    def test_a_limit_hit_part_way_switches_the_remaining_documents_without_more_attempts(self):
        model = WellBehavedModel()
        provider = self.provider(model, rpm=2)
        outcomes = extract_documents(self.conn, provider, "L001", *ANALYST)  # four documents
        self.assertEqual([o.engine.split(":")[0] for o in outcomes], ["gemini", "gemini", "mock-1", "mock-1"])
        self.assertEqual(len(model.requests), 2)
        self.assertEqual(self.calls(), 2)  # the refused attempt was not counted as a request
        self.assertEqual(sum(1 for o in outcomes if o.notice == NOTICE_LIMIT), 2)

    def test_unavailable_model_falls_back_after_one_retry_and_stops_trying(self):
        model = WellBehavedModel("down")
        outcomes = extract_documents(self.conn, self.provider(model), "L001", *ANALYST)
        self.assertEqual(len(model.requests), 2)  # first document: request + one retry. Then no more.
        self.assertTrue(all(o.status == "ok" and o.notice == NOTICE_UNAVAILABLE for o in outcomes))
        self.assertEqual(NOTICE_UNAVAILABLE, "AI unavailable, using template")

    def test_model_text_that_is_not_json_falls_back_for_extraction(self):
        outcomes = extract_documents(self.conn, self.provider(WellBehavedModel("junk")), "L001", *ANALYST)
        self.assertTrue(all(o.notice == NOTICE_UNAVAILABLE and o.status == "ok" for o in outcomes))

    def test_extraction_results_are_cached_per_application_and_document(self):
        model = WellBehavedModel()
        provider = self.provider(model)
        first = extract_documents(self.conn, provider, "L001", *ANALYST)
        used = len(model.requests)
        again = extract_documents(self.conn, provider, "L001", *ANALYST)
        self.assertEqual(len(model.requests), used)  # nothing new was sent
        self.assertTrue(all(o.cached for o in again) and not any(o.cached for o in first))
        self.assertEqual([o.fields for o in first], [o.fields for o in again])
        extract_documents(self.conn, provider, "L002", *ANALYST)  # a different application is not a cache hit
        self.assertGreater(len(model.requests), used)

    def test_cache_hits_still_work_after_the_limits_are_used_up(self):
        model = WellBehavedModel()
        provider = self.provider(model, rpd=4)
        extract_documents(self.conn, provider, "L001", *ANALYST)  # uses all four
        again = extract_documents(self.conn, provider, "L001", *ANALYST)
        self.assertTrue(all(o.cached and o.notice is None for o in again))

    def test_changing_the_document_text_is_not_a_cache_hit(self):
        model = WellBehavedModel()
        provider = self.provider(model)
        extract_documents(self.conn, provider, "L001", *ANALYST)
        used = len(model.requests)
        self.conn.execute("UPDATE documents SET raw_text = raw_text || ' ' WHERE application_id='L001' "
                          "AND doc_type='payslip'")
        extract_documents(self.conn, provider, "L001", *ANALYST)
        self.assertEqual(len(model.requests), used + 1)

    def test_fallback_output_is_never_cached(self):
        extract_documents(self.conn, self.provider(WellBehavedModel("down")), "L001", *ANALYST)
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM ai_cache").fetchone()[0], 0)

    def test_explanation_is_cached_and_re_running_the_same_case_makes_no_call(self):
        from core import checks
        checks.run_checks(self.conn, "L013", *ANALYST)
        model = WellBehavedModel()
        provider = self.provider(model)
        first = explain_case(self.conn, provider, "L013", *ANALYST)
        self.assertEqual((first.source, first.cached, first.notice), ("provider", False, None))
        checks.run_checks(self.conn, "L013", *ANALYST)  # same results, new run
        second = explain_case(self.conn, provider, "L013", *ANALYST)
        self.assertEqual((second.source, second.cached), ("provider", True))
        self.assertEqual(len(model.requests), 1)

    def test_explanation_limit_reached_shows_the_template_and_the_notice(self):
        from core import checks
        checks.run_checks(self.conn, "L013", *ANALYST)
        provider = self.provider(WellBehavedModel(), rpd=1)
        provider.guard.reserve("setup", 1)
        result = explain_case(self.conn, provider, "L013", *ANALYST)
        self.assertEqual((result.source, result.notice), ("fallback", NOTICE_LIMIT))
        self.assertIn("CR_DSR_HIGH", result.text)
        self.assertEqual(self.calls(), 1)

    def test_explanation_with_unavailable_model_shows_the_template_and_the_notice(self):
        from core import checks
        checks.run_checks(self.conn, "L013", *ANALYST)
        result = explain_case(self.conn, self.provider(WellBehavedModel("down")), "L013", *ANALYST)
        self.assertEqual((result.source, result.notice), ("fallback", NOTICE_UNAVAILABLE))

    def test_a_model_that_makes_things_up_is_replaced_by_the_template_and_not_cached(self):
        from core import checks
        checks.run_checks(self.conn, "L013", *ANALYST)
        provider = self.provider(FakeTransport(reply("AML_PEP applies. I recommend rejecting this loan.")))
        result = explain_case(self.conn, provider, "L013", *ANALYST)
        self.assertEqual(result.source, "fallback")
        self.assertIsNone(result.notice)  # the model answered; the safety check rejected it
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM ai_cache").fetchone()[0], 0)

    def test_policy_answers_use_the_model_then_the_cache_then_the_policy_text(self):
        model = WellBehavedModel()
        provider = self.provider(model)
        first = ask_policy(self.conn, provider, ASK, *ANALYST)
        again = ask_policy(self.conn, provider, ASK, *ANALYST)
        self.assertEqual((first.status, first.cached, again.cached), ("answered", False, True))
        self.assertEqual(len(model.requests), 1)
        down = ask_policy(self.conn, self.provider(WellBehavedModel("down")), "What is the DSR limit?", *ANALYST)
        self.assertEqual((down.status, down.notice), ("answered", NOTICE_UNAVAILABLE))
        self.assertIn("CR-1", down.citations)

    def test_a_refused_request_is_audited_and_the_screen_text_names_the_limit(self):
        from core import checks
        checks.run_checks(self.conn, "L013", *ANALYST)
        provider = self.provider(WellBehavedModel(), rpd=1)
        provider.guard.reserve("setup", 1)
        answer = ask_policy(self.conn, provider, ASK, *ANALYST)
        explanation = explain_case(self.conn, provider, "L013", *ANALYST)
        outcomes = extract_documents(self.conn, provider, "L001", *ANALYST)
        for notice, detail in ((answer.notice, answer.notice_detail), (explanation.notice, explanation.notice_detail),
                               (outcomes[0].notice, outcomes[0].notice_detail)):
            self.assertEqual(notice, NOTICE_LIMIT)  # the required wording is unchanged
            self.assertEqual(detail, "daily limit of 1 requests reached")
        self.assertEqual(self.calls(), 1)  # refused requests are not in the usage ledger
        rows = [(r["entity_type"], r["entity_id"], json.loads(r["details"])) for r in self.conn.execute(
            "SELECT * FROM audit_log WHERE action='ai.limit_blocked' ORDER BY id")]
        self.assertEqual([r[2]["kind"] for r in rows], ["policy", "explain", "extract"])  # one per refused feature call
        self.assertEqual([r[1] for r in rows], [None, "L013", "L001"])
        self.assertTrue(all(r[2]["reason"] == "rpd" and r[2]["detail"] == "daily limit of 1 requests reached"
                            for r in rows))
        self.assertEqual(audit.verify_chain(self.conn), (True, None))

    def test_an_unavailable_model_is_not_recorded_as_a_limit_refusal(self):
        answer = ask_policy(self.conn, self.provider(WellBehavedModel("down")), ASK, *ANALYST)
        self.assertEqual((answer.notice, answer.notice_detail), (NOTICE_UNAVAILABLE, None))
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM audit_log WHERE action='ai.limit_blocked'"
                                           ).fetchone()[0], 0)

    def test_audit_entries_record_notice_and_cache_use_but_no_text(self):
        provider = self.provider(WellBehavedModel())
        extract_documents(self.conn, provider, "L001", *ANALYST)
        extract_documents(self.conn, provider, "L001", *ANALYST)
        last = self.conn.execute("SELECT details FROM audit_log WHERE action='ai.extract' ORDER BY id DESC LIMIT 1"
                                 ).fetchone()["details"]
        details = json.loads(last)
        self.assertEqual(len(details["cached"]), 4)
        self.assertEqual(audit.verify_chain(self.conn), (True, None))

    def test_mock_provider_behaviour_is_unchanged(self):
        outcomes = extract_documents(self.conn, MockProvider(), "L001", *ANALYST)
        self.assertTrue(all(o.engine == "mock-1" and not o.cached and o.notice is None for o in outcomes))
        self.assertEqual(self.calls(), 0)
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM ai_cache").fetchone()[0], 0)


if __name__ == "__main__":
    unittest.main()
