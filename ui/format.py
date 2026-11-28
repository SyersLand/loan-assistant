"""Small display helpers shared by the pages."""
import json

from core.ai.masking import display_mask
from core.workflow import STATUS_LABELS

STATUS_ICONS = {
    "submitted": "📝", "analyzed": "🧮", "in_review": "🔎", "awaiting_approval": "⏳",
    "awaiting_second_approval": "⏳⏳", "approved": "✅", "rejected": "⛔", "disbursed": "💸",
}
SEVERITY_ICONS = {"high": "🔴", "medium": "🟠", "low": "🟡"}
RISK_ICONS = {"high": "🔴", "medium": "🟠", "low": "🟢"}
DOC_LABELS = {
    "national_id": "National ID", "payslip": "Payslip", "bank_statement": "Bank statement",
    "employment_letter": "Employment letter", "collateral_cert": "Collateral certificate",
}
REVIEW_LABELS = {"compliance_review": "Compliance review (AML)", "document_verification": "Document verification"}


def rp(n) -> str:
    return "-" if n is None else f"Rp {int(round(n)):,}"


def status_label(status: str) -> str:
    return f"{STATUS_ICONS.get(status, '')} {STATUS_LABELS.get(status, status)}".strip()


def pct(x) -> str:
    return "-" if x is None else f"{x:.1%}"


def masked_json(obj) -> str:
    """Pretty JSON for screens with identifiers reduced to their last 4 digits."""
    return display_mask(json.dumps(obj, indent=2, ensure_ascii=False, default=str))
