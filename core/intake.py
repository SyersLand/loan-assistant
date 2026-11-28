"""New loan applications for existing (synthetic) customers, with input validation at the door."""
import sqlite3

from core import audit, workflow
from core import policy_params as P
from core.access import can
from core.db import transaction
from core.rules.validation import validate_entry

DOC_TYPES = ("national_id", "payslip", "bank_statement", "employment_letter", "collateral_cert")
MAX_TEXT = 5000


class IntakeError(Exception):
    def __init__(self, issues: list[str]):
        super().__init__("; ".join(issues))
        self.issues = issues


def latest_document_pack(conn: sqlite3.Connection, applicant_id: str) -> dict:
    """The document texts of the customer's most recent application (server-side, so IDs are never shown)."""
    row = conn.execute("SELECT id FROM applications WHERE applicant_id=? ORDER BY id DESC LIMIT 1",
                       (applicant_id,)).fetchone()
    if row is None:
        return {}
    return {r["doc_type"]: r["raw_text"] for r in conn.execute(
        "SELECT doc_type, raw_text FROM documents WHERE application_id=?", (row["id"],))}


def create_application(conn: sqlite3.Connection, applicant_id: str, product: str, amount: int, tenor_months: int,
                       purpose: str, collateral_type: str | None, collateral_value: int | None,
                       doc_texts: dict, actor: str, role: str) -> str:
    """Register an application dated on the synthetic business date. Documents are stored as received
    (text only, fields empty) and must go through AI extraction before the rules can run."""
    if not can(role, "application.create"):
        audit.append(conn, actor, role, "application.create.denied", "applicant", applicant_id)
        raise PermissionError(f"role '{role}' may not create applications")

    purpose = (purpose or "").strip()
    if collateral_type == "" or product == "personal":
        collateral_type, collateral_value = None, None
    issues = validate_entry(product, amount, tenor_months, collateral_type, collateral_value)
    if not 3 <= len(purpose) <= 200:
        issues.append("Purpose must be between 3 and 200 characters.")
    unknown = set(doc_texts) - set(DOC_TYPES)
    if unknown:
        issues.append(f"Unknown document type(s): {sorted(unknown)}.")
    texts = {k: v.strip() for k, v in doc_texts.items() if k in DOC_TYPES and (v or "").strip()}
    if any(len(v) > MAX_TEXT for v in texts.values()):
        issues.append(f"Document text is limited to {MAX_TEXT} characters.")
    if conn.execute("SELECT 1 FROM applicants WHERE id=?", (applicant_id,)).fetchone() is None:
        issues.append("Unknown customer.")
    if issues:
        raise IntakeError(issues)

    with transaction(conn):
        n = conn.execute("SELECT COALESCE(MAX(CAST(SUBSTR(id, 2) AS INTEGER)), 0) + 1 FROM applications").fetchone()[0]
        loan_id = f"L{n:03d}"
        conn.execute(
            "INSERT INTO applications (id, applicant_id, product, amount, tenor_months, purpose, collateral_type,"
            " collateral_value, created_at, created_by) VALUES (?,?,?,?,?,?,?,?,?,?)",
            (loan_id, applicant_id, product, amount, tenor_months, purpose, collateral_type, collateral_value,
             P.APPLICATION_DATE.isoformat(), actor))
        for doc_type, text in texts.items():
            conn.execute("INSERT INTO documents (application_id, doc_type, fields, raw_text) VALUES (?,?,?,?)",
                         (loan_id, doc_type, "{}", text))
        workflow.register(conn, loan_id, actor, role)
        audit.append(conn, actor, role, "application.created", "application", loan_id, {
            # written as 'Rp 1,500,000,000', never as a bare number: 10 or more digits in a row look like an ID (REC-11)
            "applicant_id": applicant_id, "product": product, "amount": f"Rp {amount:,}",
            "tenor_months": tenor_months, "documents": sorted(texts)})
    return loan_id
