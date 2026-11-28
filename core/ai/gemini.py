"""Google Gemini adapter (standard, non-batch Interactions API) behind the same Provider interface.

Safety properties, each covered by tests that use a fake transport and never touch the network:
- The key comes only from GEMINI_API_KEY and is sent only in the x-goog-api-key header; it is never stored,
  logged or placed in an error message. The model name comes from GEMINI_MODEL.
- Prompts are masked and PII-checked by the service, and checked again here before sending.
- Every request first passes the rate-limit guard (requests/minute, estimated tokens/minute, requests/day).
  When a limit would be exceeded no request is made and LimitReached is raised.
- Output is validated against the expected format. A timeout, an HTTP 429 or 5xx reply, or malformed output is
  retried at most once after a short wait (the retry is a real request, so it passes the guard again); then
  AIUnavailable is raised. Other failures (for example HTTP 400/401/403 or a refused connection) are not retried.
- The same request sent twice at the same time (two tabs, a page refresh) is sent once: the second caller waits
  for the first and shares its outcome, so duplicates cannot use up the per-minute limit.
- Output is capped (max_output_tokens) and thinking is set to low.
- No temperature, top_p or top_k is sent, on purpose: Google's pages for Gemini 3.6 and 3.8 say these are
  deprecated and ignored (and that future models may answer HTTP 400), and the Interactions API reference lists
  no such field in generation_config. Repeatable output comes from the strict prompts, the low thinking level,
  the token cap and the output validation, not from a sampling setting. A test pins this.
"""
import copy
import hashlib
import json
import math
import os
import re
import socket
import threading
import time
import urllib.error
import urllib.request

from core.ai import prompts, ratelimit
from core.ai.errors import AIUnavailable, MalformedOutput
from core.ai.guardrails import EXTRACTION_SCHEMA
from core.ai.masking import assert_no_pii
from core.ai.providers import LLMBackedProvider

API_KEY_VAR = "GEMINI_API_KEY"
MODEL_VAR = "GEMINI_MODEL"
DEFAULT_MODEL = "gemini-3.8-flash"
ENDPOINT = "https://generativelanguage.googleapis.com/v1beta/interactions"
MAX_OUTPUT_TOKENS = 1024  # includes thinking tokens
THINKING_LEVEL = "low"
TIMEOUT_VAR = "GEMINI_TIMEOUT_SECONDS"
DEFAULT_TIMEOUT_SECONDS = 60
MIN_TIMEOUT_SECONDS, MAX_TIMEOUT_SECONDS = 1, 300
RETRY_WAIT_SECONDS = 2.0
MAX_REPLY_CHARS = 3000
_MODEL_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")


def timeout_from_env(env=None) -> tuple[float, str | None]:
    """(seconds, warning). GEMINI_TIMEOUT_SECONDS applies to each connect and read of one request, not to the whole
    call. Missing means the default; an invalid or out-of-range value falls back to it with a warning."""
    env = os.environ if env is None else env
    raw = (env.get(TIMEOUT_VAR) or "").strip()
    if not raw:
        return DEFAULT_TIMEOUT_SECONDS, None
    try:
        seconds = float(raw)
        if not (math.isfinite(seconds) and MIN_TIMEOUT_SECONDS <= seconds <= MAX_TIMEOUT_SECONDS):
            raise ValueError
    except ValueError:
        return DEFAULT_TIMEOUT_SECONDS, (f"{TIMEOUT_VAR} must be a number between {MIN_TIMEOUT_SECONDS} and "
                                         f"{MAX_TIMEOUT_SECONDS}; using the default {DEFAULT_TIMEOUT_SECONDS}")
    return seconds, None


def _is_timeout(exc: Exception) -> bool:
    if isinstance(exc, (TimeoutError, socket.timeout)):
        return True
    return isinstance(exc, urllib.error.URLError) and isinstance(exc.reason, (TimeoutError, socket.timeout))


class _Flight:
    """One request in progress. Callers that ask the same thing meanwhile wait for it instead of sending their own."""

    def __init__(self):
        self.done = threading.Event()
        self.value, self.error, self.waiters = None, None, 0


_INFLIGHT: dict[str, _Flight] = {}  # shared by every provider object in this process (all browser sessions)
_INFLIGHT_LOCK = threading.Lock()


class _CallFailed(Exception):
    def __init__(self, status: str, detail: str, retryable: bool):
        super().__init__(detail)
        self.status, self.detail, self.retryable = status, detail, retryable


def urllib_transport(url: str, headers: dict, body: bytes, timeout: float) -> tuple[int, bytes]:
    """The only place that touches the network. Returns (HTTP status, body)."""
    request = urllib.request.Request(url, data=body, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:  # noqa: S310 (fixed https URL)
            return response.status, response.read()
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read()


# ---- strict output formats ---------------------------------------------------------------------

def parse_extraction(doc_type: str, text: str) -> dict:
    body = re.sub(r"^```(?:json)?\s*|\s*```$", "", text.strip())
    try:
        obj = json.loads(body)
    except ValueError:
        raise MalformedOutput("reply is not valid JSON") from None
    schema = EXTRACTION_SCHEMA[doc_type]
    if not isinstance(obj, dict) or set(obj) != set(schema):
        raise MalformedOutput("JSON keys differ from the expected fields")
    for key, kind in schema.items():
        value = obj[key]
        if kind is int and (isinstance(value, bool) or not isinstance(value, int)):
            raise MalformedOutput(f"field {key} is not a whole number")
        if kind is str and not isinstance(value, str):
            raise MalformedOutput(f"field {key} is not text")
    return obj


def parse_text(text: str) -> str:
    text = text.strip()
    if not text:
        raise MalformedOutput("reply is empty")
    if len(text) > MAX_REPLY_CHARS:
        raise MalformedOutput("reply is too long")
    if "```" in text:
        raise MalformedOutput("reply contains a code block")
    return text


class GeminiProvider(LLMBackedProvider):
    cacheable = True  # the service caches validated results for providers that cost money

    def __init__(self, conn, env=None, transport=None, sleep=time.sleep, clock=time.time, limits=None):
        env = os.environ if env is None else env
        self._key = (env.get(API_KEY_VAR) or "").strip()
        if not self._key:
            raise RuntimeError(f"Environment variable {API_KEY_VAR} is not set. Keys are never read from files or code.")
        self.model = (env.get(MODEL_VAR) or "").strip() or DEFAULT_MODEL
        if not _MODEL_NAME.match(self.model):
            raise RuntimeError(f"{MODEL_VAR} is not a valid model name.")
        self.name = f"gemini:{self.model}"
        self.timeout, timeout_warning = timeout_from_env(env)
        self.warnings = (timeout_warning,) if timeout_warning else ()
        self.guard = ratelimit.RateLimitGuard(conn, limits or ratelimit.limits_from_env(env), clock)
        self._transport = transport or urllib_transport
        self._sleep = sleep

    def __repr__(self):  # never show the key, even in a traceback or debug print
        return f"GeminiProvider(model={self.model!r})"

    # ---- one HTTP request ------------------------------------------------------------------
    def _request(self, system: str, user: str) -> tuple[str, int | None, int | None]:
        payload = {
            "model": self.model, "input": user, "system_instruction": system, "store": False,
            "generation_config": {"max_output_tokens": MAX_OUTPUT_TOKENS, "thinking_level": THINKING_LEVEL},
        }
        headers = {"x-goog-api-key": self._key, "Content-Type": "application/json"}
        try:
            status, raw = self._transport(ENDPOINT, headers, json.dumps(payload).encode("utf-8"), self.timeout)
        except Exception as exc:  # network, DNS, timeout: report the type only, never the message
            timed_out = _is_timeout(exc)
            raise _CallFailed("network", "TimeoutError" if timed_out else type(exc).__name__, timed_out) from None
        if status != 200:
            raise _CallFailed("http_error", f"HTTP {status}", status == 429 or status >= 500)
        try:
            data = json.loads(raw)
        except ValueError:
            raise _CallFailed("malformed", "response is not JSON", True) from None
        if not isinstance(data, dict) or data.get("status") != "completed":
            raise _CallFailed("malformed", f"interaction status {data.get('status') if isinstance(data, dict) else '?'}",
                              True)
        parts = [item.get("text", "") for step in data.get("steps") or [] if step.get("type") == "model_output"
                 for item in step.get("content") or [] if item.get("type") == "text"]
        usage = data.get("usage") if isinstance(data.get("usage"), dict) else {}
        count = lambda k: usage.get(k) if isinstance(usage.get(k), int) else None
        return "".join(parts), count("total_input_tokens"), count("total_output_tokens")

    # ---- guarded call with at most one retry ---------------------------------------------------
    def _ask(self, kind: str, system: str, user: str, parse):
        assert_no_pii(system)
        assert_no_pii(user)
        key = hashlib.sha256(json.dumps([kind, self.model, system, user]).encode("utf-8")).hexdigest()
        with _INFLIGHT_LOCK:
            flight = _INFLIGHT.get(key)
            leader = flight is None
            if leader:
                flight = _INFLIGHT[key] = _Flight()
            else:
                flight.waiters += 1
        if not leader:  # the same request is already on its way: wait for it, send nothing, count nothing
            flight.done.wait()
            if flight.error is not None:
                raise flight.error
            return copy.deepcopy(flight.value)
        try:
            value = self._send(kind, system, user, parse)
            flight.value = copy.deepcopy(value)  # waiters get their own copy; the leader may change its own
            return value
        except BaseException as exc:
            flight.error = exc
            raise
        finally:
            with _INFLIGHT_LOCK:
                _INFLIGHT.pop(key, None)
            flight.done.set()

    def _send(self, kind: str, system: str, user: str, parse):
        estimate = ratelimit.estimate_tokens(system + user)
        problem = "unknown"
        for attempt in (1, 2):
            call_id = self.guard.reserve(kind, estimate)  # LimitReached propagates: no request is made
            try:
                text, tokens_in, tokens_out = self._request(system, user)
            except _CallFailed as exc:
                self.guard.finish(call_id, exc.status, detail=exc.detail)
                problem, retryable = exc.detail, exc.retryable
            else:
                try:
                    value = parse(text)
                except MalformedOutput as exc:
                    self.guard.finish(call_id, "malformed", tokens_in, tokens_out, str(exc))
                    problem, retryable = str(exc), True
                else:
                    self.guard.finish(call_id, "ok", tokens_in, tokens_out)
                    return value
            if attempt == 1 and retryable:
                self._sleep(RETRY_WAIT_SECONDS)
                continue
            break
        raise AIUnavailable(problem)

    # ---- Provider interface ------------------------------------------------------------------
    def complete(self, system, user):
        return self._ask("complete", system, user, parse_text)

    def extract_fields(self, doc_type, masked_text):
        keys = list(EXTRACTION_SCHEMA[doc_type])
        return self._ask("extract", prompts.EXTRACT_SYSTEM, prompts.extract_user(doc_type, keys, masked_text),
                         lambda text: parse_extraction(doc_type, text))

    def explain(self, facts):
        return self._ask("explain", prompts.EXPLAIN_SYSTEM, prompts.explain_user(facts), parse_text)

    def answer_policy(self, question, sections):
        return self._ask("policy", prompts.POLICY_SYSTEM, prompts.policy_user(question, sections), parse_text)
