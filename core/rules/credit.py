"""Credit rules (CR-1 to CR-5): ratios, flags and the advisory score."""
from core import finance
from core import policy_params as P
from core.cases import Case
from core.rules.types import flag


def _penalty(value: float, bands) -> int:
    for upper, points in bands:
        if value <= upper:
            return points
    return bands[-1][1]


def appraised_value(case: Case):
    cert = case.docs.get("collateral_cert")
    return cert["appraised_value"] if cert else None


def metrics(case: Case) -> dict:
    app, person = case.application, case.applicant
    income = person["declared_monthly_income"]
    installment = finance.monthly_installment(app["amount"], app["tenor_months"])
    out = {
        "installment": round(installment),
        "dsr": round(finance.dsr(app["amount"], app["tenor_months"], person["existing_monthly_debt"], income), 4),
        "ltv": None,
        "dsr_on_lowest_income": None,
    }
    value = appraised_value(case)
    if value:
        out["ltv"] = round(finance.ltv(app["amount"], value), 4)
    # Information only (not a flag): DSR if the lowest income stated on any document were true.
    stated = [income]
    d = case.docs
    stated += [v for v in (d.get("payslip", {}).get("net_income"),
                           d.get("employment_letter", {}).get("monthly_salary"),
                           d.get("bank_statement", {}).get("avg_monthly_salary_credit")) if v]
    out["dsr_on_lowest_income"] = round(
        finance.dsr(app["amount"], app["tenor_months"], person["existing_monthly_debt"], min(stated)), 4)
    return out


def check(case: Case, m: dict) -> list:
    person = case.applicant
    flags = []
    if m["dsr"] > P.DSR_MAX:
        flags.append(flag("CR_DSR_HIGH", f"DSR is {m['dsr']:.1%}, above the {P.DSR_MAX:.0%} limit.",
                          dsr=m["dsr"], limit=P.DSR_MAX, installment=m["installment"],
                          existing_debt=person["existing_monthly_debt"],
                          income=person["declared_monthly_income"]))
    if m["ltv"] is not None and m["ltv"] > P.LTV_MAX:
        flags.append(flag("CR_LTV_HIGH",
                          f"LTV is {m['ltv']:.1%} of the appraised value, above the {P.LTV_MAX:.0%} limit.",
                          ltv=m["ltv"], limit=P.LTV_MAX, appraised_value=appraised_value(case),
                          amount=case.application["amount"]))
    if person["late_payments_12m"] > P.MAX_LATE_PAYMENTS_12M:
        flags.append(flag("CR_LATE_PAYMENTS",
                          f"{person['late_payments_12m']} late payments in the last 12 months "
                          f"(limit {P.MAX_LATE_PAYMENTS_12M}).",
                          late_payments=person["late_payments_12m"], limit=P.MAX_LATE_PAYMENTS_12M))
    if person["prior_defaults"] > 0:
        flags.append(flag("CR_PRIOR_DEFAULT", f"{person['prior_defaults']} prior default(s) on record.",
                          prior_defaults=person["prior_defaults"]))
    return flags


def score(case: Case, m: dict) -> tuple[int, str]:
    person = case.applicant
    points = P.SCORE_BASE - _penalty(m["dsr"], P.DSR_PENALTY_BANDS)
    if m["ltv"] is not None:
        points -= _penalty(m["ltv"], P.LTV_PENALTY_BANDS)
    points -= min(person["late_payments_12m"] * P.LATE_PAYMENT_PENALTY, P.LATE_PAYMENT_PENALTY_CAP)
    points -= min(person["prior_defaults"] * P.DEFAULT_PENALTY, P.DEFAULT_PENALTY_CAP)
    points = max(points, 0)
    grade = next(g for cutoff, g in P.GRADE_CUTOFFS if points >= cutoff)
    return points, grade
