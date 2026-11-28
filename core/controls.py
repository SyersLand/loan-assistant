"""Control catalogue: assignment requirement -> how this prototype meets it -> code, tests and live check.

`tests` entries are "module.Class" test classes and `live_checks` are reconciliation check ids; a unit test
verifies that every reference exists, so the mapping cannot drift away from the code.
Status is deliberately honest: "Partial" and "Documented limit" say what a local prototype does not do.
"""
from dataclasses import dataclass, field

IMPLEMENTED, PARTIAL, LIMIT = "Implemented", "Partial", "Documented limit"


@dataclass(frozen=True)
class Control:
    id: str
    framework: str
    name: str
    implementation: str
    where: str
    status: str
    tests: tuple = ()
    live_checks: tuple = ()
    limitation: str = ""


COSO_ACTIVITY = "COSO control activity (Hall)"
COSO_COMPONENT = "COSO component"
COBIT_PLATFORM = "COBIT platform security"
COBIT_APP = "COBIT application control"
AI_GUARD = "Gen AI guardrail"

CONTROLS = [
    # --- the six physical and IT control activities named in the assignment ------------------------------
    Control("C-01", COSO_ACTIVITY, "Transaction authorization (Otorisasi Transaksi)",
            "Only a human approver can approve or reject. Each approver has a personal approval limit and cannot "
            "approve a larger loan (rejecting is always allowed; no recorded limit means no approval authority). "
            "Loans above Rp 500 juta need a second, different approver. Flagged cases need a compliance or document "
            "review first. Rejections and flagged approvals need a written reason. Every decision gets an approval "
            "token (SHA-256 over the decision, amount, limit, reason, rule result and first approver's token).",
            "core/workflow.py decide(), approval_limit(), record_review(); core/approval_token.py; "
            "policy APP-1, APP-3, APP-4, APP-5, APP-8", IMPLEMENTED,
            ("tests.test_workflow.DualApprovalTests", "tests.test_workflow.ReviewGateTests",
             "tests.test_workflow.ApprovalLimitTests", "tests.test_workflow.ApprovalTokenTests",
             "tests.test_foundation.ApprovalLimitSeedTests"),
            ("REC-04", "REC-05", "REC-07", "REC-13"),
            "The token is a plain SHA-256, not a digital signature: someone who can edit the database file and knows "
            "the recipe could recompute it. Limits are set per user in the database; there is no screen to change "
            "them. Approvals recorded before tokens existed carry none and are reported, not checked."),
    Control("C-02", COSO_ACTIVITY, "Segregation of duties (Pemisahan Tugas)",
            "Roles hold disjoint permissions. In addition, the same username cannot prepare and approve, review "
            "or release funds on one application, and one person cannot give both approvals.",
            "core/access.py PERMISSIONS; core/workflow.py preparers()", IMPLEMENTED,
            ("tests.test_workflow.SegregationOfDutiesTests", "tests.test_foundation.AccessTests"),
            ("REC-05", "REC-06"),
            "A person with two accounts could still hold two roles; user management is out of scope."),
    Control("C-03", COSO_ACTIVITY, "Supervision (Supervisi)",
            "A supervisor releases funds, can reopen rejected cases with a written reason, sees oversight panels "
            "and runs the reconciliation. Supervisors cannot approve loans.",
            "core/workflow.py release_funds(), reopen(); views/home.py; views/controls.py", IMPLEMENTED,
            ("tests.test_workflow.StaleStateTests", "tests.test_reconciliation.ReconciliationTests"),
            ("REC-08",)),
    Control("C-04", COSO_ACTIVITY, "Accounting records and audit trail (Catatan Akuntansi & Audit Trail)",
            "Every action is written to an append-only, hash-chained audit log. Business tables (rule runs, "
            "extractions, reviews, approvals, disbursements, history) cannot be updated or deleted. Each state "
            "change commits together with its history row and audit entry. Every download is logged as "
            "export.downloaded (what, who, size, SHA-256; never the content), and the table toolbar's own CSV "
            "download is switched off (client.disableDataExport).",
            "core/audit.py; core/db.py triggers and transaction(); core/exports.py; ui/session.py audited_download(); "
            ".streamlit/config.toml", IMPLEMENTED,
            ("tests.test_foundation.AuditLogTests", "tests.test_workflow.IntegrityTests",
             "tests.test_exports.ExportAuditTests", "tests.test_exports.ExportConfigTests",
             "tests.test_ui.ExportScreenTests"),
            ("REC-01", "REC-02", "REC-03"),
            "The chain cannot detect removal of the newest entries, and the database file owner could drop the "
            "triggers (edits are still detected by the chain). The export entry is written when the download "
            "button is pressed, not when the browser receives the file. Hiding the table download is a screen "
            "setting only: screenshots, copying from the page and the browser's developer tools still work, and "
            "the setting can be overridden by whoever starts the server (config file or environment variable)."),
    Control("C-05", COSO_ACTIVITY, "Access controls, direct and indirect (Kontrol Akses)",
            "Direct: salted scrypt passwords, account lockout, a supervisor-only screen to lift a lock early with a "
            "written reason (audited, never for one's own account), an idle sign-out (SESSION_IDLE_MINUTES, default "
            "15, audited as session.timeout), role-based menus and permission checks inside every service call. Indirect: staff only reach data through the screens and services, and identifiers are "
            "masked on screen.",
            "core/auth.py unlock_account(); core/access.py; core/session_policy.py; ui/session.py enforce_idle_timeout(), "
            "require_permission(); views/accounts.py", PARTIAL,
            ("tests.test_foundation.AuthTests", "tests.test_foundation.UnlockTests", "tests.test_ui.PageAccessTests",
             "tests.test_ui.LockedAccountsScreenTests", "tests.test_foundation.SessionPolicyTests",
             "tests.test_ui.SessionTimeoutScreenTests"),
            (),
            "Demo accounts share one known password; no multi-factor login or password change. The idle sign-out runs "
            "when the page is next used (Streamlit has no timer), so an untouched tab stays on screen until the next "
            "click; an unsent form is lost."),
    Control("C-06", COSO_ACTIVITY, "Independent verification (Verifikasi Independen)",
            "Rules cross-check documents against each other and against the bank's own records, including a "
            "duplicate-pledge check (the SHA-256 of a collateral certificate number is compared with earlier, "
            "non-rejected applications; the first keeps the pledge, a later one is flagged). A compliance officer "
            "independently reviews flagged cases. The reconciliation re-performs the rules.",
            "core/rules/documents.py; core/cases.py pledge_hash(); core/workflow.py record_review(); "
            "core/reconciliation.py", IMPLEMENTED,
            ("tests.test_rules.SeededCaseTests", "tests.test_rules.DuplicatePledgeTests",
             "tests.test_rules.DuplicatePledgeStatusTests", "tests.test_workflow.ReviewGateTests"),
            ("REC-07", "REC-09"),
            "Document checks compare content only; they cannot detect forged paper or edited images (policy DOC-7). "
            "The duplicate check sees only this bank's own applications and cannot tell which holder is genuine "
            "(policy DOC-8); a certificate typed differently (other digits) is not recognised."),
    # --- the five COSO components -------------------------------------------------------------------------
    Control("K-01", COSO_COMPONENT, "Control environment",
            "Written policy with roles, a human-decides principle (APP-3, AI-1) and a project charter (CLAUDE.md).",
            "policy/credit_aml_policy.md; CLAUDE.md", IMPLEMENTED, ("tests.test_seed.PolicyConsistencyTests",)),
    Control("K-02", COSO_COMPONENT, "Risk assessment",
            "Credit, document and AML risks are rated by plain rules into flags with severity, a score and a risk "
            "level, tested against 27 planted cases.",
            "core/rules/", IMPLEMENTED, ("tests.test_rules.SeededCaseTests", "tests.test_seed.PlantedCaseTests")),
    Control("K-03", COSO_COMPONENT, "Control activities",
            "The six control activities above, plus the application and AI controls below.",
            "see C-01 to C-06", IMPLEMENTED),
    Control("K-04", COSO_COMPONENT, "Information and communication",
            "Policy Assistant answers with section citations; AI explanations translate rule results; the workflow "
            "tells each role what is waiting and why an action is blocked.",
            "views/policy_assistant.py; core/ai/service.py; ui/application_view.py", IMPLEMENTED,
            ("tests.test_ai.PolicyAnswerTests", "tests.test_ui.ContentTests")),
    Control("K-05", COSO_COMPONENT, "Monitoring",
            "Audit log viewer, reconciliation with 15 live checks, supervisor oversight panel and AI monitoring "
            "metrics (fallback rate, rejected extractions, blocked attempts).",
            "views/controls.py; views/audit_log.py; core/reconciliation.py", IMPLEMENTED,
            ("tests.test_reconciliation.ReconciliationTests",), ("REC-02",)),
    # --- COBIT ------------------------------------------------------------------------------------------
    Control("B-01", COBIT_PLATFORM, "Operating system security",
            "Not provided by the application. It relies on the host operating system's user account and file "
            "permissions.", "n/a", LIMIT, (), (),
            "Database file and logs are not encrypted at rest; protect the folder with the OS account."),
    Control("B-02", COBIT_PLATFORM, "Database security",
            "Parameterised queries only (every statement is a complete literal; no SQL is built from pieces, and a "
            "test scans the source for it), CHECK/UNIQUE/foreign-key constraints, append-only triggers, hashed "
            "passwords, no protected-attribute columns, no secrets stored.",
            "core/db.py; core/auth.py; core/reconciliation.py", PARTIAL,
            ("tests.test_foundation.AuditLogTests", "tests.test_workflow.IntegrityTests",
             "tests.test_sql_injection.NoAssembledSqlTests", "tests.test_sql_injection.HostileInputTests"),
            ("REC-02", "REC-12"), "SQLite has no user accounts or encryption; access is by file permission."),
    Control("B-03", COBIT_PLATFORM, "Network reliability",
            "The server listens on localhost only and mock mode makes no network calls. For the Gemini adapter, a "
            "rate-limit guard (requests/minute, tokens/minute, requests/day, kept in SQLite) blocks calls over the "
            "limits, a timeout or HTTP 429/5xx is retried at most once, duplicate requests are sent once, results "
            "are cached, and a failing, rate-limited or "
            "misbehaving model falls back to deterministic text instead of breaking the workflow.",
            ".streamlit/config.toml; core/ai/ratelimit.py; core/ai/gemini.py; core/ai/service.py fallbacks", PARTIAL,
            ("tests.test_ai.ExplanationTests", "tests.test_ai.ExtractionTests", "tests.test_gemini.RateLimitGuardTests",
             "tests.test_gemini.ServiceFallbackTests", "tests.test_gemini.SingleFlightTests"), (),
            "No TLS termination or redundancy: a local prototype. The Gemini adapter has only been tested against a "
            "fake transport, never the live service, and relies on the vendor's availability."),
    Control("B-04", COBIT_APP, "Input controls (input validation)",
            "Product limits, tenor, collateral, ID format, age and required documents are validated at entry and "
            "again before scoring. Database constraints back them up.",
            "core/rules/validation.py; core/intake.py", IMPLEMENTED,
            ("tests.test_rules.ValidationTests", "tests.test_workflow.IntakeTests"), ("REC-10",)),
    Control("B-05", COBIT_APP, "Processing controls",
            "Deterministic, versioned rules checked against ground-truth cases; atomic transactions; one approval "
            "per stage per rule run enforced by the database; re-running checks invalidates earlier reviews.",
            "core/rules/; core/workflow.py", IMPLEMENTED,
            ("tests.test_rules.SeededCaseTests", "tests.test_rules.RuleBoundaryTests",
             "tests.test_workflow.StaleStateTests"), ("REC-04", "REC-09"),
            "REC-09 leaves out the duplicate-pledge flag when it re-performs the rules, because that flag depends on "
            "whether an earlier application was rejected afterwards."),
    Control("B-06", COBIT_APP, "Output controls (output reconciliation)",
            "The reconciliation page recomputes totals and relationships from raw records: status vs history, "
            "approvals vs amount, funds released vs approved, audit coverage, identifiers in logs. Releasing funds "
            "first matches the borrower's account on file with the bank statement (otherwise nothing is released), "
            "then uses the next pre-numbered voucher (DV-000001, DV-000002 ...); REC-14 checks the sequence has no "
            "gaps and that every release went to the borrower's own account.",
            "core/reconciliation.py; core/workflow.py release_funds(), verify_borrower_account(); views/controls.py",
            IMPLEMENTED,
            ("tests.test_reconciliation.ReconciliationTests", "tests.test_reconciliation.FaultDetectionTests",
             "tests.test_workflow.DisbursementVoucherTests", "tests.test_workflow.BorrowerAccountTests",
             "tests.test_ui.BorrowerAccountScreenTests"),
            ("REC-01", "REC-03", "REC-08", "REC-11", "REC-14"),
            "The account is checked against the borrower's own bank statement and the account on file, both held in "
            "this database: there is no bank or ledger to confirm with, and no general-ledger posting. Releases made "
            "before vouchers existed have no voucher and are reported, not checked."),
    # --- Gen AI guardrails --------------------------------------------------------------------------------
    Control("G-01", AI_GUARD, "Hallucination",
            "Extracted values must appear in the document; explanations may contain only flags and numbers from "
            "the rule results; policy answers must cite supplied sections and add no numbers, else the policy "
            "text or a template is shown; unanswerable questions get 'Not covered by policy'.",
            "core/ai/guardrails.py; core/ai/service.py", IMPLEMENTED,
            ("tests.test_ai.ExplanationTests", "tests.test_ai.PolicyAnswerTests", "tests.test_ai.ExtractionTests"),
            ("REC-09",), "Tested against a deterministic mock and simulated bad models, not a live model. No sampling "
            "temperature is sent: Google's docs for Gemini 3.6 and 3.8 say temperature, top_p and top_k are ignored, "
            "so the paper's 'temperature 0.0' is replaced by strict prompts, low thinking and output validation."),
    Control("G-02", AI_GUARD, "Bias",
            "Gender, religion, ethnicity and marital status are not stored, are stripped from document text "
            "(lines such as 'Marital status: ...' or 'Status perkawinan: ...'), are absent from the facts given to "
            "the model, and questions about using them are refused with policy AI-2. The AI never scores, flags "
            "or decides.",
            "core/ai/masking.py; core/ai/guardrails.py check_question()", IMPLEMENTED,
            ("tests.test_ai.MaskingTests", "tests.test_ai.PolicyAnswerTests"), ("REC-12",),
            "Names and cities remain and can correlate with protected traits; they are not used by any rule. "
            "Only lines that start with a protected label are removed: a protected trait written inside a sentence "
            "makes the extraction fail rather than being rewritten. There is no parity audit."),
    Control("G-03", AI_GUARD, "Sensitive data leak",
            "ID and account numbers are replaced by placeholders before any model call, a second check in the "
            "provider base class blocks raw identifiers, screens show only the last 4 digits, audit entries hold "
            "hashes instead of text, and API keys come only from environment variables.",
            "core/ai/masking.py; core/ai/providers.py; ui/format.py", IMPLEMENTED,
            ("tests.test_ai.MaskingTests", "tests.test_ai.ExtractionTests", "tests.test_ai.ProviderConfigTests",
             "tests.test_gemini.GeminiAdapterTests"),
            ("REC-11",), "Only contiguous runs of 10+ digits count as identifiers; names are sent unmasked."),
    Control("G-05", AI_GUARD, "Prompt injection in documents",
            "Before any prompt is built, each document's text is scanned for phrases that give orders to a model "
            "(override instructions, role change, 'approve this loan', reveal secrets, notes addressed to the AI, "
            "chat-template markup, jailbreak words; English and Indonesian). A match quarantines the document: it "
            "is never sent to a model; the matching pattern names and a hash of the text (never the text) go to the "
            "append-only document_quarantine table and the audit log (ai.injection_blocked); a rejected extraction "
            "is stored; and the case gets the high-severity flag DOC_INJECTION_SUSPECTED, which sends it to "
            "document verification by a compliance officer. Fields from an earlier extraction of that document are "
            "no longer used. Policy questions that try the same are refused (G-01).",
            "core/ai/injection.py; core/ai/service.py extract_documents(); core/cases.py; core/rules/documents.py; "
            "core/db.py document_quarantine", PARTIAL,
            ("tests.test_ai.InjectionScanTests", "tests.test_ai.InjectionQuarantineTests",
             "tests.test_rules.InjectionFlagTests", "tests.test_seed.InjectionCaseTests",
             "tests.test_reconciliation.QuarantineCheckTests"),
            ("REC-15",),
            "A fixed phrase list: a rewording, a misspelling, spaced-out letters or another language gets through, "
            "and an innocent phrase that looks like an order costs a manual verification. The scan runs when AI "
            "extraction runs, so a seeded record that never goes through extraction is not scanned. The document "
            "cannot be replaced in this prototype: a real application with a quarantined document stays blocked at "
            "the input check and a clean one must be created. A case checked before a later extraction found the "
            "problem is reported by REC-09 and REC-15 but not blocked by the workflow."),
    Control("G-04", AI_GUARD, "Human decision boundary",
            "Requests to approve or reject are refused; explanations end with a statement that a human decides; "
            "approval always requires a human approver account.",
            "core/ai/guardrails.py; core/workflow.py", IMPLEMENTED,
            ("tests.test_ai.PolicyAnswerTests", "tests.test_workflow.SegregationOfDutiesTests"), ("REC-04",)),
]


def by_framework() -> dict[str, list[Control]]:
    out: dict[str, list[Control]] = {}
    for c in CONTROLS:
        out.setdefault(c.framework, []).append(c)
    return out


def to_markdown(controls=CONTROLS) -> str:
    lines = ["| ID | Framework | Control | Status | Implementation | Where | Tests | Live checks | Limitation |",
             "|---|---|---|---|---|---|---|---|---|"]
    for c in controls:
        cells = [c.id, c.framework, c.name, c.status, c.implementation, c.where, ", ".join(c.tests),
                 ", ".join(c.live_checks), c.limitation]
        lines.append("| " + " | ".join(x.replace("|", "/").replace("\n", " ") for x in cells) + " |")
    return "\n".join(lines)
