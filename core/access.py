"""Role -> permission matrix. Pages and actions check permissions, never role names."""

ROLES = ("loan_analyst", "approver", "compliance_officer", "supervisor")

ROLE_LABELS = {
    "loan_analyst": "Loan Analyst",
    "approver": "Approver",
    "compliance_officer": "Compliance Officer",
    "supervisor": "Supervisor",
}

PERMISSIONS = {
    "loan_analyst": {"application.view", "application.create", "application.run_checks", "application.submit"},
    "approver": {"application.view", "application.approve"},
    "compliance_officer": {"application.view", "aml.review", "document.verify", "audit.view", "report.view"},
    "supervisor": {"application.view", "decision.override", "loan.disburse", "audit.view", "report.view",
                   "account.unlock"},
}


def can(role: str, permission: str) -> bool:
    return permission in PERMISSIONS.get(role, set())
