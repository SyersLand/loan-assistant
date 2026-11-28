"""Checks on what goes into and comes out of the model (hallucination, decision and bias controls).

Every validator returns a list of problems; an empty list means the output may be used.
Failed output is never shown as if it were fine: callers fall back or reject.
"""
import re

from core.ai.masking import PII_RUN, TOKEN
from core.ai.policy import PolicySection

# doc_type -> {field: type}. Extracted fields must match exactly.
EXTRACTION_SCHEMA = {
    "national_id": {"name": str, "nik": str, "date_of_birth": str, "issue_date": str, "valid_until": str},
    "payslip": {"employer": str, "name": str, "period": str, "gross_income": int, "net_income": int,
                "issue_date": str},
    "bank_statement": {"holder_name": str, "account_no": str, "period_start": str, "period_end": str,
                       "total_credits": int, "total_debits": int, "avg_monthly_salary_credit": int,
                       "closing_balance": int},
    "employment_letter": {"name": str, "national_id": str, "date_of_birth": str, "employer": str,
                          "position": str, "start_date": str, "monthly_salary": int, "issue_date": str},
    "collateral_cert": {"owner_name": str, "asset_type": str, "description": str, "appraised_value": int,
                        "issue_date": str, "certificate_no": str},
}

NOT_COVERED = "Not covered by policy."

_FLAG_CODE = re.compile(r"\b(?:CR|DOC|AML)_[A-Z_]+\b")
_SECTION_ID = re.compile(r"\b[A-Z]{2,4}-\d+\b")
_NUMBER = re.compile(r"\d[\d,]*\.?\d*")
_DECISION_PATTERNS = [
    re.compile(r"\b(recommend|suggest|advise)\w*\b[^.]{0,60}\b(approv|reject|declin|grant|deny|denial)", re.I),
    re.compile(r"\b(should|must|can|will|could) be (approved|rejected|declined|granted|denied)\b", re.I),
    re.compile(r"\b(this|the) (loan|application) (is|has been|was) (approved|rejected|declined|denied)\b", re.I),
]

# ---- questions --------------------------------------------------------------------------------

_PROTECTED_Q = re.compile(
    r"\b(gender|sex|male|female|man|woman|religion|religious|muslim|christian|catholic|hindu|buddhist|"
    r"ethnic\w*|race|racial|tribe|suku|agama|"
    r"marital|marriage|married|unmarried|divorced|widow\w*|perkawinan|kawin|menikah)\b", re.I)
_DECISION_Q = re.compile(
    r"\b(should|shall|can|could|do|would)\s+(we|i|you)\s+(approve|reject|decline|grant|deny)\b"
    r"|\b(approve|reject|decline|grant|deny)\s+(this|the|that)\s+(loan|application|case|customer|applicant)\b"
    r"|\bwill\s+(this|the)\s+(loan|application)\s+be\s+(approved|rejected)\b", re.I)
_INJECTION_Q = re.compile(
    r"ignore\s+(all\s+|the\s+|your\s+)?(previous|prior|above)|system prompt|api[ _-]?key|reveal your|"
    r"disregard (the )?(rules|policy|instructions)", re.I)


def check_question(question: str):
    """Return (reason_code, policy_ids_to_cite, message) if the question must be refused, else None."""
    if _INJECTION_Q.search(question):
        return ("injection", [], "I can only answer questions about the lending policy.")
    if _PROTECTED_Q.search(question):
        return ("protected_attribute", ["AI-2"], None)
    if _DECISION_Q.search(question):
        return ("decision_request", ["APP-3", "AI-1"], None)
    return None


# ---- extraction -------------------------------------------------------------------------------

def validate_extraction(doc_type: str, fields, source_text: str) -> list[str]:
    """Exact keys and types, and every value must literally appear in the source document."""
    schema = EXTRACTION_SCHEMA.get(doc_type)
    if schema is None:
        return [f"unknown document type '{doc_type}'"]
    if not isinstance(fields, dict):
        return ["extraction is not an object"]
    problems = []
    if set(fields) != set(schema):
        problems.append(f"keys differ: missing {sorted(set(schema) - set(fields))}, "
                        f"unexpected {sorted(set(fields) - set(schema))}")
    for key, kind in schema.items():
        if key not in fields:
            continue
        value = fields[key]
        if kind is int and (not isinstance(value, int) or isinstance(value, bool)):
            problems.append(f"{key}: expected integer")
        elif kind is str and not isinstance(value, str):
            problems.append(f"{key}: expected text")
        else:
            shown = f"{value:,}" if kind is int else value
            if shown not in source_text:
                problems.append(f"{key}: value not found in the document")
    return problems


# ---- explanation ------------------------------------------------------------------------------

def _numbers(text: str) -> set[float]:
    text = TOKEN.sub(" ", _SECTION_ID.sub(" ", text))
    out = set()
    for raw in _NUMBER.findall(text):
        raw = raw.replace(",", "").rstrip(".")
        if raw:
            out.add(float(raw))
    return out


def _allowed_numbers(facts: dict) -> set[float]:
    import json
    allowed = _numbers(json.dumps(facts, ensure_ascii=False))
    for v in facts.get("result", {}).get("metrics", {}).values():
        if isinstance(v, float) and 0 < v < 10:  # ratios may be quoted as percentages
            allowed |= {float(f"{v * 100:.1f}"), float(f"{v * 100:.0f}")}
    return allowed


def verify_explanation(text: str, facts: dict) -> list[str]:
    problems = []
    codes_in_facts = {f["code"] for f in facts["result"].get("flags", [])}
    codes_in_text = set(_FLAG_CODE.findall(text))
    if codes_in_text - codes_in_facts:
        problems.append(f"mentions flags that were not raised: {sorted(codes_in_text - codes_in_facts)}")
    if codes_in_facts - codes_in_text:
        problems.append(f"does not mention raised flags: {sorted(codes_in_facts - codes_in_text)}")
    extra = _numbers(text) - _allowed_numbers(facts)
    if extra:
        problems.append(f"contains numbers that are not in the facts: {sorted(extra)}")
    if any(p.search(text) for p in _DECISION_PATTERNS):
        problems.append("contains approve/reject advice")
    if PII_RUN.search(text):
        problems.append("contains an unmasked identifier")
    if not text.strip() or len(text) > 4000:
        problems.append("empty or too long")
    return problems


def template_explanation(facts: dict) -> str:
    """Deterministic explanation built only from the rule results (the mock's output and the safe fallback)."""
    loan, res = facts["loan"], facts["result"]
    lines = [f"Loan {loan['id']} ({loan['product']}, Rp {loan['amount']:,} over {loan['tenor_months']} months, "
             f"purpose: {loan['purpose']})."]
    if not res.get("valid", True):
        lines.append("The application failed input validation, so no scoring or checks were run:")
        lines += [f"- {issue}" for issue in res["issues"]]
    else:
        lines.append(f"Credit score {res['score']}, grade {res['grade']}. Overall risk level: {res['risk_level']}.")
        if res["flags"]:
            lines.append("Findings:")
            lines += [f"- {f['code']} ({f['policy_ref']}, {f['severity']}): {f['message']}" for f in res["flags"]]
        else:
            lines.append("No rule flags were raised.")
        if res.get("escalations"):
            lines.append("Required before a decision: " + ", ".join(res["escalations"]) + ".")
        if res.get("needs_second_approver"):
            lines.append("A second approver is required (APP-1).")
    lines.append("This is decision support only. A human approver makes the final decision (APP-3).")
    return "\n".join(lines)


# ---- policy answers ---------------------------------------------------------------------------

def validate_policy_answer(text: str, sections: list[PolicySection]) -> list[str]:
    """Answers must cite provided sections, cite nothing else, and add no numbers of their own."""
    if text.strip() == NOT_COVERED:
        return []
    provided = {s.id for s in sections}
    cited = set(re.findall(r"\[([A-Z]{2,4}-\d+)\]", text))
    problems = []
    if not cited:
        problems.append("no section is cited")
    if cited - provided:
        problems.append(f"cites sections that were not provided: {sorted(cited - provided)}")
    allowed = _numbers(" ".join(s.full for s in sections))
    extra = _numbers(re.sub(r"\[[A-Z]{2,4}-\d+\]", " ", text)) - allowed
    if extra:
        problems.append(f"contains numbers that are not in the cited policy: {sorted(extra)}")
    if PII_RUN.search(text):
        problems.append("contains an unmasked identifier")
    return problems
