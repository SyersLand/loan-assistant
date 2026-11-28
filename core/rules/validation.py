"""Input controls (policy INP-1, DOC-1): reject unusable applications before any scoring."""
from datetime import date

from core import policy_params as P
from core.cases import Case


def _age(dob: date, on: date) -> int:
    return on.year - dob.year - ((on.month, on.day) < (dob.month, dob.day))


def validate_entry(product, amount, tenor_months, collateral_type, collateral_value) -> list[str]:
    """Loan request fields only (used at intake and again before scoring)."""
    limits = P.PRODUCT_LIMITS.get(product)
    if limits is None:
        return [f"Unknown product '{product}'."]
    max_amount, max_tenor = limits
    issues = []
    if not 0 < amount <= max_amount:
        issues.append(f"Amount must be positive and at most Rp {max_amount:,} for {product} loans.")
    if not 0 < tenor_months <= max_tenor:
        issues.append(f"Tenor must be between 1 and {max_tenor} months for {product} loans.")
    if product != "personal" and not (collateral_type and (collateral_value or 0) > 0):
        issues.append(f"{product.capitalize()} loans must state collateral type and value.")
    return issues


def validate(case: Case) -> list[str]:
    """Return a list of human-readable problems; empty means the input is acceptable."""
    app, person = case.application, case.applicant
    issues = validate_entry(app["product"], app["amount"], app["tenor_months"],
                            app["collateral_type"], app["collateral_value"])

    nid = person["national_id"] or ""
    if not (nid.isdigit() and len(nid) == P.NATIONAL_ID_LENGTH):
        issues.append(f"National ID number must have {P.NATIONAL_ID_LENGTH} digits.")
    if person["declared_monthly_income"] <= 0:
        issues.append("Declared monthly income must be positive.")
    if person["existing_monthly_debt"] < 0:
        issues.append("Existing monthly debt cannot be negative.")
    try:
        age = _age(date.fromisoformat(person["date_of_birth"]), case.application_date)
        if not P.MIN_AGE <= age <= P.MAX_AGE:
            issues.append(f"Applicant age must be between {P.MIN_AGE} and {P.MAX_AGE} (is {age}).")
    except ValueError:
        issues.append("Date of birth is not a valid date.")

    required = list(P.REQUIRED_DOCS) + (["collateral_cert"] if app["collateral_type"] else [])
    for doc_type in required:
        if doc_type not in case.docs:
            issues.append(f"Required document missing: {doc_type}.")
        elif not case.docs[doc_type]:
            if doc_type in case.quarantined:
                issues.append(f"Document quarantined: {doc_type} contains text that looks like instructions to an AI "
                              "model, so it was not read. A clean copy is needed (policy DOC-9).")
            else:
                issues.append(f"Document not extracted yet: {doc_type}. Run AI extraction first.")
    return issues
