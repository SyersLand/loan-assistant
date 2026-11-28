"""Data-leak and bias controls applied before anything is sent to a model (policy AI-2, AI-3).

Masking is reversible but only locally: placeholders like [NIK_1] go to the model, and the
Masker (which never leaves this process) maps them back in the model's structured output.
Limitation: only contiguous runs of 10+ digits are treated as identifiers.
"""
import re

PII_RUN = re.compile(r"(?<!\d)\d{10,}(?!\d)")
TOKEN = re.compile(r"\[(NIK|ACCT)_\d+\]")

_LABELS = (r"(?:gender|sex|religion|ethnicity|ethnic group|race|agama|suku|jenis kelamin|"
           r"marital status|marital|status perkawinan|perkawinan)")
PROTECTED_LINE = re.compile(rf"^[ \t]*{_LABELS}[ \t]*[:=\-].*(?:\n|$)", re.I | re.M)
PROTECTED_WORD = re.compile(rf"\b{_LABELS}\b", re.I)


class LeakError(Exception):
    """An unmasked identifier was about to leave the system."""


class ProtectedAttributeError(Exception):
    """A protected attribute was about to be sent to a model."""


class Masker:
    """Replaces identifiers with stable placeholders (same value -> same placeholder)."""

    def __init__(self):
        self._token_for = {}
        self._value_for = {}
        self._counts = {"NIK": 0, "ACCT": 0}

    def mask(self, text: str) -> str:
        def replace(m):
            value = m.group()
            if value not in self._token_for:
                kind = "NIK" if len(value) == 16 else "ACCT"
                self._counts[kind] += 1
                token = f"[{kind}_{self._counts[kind]}]"
                self._token_for[value] = token
                self._value_for[token] = value
            return self._token_for[value]

        return PII_RUN.sub(replace, text)

    def unmask(self, value):
        """Restore placeholders in a string, or recursively in a dict/list of them."""
        if isinstance(value, str):
            return TOKEN.sub(lambda m: self._value_for.get(m.group(), m.group()), value)
        if isinstance(value, dict):
            return {k: self.unmask(v) for k, v in value.items()}
        if isinstance(value, list):
            return [self.unmask(v) for v in value]
        return value


def scrub_protected_lines(text: str) -> str:
    """Remove lines such as 'Religion: ...' (real ID cards print them) before the text goes anywhere."""
    return PROTECTED_LINE.sub("", text)


def assert_no_pii(text: str) -> None:
    if PII_RUN.search(text):
        raise LeakError("unmasked identifier found in outbound text")


def assert_no_protected(text: str) -> None:
    if PROTECTED_WORD.search(text):
        raise ProtectedAttributeError("protected attribute found in outbound text")


def display_mask(text: str) -> str:
    """For screens: show only the last 4 digits of any identifier (data minimisation for staff too)."""
    return PII_RUN.sub(lambda m: "*" * (len(m.group()) - 4) + m.group()[-4:], text)
