"""Swappable AI providers. The rest of the app only sees the Provider interface.

MockProvider needs no API key. A real provider subclasses LLMBackedProvider and implements
complete(); prompts, outbound leak checks and JSON parsing are shared. API keys are read
from environment variables only (see require_api_key), never from code or files.
"""
import json
import os
import re
from abc import ABC, abstractmethod

from core.ai import prompts
from core.ai.guardrails import EXTRACTION_SCHEMA, template_explanation
from core.ai.masking import assert_no_pii
from core.ai.policy import PolicySection


class Provider(ABC):
    name: str

    @abstractmethod
    def extract_fields(self, doc_type: str, masked_text: str) -> dict:
        """Structured fields from one (already masked) document."""

    @abstractmethod
    def explain(self, facts: dict) -> str:
        """Plain-English explanation of rule results (facts are already masked and whitelisted)."""

    @abstractmethod
    def answer_policy(self, question: str, sections: list[PolicySection]) -> str:
        """Answer using only the given policy sections, citing them as [ID]."""


def require_api_key(env_var: str) -> str:
    key = os.environ.get(env_var)
    if not key:
        raise RuntimeError(f"Environment variable {env_var} is not set. Keys are never read from files or code.")
    return key


class LLMBackedProvider(Provider):
    """Base for real model providers: subclasses only implement complete(system, user) -> text."""

    @abstractmethod
    def complete(self, system: str, user: str) -> str: ...

    def _send(self, system: str, user: str) -> str:
        assert_no_pii(system)  # last line of defence, whatever the caller did
        assert_no_pii(user)
        return self.complete(system, user)

    def extract_fields(self, doc_type, masked_text):
        keys = list(EXTRACTION_SCHEMA[doc_type])
        reply = self._send(prompts.EXTRACT_SYSTEM, prompts.extract_user(doc_type, keys, masked_text))
        reply = re.sub(r"^```(?:json)?\s*|\s*```$", "", reply.strip())
        return json.loads(reply)

    def explain(self, facts):
        return self._send(prompts.EXPLAIN_SYSTEM, prompts.explain_user(facts)).strip()

    def answer_policy(self, question, sections):
        return self._send(prompts.POLICY_SYSTEM, prompts.policy_user(question, sections)).strip()


# ---- mock -------------------------------------------------------------------------------------

def _money(s: str) -> int:
    return int(s.replace(",", ""))


_DATE = r"(\d{4}-\d{2}-\d{2})"
_RP = r"Rp ([\d,]+)"
# doc_type -> (regex, [(field, converter)]) over the masked text, in group order
_MOCK_PATTERNS = {
    "national_id": (
        rf"NIK: (\S+)\nName: (.+)\nDate of birth: {_DATE}\nIssued: {_DATE}\nValid until: {_DATE}",
        [("nik", str), ("name", str), ("date_of_birth", str), ("issue_date", str), ("valid_until", str)]),
    "payslip": (
        rf"Employer: (.+)\nEmployee name: (.+)\nPeriod: (\d{{4}}-\d{{2}})\nGross income: {_RP}\n"
        rf"Net take-home pay: {_RP}\nIssued: {_DATE}",
        [("employer", str), ("name", str), ("period", str), ("gross_income", _money), ("net_income", _money),
         ("issue_date", str)]),
    "bank_statement": (
        rf"Account holder: (.+)\nAccount number: (\S+)\nPeriod: {_DATE} to {_DATE}\nTotal credits: {_RP}\n"
        rf"Total debits: {_RP}\nAverage monthly salary credit: {_RP}\nClosing balance: {_RP}",
        [("holder_name", str), ("account_no", str), ("period_start", str), ("period_end", str),
         ("total_credits", _money), ("total_debits", _money), ("avg_monthly_salary_credit", _money),
         ("closing_balance", _money)]),
    "employment_letter": (
        rf"certifies that (.+?) \(NIK (\S+), born {_DATE}\) has been employed at (.+?) as (.+?) since {_DATE}\.\n"
        rf"Monthly take-home salary: {_RP}\nDate of letter: {_DATE}",
        [("name", str), ("national_id", str), ("date_of_birth", str), ("employer", str), ("position", str),
         ("start_date", str), ("monthly_salary", _money), ("issue_date", str)]),
    "collateral_cert": (
        rf"Certificate no: (.+)\nRegistered owner: (.+)\nAsset type: (.+)\nDescription: (.+)\n"
        rf"Appraised value: {_RP}\nIssued: {_DATE}",
        [("certificate_no", str), ("owner_name", str), ("asset_type", str), ("description", str),
         ("appraised_value", _money), ("issue_date", str)]),
}


class MockProvider(Provider):
    """Deterministic stand-in for a model: regex extraction and template text. No network, no key."""

    name = "mock-1"

    def extract_fields(self, doc_type, masked_text):
        pattern, fields = _MOCK_PATTERNS[doc_type]
        m = re.search(pattern, masked_text)
        if not m:
            raise ValueError("document layout not recognised")
        return {name: convert(group) for (name, convert), group in zip(fields, m.groups())}

    def explain(self, facts):
        return template_explanation(facts)

    def answer_policy(self, question, sections):
        return "\n".join(f"[{s.id}] {s.title}. {s.text}" for s in sections)


def get_provider(name: str | None = None, conn=None) -> Provider:
    """Choose the provider by name or AI_PROVIDER (default 'mock'). 'gemini' needs the database connection
    (rate-limit counters live there) and GEMINI_API_KEY in the environment."""
    name = (name or os.environ.get("AI_PROVIDER", "mock")).lower()
    if name == "mock":
        return MockProvider()
    if name == "gemini":
        if conn is None:
            raise ValueError("The gemini provider needs a database connection for its rate-limit counters.")
        from core.ai.gemini import GeminiProvider  # imported here: gemini.py imports this module
        return GeminiProvider(conn)
    raise ValueError(f"Unknown AI provider '{name}'. Choose 'mock' or 'gemini'.")
