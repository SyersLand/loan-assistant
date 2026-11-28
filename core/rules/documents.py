"""Document consistency rules (DOC-2 to DOC-6, DOC-8 and DOC-9).

These compare what documents say with each other and with the application. They do not
detect forged paper or edited images (DOC-7).
"""
import calendar
import re
from datetime import date

from core import policy_params as P
from core.cases import Case, pledge_hash
from core.rules.types import flag, rp

_HONORIFICS = {"mr", "mrs", "ms", "bapak", "ibu", "dr", "ir", "drs", "hj", "haji"}
_ABBREVIATIONS = {
    "muh": {"muhammad", "muhamad"}, "moh": {"mohammad", "mohamad"},
    "mhd": {"muhammad", "mohammad"}, "md": {"muhammad", "mohammad"},
}
_LEGAL_FORMS = {"pt", "cv", "tbk", "ud", "persero"}


def _name_tokens(name: str) -> list[str]:
    return [t for t in re.sub(r"[^a-z\s]", " ", name.lower()).split() if t not in _HONORIFICS]


def _token_match(a: str, b: str) -> bool:
    if a == b:
        return True
    short, long_ = (a, b) if len(a) <= len(b) else (b, a)
    return (len(short) == 1 and long_.startswith(short)) or long_ in _ABBREVIATIONS.get(short, ())


def names_match(a: str, b: str) -> bool:
    """Same person? Allows initials, common abbreviations and dropped middle names; the family name must match."""
    ta, tb = _name_tokens(a), _name_tokens(b)
    if not ta or not tb:
        return False
    if len(ta) > len(tb):
        ta, tb = tb, ta
    if not _token_match(ta[-1], tb[-1]):
        return False
    pos = 0
    for tok in ta:
        while pos < len(tb) and not _token_match(tok, tb[pos]):
            pos += 1
        if pos == len(tb):
            return False
        pos += 1
    return True


def _employer_key(name: str) -> str:
    return " ".join(t for t in re.sub(r"[^a-z0-9\s]", " ", name.lower()).split() if t not in _LEGAL_FORMS)


def _period_end(period: str) -> date:
    y, m = map(int, period.split("-"))
    return date(y, m, calendar.monthrange(y, m)[1])


def check(case: Case) -> list:
    d, person, app = case.docs, case.applicant, case.application
    today = case.application_date
    flags = []

    # --- identity: name, ID number, date of birth (DOC-2)
    names = {"application": person["full_name"], "national_id": d["national_id"]["name"],
             "payslip": d["payslip"]["name"], "bank_statement": d["bank_statement"]["holder_name"],
             "employment_letter": d["employment_letter"]["name"]}
    bad = {k: v for k, v in names.items() if not names_match(v, d["national_id"]["name"])}
    if bad:
        flags.append(flag("DOC_NAME_MISMATCH",
                          "Name differs from the national ID in: " + ", ".join(sorted(bad)) + ".",
                          reference=d["national_id"]["name"], differing=bad))
    niks = {"application": person["national_id"], "national_id": d["national_id"]["nik"],
            "employment_letter": d["employment_letter"]["national_id"]}
    if len(set(niks.values())) > 1:
        flags.append(flag("DOC_ID_MISMATCH", "National ID number differs between documents.", values=niks))
    dobs = {"application": person["date_of_birth"], "national_id": d["national_id"]["date_of_birth"],
            "employment_letter": d["employment_letter"]["date_of_birth"]}
    if len(set(dobs.values())) > 1:
        flags.append(flag("DOC_DOB_MISMATCH", "Date of birth differs between documents.", values=dobs))

    # --- income (DOC-3)
    incomes = {"declared": person["declared_monthly_income"], "payslip": d["payslip"]["net_income"],
               "employment_letter": d["employment_letter"]["monthly_salary"],
               "bank_statement_avg_salary": d["bank_statement"]["avg_monthly_salary_credit"]}
    hi, lo = max(incomes.values()), min(incomes.values())
    if (hi - lo) / hi > P.INCOME_TOLERANCE:
        flags.append(flag("DOC_INCOME_MISMATCH",
                          f"Income sources differ by {(hi - lo) / hi:.0%} (highest {rp(hi)}, lowest {rp(lo)}); "
                          f"tolerance is {P.INCOME_TOLERANCE:.0%}.", values=incomes, tolerance=P.INCOME_TOLERANCE))

    # --- freshness and dates (DOC-4)
    stale = {}
    slip_age = (today - _period_end(d["payslip"]["period"])).days
    if slip_age > P.PAYSLIP_MAX_AGE_DAYS:
        stale["payslip"] = f"period {d['payslip']['period']} is {slip_age} days old (max {P.PAYSLIP_MAX_AGE_DAYS})"
    stmt_age = (today - date.fromisoformat(d["bank_statement"]["period_end"])).days
    if stmt_age > P.STATEMENT_MAX_AGE_DAYS:
        stale["bank_statement"] = f"ends {stmt_age} days before application (max {P.STATEMENT_MAX_AGE_DAYS})"
    if stale:
        flags.append(flag("DOC_STALE", "Out-of-date document(s): " + "; ".join(f"{k} {v}" for k, v in stale.items()) + ".",
                          details=stale))
    dates = {"national_id": d["national_id"]["issue_date"], "payslip": d["payslip"]["issue_date"],
             "bank_statement": d["bank_statement"]["period_end"], "employment_letter": d["employment_letter"]["issue_date"]}
    if "collateral_cert" in d:
        dates["collateral_cert"] = d["collateral_cert"]["issue_date"]
    future = {k: v for k, v in dates.items() if date.fromisoformat(v) > today}
    if future:
        flags.append(flag("DOC_FUTURE_DATED", "Document dated after the application date: " + ", ".join(sorted(future)) + ".",
                          application_date=today.isoformat(), dates=future))
    if date.fromisoformat(d["national_id"]["valid_until"]) < today:
        flags.append(flag("DOC_ID_EXPIRED", f"National ID expired on {d['national_id']['valid_until']}.",
                          valid_until=d["national_id"]["valid_until"]))

    # --- employer (DOC-5)
    employers = {"application": person["employer_name"], "payslip": d["payslip"]["employer"],
                 "employment_letter": d["employment_letter"]["employer"]}
    if len({_employer_key(v) for v in employers.values()}) > 1:
        flags.append(flag("DOC_EMPLOYER_MISMATCH", "Employer name differs between documents.", values=employers))

    # --- collateral (DOC-6)
    cert = d.get("collateral_cert") if app["collateral_type"] else None
    if cert:
        if not names_match(cert["owner_name"], person["full_name"]):
            flags.append(flag("DOC_COLLATERAL_OWNER",
                              "Collateral is registered to someone other than the applicant.",
                              owner=cert["owner_name"], applicant=person["full_name"]))
        claimed = app["collateral_value"]
        if cert["appraised_value"] < claimed * (1 - P.COLLATERAL_VALUE_TOLERANCE):
            flags.append(flag("DOC_COLLATERAL_VALUE",
                              f"Appraised value {rp(cert['appraised_value'])} is "
                              f"{1 - cert['appraised_value'] / claimed:.0%} below the claimed {rp(claimed)}.",
                              appraised=cert["appraised_value"], claimed=claimed,
                              tolerance=P.COLLATERAL_VALUE_TOLERANCE))
        # --- duplicate pledge (DOC-8): the same certificate already presented on an earlier, active application
        digest = pledge_hash(cert.get("certificate_no"))
        earlier = case.other_pledges.get(digest, []) if digest else []
        if earlier:
            flags.append(flag("DOC_COLLATERAL_DUPLICATE",
                              f"This collateral certificate was already presented on {', '.join(earlier)}.",
                              pledge_sha256=digest[:16], earlier_applications=list(earlier)))

    # --- instructions aimed at an AI model hidden in a document (DOC-9): the document was held back from every model
    if case.quarantined:
        names = sorted(case.quarantined)
        patterns = sorted({p for found in case.quarantined.values() for p in found})
        flags.append(flag("DOC_INJECTION_SUSPECTED",
                          "Text that looks like an instruction to an AI model was found in: " + ", ".join(names) +
                          ". The document was not sent to any model and needs human verification.",
                          documents=names, patterns=patterns))
    return flags
