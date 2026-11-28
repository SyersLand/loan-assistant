"""Flag type and the fixed catalogue of rule codes."""
from dataclasses import asdict, dataclass, field

# code -> (category, severity, policy section)
FLAG_META = {
    "CR_DSR_HIGH": ("credit", "medium", "CR-1"),
    "CR_LTV_HIGH": ("credit", "medium", "CR-2"),
    "CR_LATE_PAYMENTS": ("credit", "medium", "CR-3"),
    "CR_PRIOR_DEFAULT": ("credit", "high", "CR-3"),
    "DOC_NAME_MISMATCH": ("document", "high", "DOC-2"),
    "DOC_ID_MISMATCH": ("document", "high", "DOC-2"),
    "DOC_DOB_MISMATCH": ("document", "high", "DOC-2"),
    "DOC_INCOME_MISMATCH": ("document", "high", "DOC-3"),
    "DOC_STALE": ("document", "medium", "DOC-4"),
    "DOC_FUTURE_DATED": ("document", "high", "DOC-4"),
    "DOC_ID_EXPIRED": ("document", "medium", "DOC-4"),
    "DOC_EMPLOYER_MISMATCH": ("document", "medium", "DOC-5"),
    "DOC_COLLATERAL_OWNER": ("document", "high", "DOC-6"),
    "DOC_COLLATERAL_VALUE": ("document", "medium", "DOC-6"),
    "DOC_COLLATERAL_DUPLICATE": ("document", "high", "DOC-8"),
    "DOC_INJECTION_SUSPECTED": ("document", "high", "DOC-9"),
    "AML_CASH_REPORTABLE": ("aml", "medium", "AML-1"),
    "AML_STRUCTURING": ("aml", "high", "AML-2"),
    "AML_PASSTHROUGH": ("aml", "high", "AML-3"),
    "AML_TURNOVER": ("aml", "high", "AML-4"),
    "AML_WATCHLIST": ("aml", "high", "AML-5"),
    "AML_PEP": ("aml", "medium", "AML-6"),
}


@dataclass(frozen=True)
class Flag:
    code: str
    category: str
    severity: str
    policy_ref: str
    message: str
    evidence: dict = field(default_factory=dict)

    def to_dict(self) -> dict:
        return asdict(self)


def flag(code: str, message: str, **evidence) -> Flag:
    category, severity, ref = FLAG_META[code]
    return Flag(code, category, severity, ref, message, evidence)


def rp(n) -> str:
    return f"Rp {int(round(n)):,}"
