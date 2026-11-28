"""Plain loan arithmetic used by the credit rules."""
from core import policy_params as P


def monthly_installment(amount: int, tenor_months: int, annual_rate: float = P.ANNUAL_INTEREST_RATE) -> float:
    """Level (annuity) monthly payment."""
    r = annual_rate / 12
    return amount * r / (1 - (1 + r) ** -tenor_months)


def dsr(amount: int, tenor_months: int, existing_monthly_debt: int, monthly_income: int) -> float:
    """Debt service ratio: (new installment + existing debt payments) / monthly income."""
    return (monthly_installment(amount, tenor_months) + existing_monthly_debt) / monthly_income


def ltv(amount: int, collateral_value: int) -> float:
    """Loan to value."""
    return amount / collateral_value
