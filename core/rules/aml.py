"""AML rules (AML-1 to AML-6) over the bank's own transaction records."""
from datetime import timedelta

from core import policy_params as P
from core.cases import Case
from core.rules.types import flag, rp


def _window(case: Case) -> list:
    start = case.application_date - timedelta(days=P.REVIEW_WINDOW_DAYS)
    return [t for t in case.transactions if start < t["date"] <= case.application_date]


def check(case: Case) -> list:
    tx = _window(case)
    person = case.applicant
    flags = []

    cash = [t for t in tx if t["type"] == "cash_deposit"]
    big = [t for t in cash if t["amount"] >= P.CASH_REPORT_THRESHOLD]
    if big:
        flags.append(flag("AML_CASH_REPORTABLE",
                          f"{len(big)} cash deposit(s) of {rp(P.CASH_REPORT_THRESHOLD)} or more.",
                          deposits=[(t["date"].isoformat(), t["amount"]) for t in big]))

    low = P.CASH_REPORT_THRESHOLD * P.STRUCTURING_BAND_LOW
    banded = [t for t in cash if low <= t["amount"] < P.CASH_REPORT_THRESHOLD]
    for t0 in banded:
        group = [t for t in banded if 0 <= (t["date"] - t0["date"]).days < P.STRUCTURING_WINDOW_DAYS]
        if len(group) >= P.STRUCTURING_MIN_COUNT:
            flags.append(flag("AML_STRUCTURING",
                              f"{len(group)} cash deposits between {rp(low)} and {rp(P.CASH_REPORT_THRESHOLD)} "
                              f"within {P.STRUCTURING_WINDOW_DAYS} days.",
                              deposits=[(t["date"].isoformat(), t["amount"]) for t in group]))
            break

    for t in tx:
        if t["type"] == "transfer_in" and t["amount"] >= P.PASSTHROUGH_MIN_AMOUNT:
            out = sum(o["amount"] for o in tx if o["type"] == "transfer_out"
                      and 0 <= (o["date"] - t["date"]).days <= P.PASSTHROUGH_WINDOW_DAYS)
            if out >= P.PASSTHROUGH_OUT_RATIO * t["amount"]:
                flags.append(flag("AML_PASSTHROUGH",
                                  f"{rp(t['amount'])} received on {t['date']} and {rp(out)} sent out within "
                                  f"{P.PASSTHROUGH_WINDOW_DAYS} days.",
                                  received=t["amount"], sent=out, date=t["date"].isoformat(),
                                  source=t["counterparty"]))
                break

    credits = sum(t["amount"] for t in tx if t["direction"] == "credit")
    monthly = credits / P.REVIEW_WINDOW_MONTHS
    income = person["declared_monthly_income"]
    if monthly > P.TURNOVER_MULTIPLE * income:
        flags.append(flag("AML_TURNOVER",
                          f"Average monthly credits {rp(monthly)} are {monthly / income:.1f}x declared income "
                          f"(limit {P.TURNOVER_MULTIPLE:.0f}x).",
                          monthly_credits=round(monthly), declared_income=income, multiple=round(monthly / income, 2)))

    hits = [t for t in tx if t["counterparty"] and any(w in t["counterparty"].lower() for w in case.watchlist)]
    if hits or person["full_name"].lower() in case.watchlist:
        flags.append(flag("AML_WATCHLIST", "Counterparty or applicant matches the watchlist.",
                          transactions=[(t["date"].isoformat(), t["amount"], t["counterparty"]) for t in hits]))

    if person["is_pep"]:
        flags.append(flag("AML_PEP", "Applicant is a politically exposed person: enhanced due diligence required."))
    return flags
