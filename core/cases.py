"""Loads everything the rules need about one application into a plain, read-only structure.

Only fields the policy allows are loaded; there is nothing here for rules to misuse
(no gender, religion or ethnicity exist in the database).
"""
import hashlib
import json
import re
import sqlite3
from dataclasses import dataclass, field
from datetime import date


def pledge_hash(certificate_no) -> str | None:
    """SHA-256 of a collateral certificate number, ignoring case, spaces and punctuation (None if there is none).
    Only this hash is compared and reported, so the number itself never travels in rule evidence."""
    normalized = re.sub(r"[^A-Z0-9]", "", str(certificate_no or "").upper())
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest() if normalized else None


@dataclass(frozen=True)
class Case:
    application: dict
    applicant: dict
    docs: dict  # doc_type -> parsed fields
    transactions: list  # dicts with date, type, direction, amount, counterparty
    watchlist: list  # lower-cased names
    application_date: date
    field_sources: dict = field(default_factory=dict)  # doc_type -> where the fields came from
    other_pledges: dict = field(default_factory=dict)  # pledge hash -> earlier, not rejected applications using it
    quarantined: dict = field(default_factory=dict)  # doc_type -> names of the injection patterns that held it back

    @property
    def loan_id(self) -> str:
        return self.application["id"]


def load_case(conn: sqlite3.Connection, loan_id: str, use_extractions: bool = True) -> Case:
    """Document fields come from the latest accepted AI extraction when there is one, else from the stored record."""
    app = conn.execute("SELECT * FROM applications WHERE id=?", (loan_id,)).fetchone()
    if app is None:
        raise KeyError(f"unknown application: {loan_id}")
    applicant = conn.execute("SELECT * FROM applicants WHERE id=?", (app["applicant_id"],)).fetchone()
    docs = {
        r["doc_type"]: json.loads(r["fields"])
        for r in conn.execute("SELECT doc_type, fields FROM documents WHERE application_id=?", (loan_id,))
    }
    sources = {doc_type: "document_record" for doc_type in docs}
    held: dict = {}
    for r in conn.execute("SELECT doc_type, patterns FROM document_quarantine WHERE application_id=?", (loan_id,)):
        held.setdefault(r["doc_type"], set()).update(json.loads(r["patterns"]))
    quarantined = {doc_type: sorted(names) for doc_type, names in held.items()}
    if use_extractions:
        for r in conn.execute(
                "SELECT doc_type, provider, fields FROM extractions WHERE application_id=? AND status='ok'"
                " ORDER BY id", (loan_id,)):  # later rows overwrite earlier ones
            if r["doc_type"] in quarantined:
                continue  # text later found to carry instructions for a model: nothing read from it is trusted
            docs[r["doc_type"]] = json.loads(r["fields"])
            sources[r["doc_type"]] = f"extraction:{r['provider']}"
    txns = [
        dict(date=date.fromisoformat(r["txn_date"]), type=r["txn_type"], direction=r["direction"],
             amount=r["amount"], counterparty=r["counterparty"])
        for r in conn.execute("SELECT * FROM transactions WHERE applicant_id=? ORDER BY txn_date, id",
                              (app["applicant_id"],))
    ]
    watchlist = [r["name"].lower() for r in conn.execute("SELECT name FROM watchlist")]
    return Case(dict(app), dict(applicant), docs, txns, watchlist, date.fromisoformat(app["created_at"]), sources,
                _earlier_pledges(conn, loan_id, use_extractions) if app["collateral_type"] else {}, quarantined)


def _earlier_pledges(conn: sqlite3.Connection, loan_id: str, use_extractions: bool) -> dict:
    """Certificates already presented by applications registered before this one and not rejected.

    The first application keeps the pledge; a later one that presents the same certificate is the one flagged.
    Certificate numbers come from the same source the rules use for that application (accepted extraction first)."""
    rows = conn.execute(
        "SELECT a.id, d.fields FROM applications a"
        " JOIN documents d ON d.application_id = a.id AND d.doc_type = 'collateral_cert'"
        " WHERE a.rowid < (SELECT rowid FROM applications WHERE id = ?)"
        " AND a.collateral_type IS NOT NULL AND a.status != 'rejected' ORDER BY a.rowid", (loan_id,)).fetchall()
    fields = {r["id"]: json.loads(r["fields"]) for r in rows}
    if use_extractions and fields:
        for r in conn.execute("SELECT application_id, fields FROM extractions"
                              " WHERE doc_type = 'collateral_cert' AND status = 'ok' ORDER BY id"):
            if r["application_id"] in fields:
                fields[r["application_id"]] = json.loads(r["fields"])
    holders: dict = {}
    for other_id, f in fields.items():
        h = pledge_hash(f.get("certificate_no"))
        if h:
            holders.setdefault(h, []).append(other_id)
    return holders
