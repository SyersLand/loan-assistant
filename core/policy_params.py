"""Numeric parameters of the synthetic credit/AML policy (see policy/credit_aml_policy.md).

All values are coursework assumptions, not real bank or regulator figures, except the
Rp 500 juta second-approver threshold which comes from the project brief.
"""
from datetime import date

# Fixed dates keep the synthetic data and its tests deterministic.
AS_OF = date(2026, 10, 15)
APPLICATION_DATE = date(2026, 10, 15)
TXN_START = date(2026, 4, 16)

# Approval
SECOND_APPROVER_THRESHOLD = 500_000_000  # strictly above this needs a second approver
# Personal approval limits given to the demo approvers (Rp). An approver may approve loans up to this amount.
DEMO_APPROVAL_LIMITS = {"approver1": 2_000_000_000, "approver2": 800_000_000, "approver3": 2_000_000_000}
# What a demo approver may already hold from an earlier version; such a value is replaced, anything else is kept.
PREVIOUS_DEMO_APPROVAL_LIMITS = {"approver1": (1_000_000_000,)}

# Credit
ANNUAL_INTEREST_RATE = 0.12
DSR_MAX = 0.40
LTV_MAX = 0.80
MAX_LATE_PAYMENTS_12M = 2

# Credit score: 100 points minus deductions, advice only (policy CR-5)
SCORE_BASE = 100
DSR_PENALTY_BANDS = [(0.30, 0), (0.40, 10), (0.60, 30), (float("inf"), 45)]  # (upper bound, points)
LTV_PENALTY_BANDS = [(0.60, 0), (0.80, 10), (float("inf"), 25)]
LATE_PAYMENT_PENALTY, LATE_PAYMENT_PENALTY_CAP = 5, 20
DEFAULT_PENALTY, DEFAULT_PENALTY_CAP = 30, 60
GRADE_CUTOFFS = [(80, "A"), (65, "B"), (50, "C"), (0, "D")]

# Input validation (policy INP-1): product -> (max amount, max tenor in months)
PRODUCT_LIMITS = {
    "personal": (200_000_000, 60),
    "vehicle": (500_000_000, 60),
    "mortgage": (2_000_000_000, 300),
}
MIN_AGE, MAX_AGE = 21, 70
NATIONAL_ID_LENGTH = 16
REQUIRED_DOCS = ("national_id", "payslip", "bank_statement", "employment_letter")

# Documents
INCOME_TOLERANCE = 0.10
COLLATERAL_VALUE_TOLERANCE = 0.20
PAYSLIP_MAX_AGE_DAYS = 90
STATEMENT_MAX_AGE_DAYS = 30

# AML
CASH_REPORT_THRESHOLD = 50_000_000
STRUCTURING_BAND_LOW = 0.80  # share of the threshold
STRUCTURING_MIN_COUNT = 3
STRUCTURING_WINDOW_DAYS = 7
PASSTHROUGH_MIN_AMOUNT = 100_000_000
PASSTHROUGH_OUT_RATIO = 0.90
PASSTHROUGH_WINDOW_DAYS = 2
TURNOVER_MULTIPLE = 3.0
REVIEW_WINDOW_DAYS = 183  # about 6 months
REVIEW_WINDOW_MONTHS = 6
