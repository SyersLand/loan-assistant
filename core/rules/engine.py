"""Runs all rules for one case. Output is advice for a human; it never approves or rejects."""
from dataclasses import asdict, dataclass, field

from core import policy_params as P
from core.cases import Case
from core.rules import aml, credit, documents, validation

RULES_VERSION = "rules-1.0"


@dataclass(frozen=True)
class CaseResult:
    loan_id: str
    rules_version: str
    valid: bool
    issues: list = field(default_factory=list)  # input-validation problems; other fields empty if any
    flags: list = field(default_factory=list)
    metrics: dict = field(default_factory=dict)
    score: int | None = None
    grade: str | None = None
    risk_level: str | None = None  # low / medium / high, from flag severity
    needs_second_approver: bool = False
    escalations: list = field(default_factory=list)  # reviews that must happen before a decision
    field_sources: dict = field(default_factory=dict)  # doc_type -> document_record / extraction:<provider>

    @property
    def flag_codes(self) -> set:
        return {f.code for f in self.flags}

    def to_dict(self) -> dict:
        return asdict(self)


def evaluate(case: Case) -> CaseResult:
    needs_second = case.application["amount"] > P.SECOND_APPROVER_THRESHOLD
    issues = validation.validate(case)
    if issues:
        return CaseResult(case.loan_id, RULES_VERSION, False, issues, needs_second_approver=needs_second,
                          field_sources=case.field_sources)

    m = credit.metrics(case)
    flags = credit.check(case, m) + documents.check(case) + aml.check(case)
    points, grade = credit.score(case, m)

    severities = {f.severity for f in flags}
    risk = "high" if "high" in severities else "medium" if flags else "low"
    categories = {f.category for f in flags}
    escalations = []
    if "aml" in categories:
        escalations.append("compliance_review")
    if "document" in categories:
        escalations.append("document_verification")
    return CaseResult(case.loan_id, RULES_VERSION, True, [], flags, m, points, grade, risk, needs_second, escalations,
                      case.field_sources)
