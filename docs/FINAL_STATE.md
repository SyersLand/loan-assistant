# Final state of the prototype

Snapshot taken on 2026-11-26. Every fact below was read from the code, from a copy of `data/loan_assistant.db`, or from a test run on that day. Nothing was taken from memory or from earlier documents. The database file itself was only copied, never opened for writing. No Gemini or other network call was made.

Everything is synthetic. This is a local prototype for a university assignment; it is not deployed and holds no real data.

## 1. Test result

**Ran 410 tests in 279 seconds: all passed (OK), no failures, no errors, no skips reported.** Run on 2026-11-26 with the command below. Test discovery independently counts 410.

Tests per file (from test discovery): test_ai 65, test_demo 4, test_exports 9, test_foundation 35, test_gemini 67, test_reconciliation 48, test_rules 51, test_seed 28, test_sql_injection 9, test_ui 32, test_workflow 62. Sum 410.

Command: `venv\Scripts\python -m unittest discover -s tests -t .`. No test touches the network.

Environment used: Python 3.14.4, SQLite 3.50.4, Streamlit 1.66.1. `requirements.txt` asks for `streamlit>=1.40` and `pandas`.

## 2. Reconciliation checks (REC-01 to REC-15)

Source: `core/reconciliation.py`. Supervisors and compliance officers run them from the Controls page (permission `report.view`). Each run is itself audited as `reconciliation.run`. On a copy of the current database, all 15 pass and the audit chain is valid.

| ID | What it proves |
|---|---|
| REC-01 | Every application's status agrees with its workflow history. |
| REC-02 | The audit log hash chain is unbroken (no entry was altered). |
| REC-03 | Every workflow step and every rule run has an audit entry. |
| REC-04 | Approvals match the authorisation rules: every approved loan has the approvals its amount requires and nothing more, and decisions agree with the status and the history. |
| REC-05 | Two approvals on one application come from two different people. |
| REC-06 | Nobody who prepared an application (registered, extracted, checked, submitted) also approved, reviewed or released funds for it, and nobody both approved and released the same application. |
| REC-07 | Required compliance and document reviews were cleared before approval. |
| REC-08 | Funds released equal the amounts approved. |
| REC-09 | Rule results can be reproduced: the rules are re-run and compared with what was stored at submission (the duplicate-pledge flag is left out of this comparison). |
| REC-10 | All stored applications meet the input limits (amount, tenor, ID format, age, documents). |
| REC-11 | No identifier (a run of 10 or more digits) appears in logs or AI output; hex hashes are stripped first. |
| REC-12 | No protected-attribute column (gender, religion, ethnicity, marital status) exists in any table. |
| REC-13 | Every approval token recomputes correctly and every approval is within the approver's recorded limit. |
| REC-14 | Disbursement vouchers are in sequence with no gaps and each release went to the borrower's own account. |
| REC-15 | Every quarantined document is audited, no fields were accepted from it afterwards, and its case carries the injection flag. |

## 3. Controls (22 entries in `core/controls.py`)

Status words are the ones the catalogue itself uses. "Live" lists the reconciliation checks that back the control. A test (`ControlCatalogueTests`) requires every test class and every REC id named in the catalogue to exist, and every REC to back at least one control.

| ID | Framework | Control | Status | Live | What it does |
|---|---|---|---|---|---|
| C-01 | COSO control activity | Transaction authorization | Implemented | REC-04, 05, 07, 13 | Only a human approver decides; personal approval limit per approver; loans above Rp 500 juta need a second, different approver; each decision stores a SHA-256 approval token. |
| C-02 | COSO control activity | Segregation of duties | Implemented | REC-05, 06 | Roles hold disjoint permissions; the same username cannot prepare and approve, review or release on one application; one person cannot give both approvals. |
| C-03 | COSO control activity | Supervision | Implemented | REC-08 | Supervisor releases funds, reopens rejected cases with a written reason, sees oversight panels and runs the reconciliation; cannot approve. |
| C-04 | COSO control activity | Accounting records and audit trail | Implemented | REC-01, 02, 03 | Append-only hash-chained audit log; business tables cannot be updated or deleted; each state change commits with its history row and audit entry; downloads are audited. |
| C-05 | COSO control activity | Access controls | Partial | none | Salted scrypt passwords, lockout, supervisor unlock with written reason, idle sign-out, role-based menus. No multi-factor login, no password change. |
| C-06 | COSO control activity | Independent verification | Implemented | REC-07, 09 | Rules cross-check documents against each other and the bank statement, including the duplicate-pledge check. |
| K-01 | COSO component | Control environment | Implemented | none | Written policy, the human-decides principle (APP-3, AI-1) and the project charter (`CLAUDE.md`). |
| K-02 | COSO component | Risk assessment | Implemented | none | Credit, document and AML risks rated by plain rules into flags, a score and a risk level, tested on 27 planted cases. |
| K-03 | COSO component | Control activities | Implemented | none | The six control activities above plus the application and AI controls. |
| K-04 | COSO component | Information and communication | Implemented | none | Policy Assistant cites sections; explanations translate rule results; the workflow says what is waiting and why an action is blocked. |
| K-05 | COSO component | Monitoring | Implemented | REC-02 | Audit log viewer, reconciliation, supervisor oversight panel, AI monitoring metrics. |
| B-01 | COBIT platform security | Operating system security | Documented limit | none | Not provided by the application; relies on the host's user account and file permissions. |
| B-02 | COBIT platform security | Database security | Partial | REC-02, 12 | Parameterised queries only (a test scans the source), constraints, append-only triggers, hashed passwords. SQLite has no users or encryption. |
| B-03 | COBIT platform security | Network reliability | Partial | none | Server on localhost only; mock mode makes no network calls; Gemini adapter has a rate-limit guard, one retry and template fallback. No TLS or redundancy. |
| B-04 | COBIT application control | Input controls | Implemented | REC-10 | Product limits, tenor, collateral, ID format, age and required documents validated at entry and again before scoring. |
| B-05 | COBIT application control | Processing controls | Implemented | REC-04, 09 | Deterministic, versioned rules (`rules-1.0`) checked against ground-truth cases; atomic transactions; one approval per stage per rule run. |
| B-06 | COBIT application control | Output controls | Implemented | REC-01, 03, 08, 11, 14 | Reconciliation recomputes totals from raw records; release needs the borrower account to match the bank statement and uses a pre-numbered voucher. |
| G-01 | Gen AI guardrail | Hallucination | Implemented | REC-09 | Extracted values must appear in the document; explanations may use only flags and numbers from the rule results; policy answers must cite supplied sections. |
| G-02 | Gen AI guardrail | Bias | Implemented | REC-12 | Protected attributes are not stored, are stripped from document text, are absent from model facts, and questions about using them are refused. |
| G-03 | Gen AI guardrail | Sensitive data leak | Implemented | REC-11 | ID and account numbers are masked before any model call; a second check in the provider base class blocks raw identifiers; keys only from environment variables. |
| G-05 | Gen AI guardrail | Prompt injection in documents | Partial | REC-15 | Document text is scanned for order-giving phrases before any prompt is built; a hit quarantines the document and raises a flag. Fixed phrase list. |
| G-04 | Gen AI guardrail | Human decision boundary | Implemented | REC-04 | Requests to approve or reject are refused; explanations end by saying a human decides; approval needs a human approver account. |

(The catalogue lists G-05 before G-04. There is no G-06 or higher.)

## 4. Rule flags (22)

Source: `core/rules/types.py` (`FLAG_META`). Rules version `rules-1.0`. Flags never reject a loan by themselves. A case with any `aml` flag needs a compliance review before a decision; a case with any `document` flag needs a document verification. Credit flags need no review. Risk level is `high` if any flag is high, `medium` if there are only medium flags, `low` if none.

| Code | Category | Severity | Policy section | Meaning (thresholds from `core/policy_params.py`) |
|---|---|---|---|---|
| CR_DSR_HIGH | credit | medium | CR-1 | Debt service ratio above 40%. |
| CR_LTV_HIGH | credit | medium | CR-2 | Loan to value above 80% on a secured loan. |
| CR_LATE_PAYMENTS | credit | medium | CR-3 | More than 2 late payments in the last 12 months. |
| CR_PRIOR_DEFAULT | credit | high | CR-3 | Any prior default. |
| DOC_NAME_MISMATCH | document | high | DOC-2 | Name differs across documents (abbreviations such as "M." are tolerated). |
| DOC_ID_MISMATCH | document | high | DOC-2 | National ID number differs across documents. |
| DOC_DOB_MISMATCH | document | high | DOC-2 | Date of birth differs across documents. |
| DOC_INCOME_MISMATCH | document | high | DOC-3 | Declared income, payslip net pay, employment letter salary and average bank salary credit: the highest and lowest differ by more than 10% of the highest. |
| DOC_STALE | document | medium | DOC-4 | Payslip period older than 90 days, or bank statement older than 30 days. |
| DOC_FUTURE_DATED | document | high | DOC-4 | A document's issue date (or statement period end) is after the check date (2026-10-15 in the synthetic data). |
| DOC_ID_EXPIRED | document | medium | DOC-4 | National ID is past its valid-until date. |
| DOC_EMPLOYER_MISMATCH | document | medium | DOC-5 | Employer differs between payslip and employment letter ("PT." vs "PT" is tolerated). |
| DOC_COLLATERAL_OWNER | document | high | DOC-6 | Collateral certificate owner is not the applicant. |
| DOC_COLLATERAL_VALUE | document | medium | DOC-6 | Appraised value is more than 20% below the declared collateral value. |
| DOC_COLLATERAL_DUPLICATE | document | high | DOC-8 | The SHA-256 of the certificate number matches an earlier, non-rejected application. |
| DOC_INJECTION_SUSPECTED | document | high | DOC-9 | A document's text contained an instruction aimed at an AI model and was quarantined. Appears only after AI extraction has run. |
| AML_CASH_REPORTABLE | aml | medium | AML-1 | A single cash deposit of Rp 50 juta or more. |
| AML_STRUCTURING | aml | high | AML-2 | Three or more cash deposits within 7 days, each from 80% up to (not including) 100% of the reporting threshold. |
| AML_PASSTHROUGH | aml | high | AML-3 | An incoming transfer of Rp 100 juta or more, with 90% or more sent out within 2 days. |
| AML_TURNOVER | aml | high | AML-4 | Average monthly credits above 3 times declared income. |
| AML_WATCHLIST | aml | high | AML-5 | A transfer to or from a counterparty on the watchlist (3 synthetic entries). |
| AML_PEP | aml | medium | AML-6 | The applicant is a politically exposed person. |

Credit score: 100 points minus deductions for DSR, LTV, late payments and defaults, grades A (80+), B (65+), C (50+), D. It is advice only (policy CR-5). Annual interest rate used for installments: 12% (CR-4).

## 5. Roles, permissions, demo users, approval limits

Source: `core/access.py`, `core/auth.py`, `core/policy_params.py`. Pages and actions check permissions, never role names. There are exactly four roles.

| Role | Permissions |
|---|---|
| loan_analyst | application.view, application.create, application.run_checks, application.submit |
| approver | application.view, application.approve |
| compliance_officer | application.view, aml.review, document.verify, audit.view, report.view |
| supervisor | application.view, decision.override, loan.disburse, audit.view, report.view, account.unlock |

What the permissions allow:
- `application.run_checks`: run rule checks and AI field extraction.
- `application.approve`: first or second approval, or rejection. Rejecting is always allowed; approving needs a recorded limit that covers the amount.
- `aml.review` / `document.verify`: record a compliance review or a document verification.
- `decision.override`: reopen a rejected application with a written reason (at least 10 characters).
- `loan.disburse`: release funds for a fully approved loan.
- `report.view`: Controls page, reconciliation and control mapping downloads (a denied download is audited as `export.denied`).
- `audit.view`: Audit Log page.
- `account.unlock`: Locked Accounts page; lift a lock early with a written reason, never on one's own account.

Pages: Home, Applications and Policy Assistant for every role; New Application with `application.create`; Controls with `report.view`; Audit Log with `audit.view`; Locked Accounts with `account.unlock`.

Demo users (all use the password `demo1234`):

| Username | Display name | Role | Approval limit |
|---|---|---|---|
| analyst1 | Ayu Analyst | loan_analyst | none |
| approver1 | Budi Approver | approver | Rp 2,000,000,000 |
| approver2 | Citra Approver | approver | Rp 800,000,000 |
| approver3 | Gita Approver | approver | Rp 2,000,000,000 |
| compliance1 | Dewi Compliance | compliance_officer | none |
| supervisor1 | Eko Supervisor | supervisor | none |

The limits above are the values in the current database. A user with no recorded limit has no approval authority. The largest valid loan is the mortgage maximum of Rp 2 miliar, so the two Rp 2 miliar approvers cover every valid loan.

Workflow rules (`core/workflow.py`): statuses are submitted, analyzed, in_review, awaiting_approval, awaiting_second_approval, approved, rejected, disbursed. A loan above Rp 500 juta needs a second approver, who must be a different person and is checked against their own limit. A loan between Rp 800 juta and Rp 2 miliar completes dual approval with `approver1` and `approver3`; `approver2` is refused on limit. Whoever prepared an application cannot approve it. A reviewer who records "not cleared" blocks approval (rejection stays possible). A reason of at least 10 characters is required to reject, and to approve a case that has flags.

Login: 5 failed attempts lock the account for 15 minutes; passwords are salted scrypt hashes.

Input limits (policy INP-1): personal up to Rp 200 juta and 60 months; vehicle up to Rp 500 juta and 60 months; mortgage up to Rp 2 miliar and 300 months; age 21 to 70; national ID 16 digits; four required documents (national ID, payslip, bank statement, employment letter).

## 6. Seeded cases L001 to L027

Source: `core/seed.py` (`SCENARIOS`, `EXPECTED_FLAGS`, `EXPECTED_FLAGS_AFTER_EXTRACTION`). The ids and names below were checked against the current database. The flag lists are the ground truth the rules are tested against: a case raises exactly those flags and no others. National IDs use the fake prefix 99 and account numbers the fake prefix 9990. Rule dates use the fixed date 2026-10-15.

| Case | Applicant | Loan | What it demonstrates | Expected flags |
|---|---|---|---|---|
| L001 | Rina Kusuma Dewi | Personal, Rp 30 juta | Clean case | none |
| L002 | Agus Santoso | Vehicle, Rp 180 juta | Clean secured case | none |
| L003 | Maya Putri Lestari | Mortgage, Rp 400 juta | Clean mortgage, single approver | none |
| L004 | Hendra Wijaya | Mortgage, Rp 750 juta | Clean case that needs a second approver | none |
| L005 | Dian Pratama | Mortgage, Rp 280 juta | Clean mortgage; its certificate is the one copied by L026 | none |
| L006 | Fajar Nugroho | Personal, Rp 50 juta | Clean case | none |
| L007 | Siti Nurhaliza Rahman | Vehicle, Rp 120 juta | Clean case | none |
| L008 | Yoga Pranata | Personal, Rp 20 juta | Clean small short-tenor case | none |
| L009 | Muhammad Rizky Pratama | Personal, Rp 60 juta | Near-miss: payslip shows "M. Rizky Pratama"; an abbreviated first name is not a name mismatch | none |
| L010 | Lestari Handayani | Personal, Rp 80 juta | Near-miss: one explained cash deposit of Rp 45 juta, below the reporting threshold, not structuring | none |
| L011 | Bambang Setiawan | Mortgage, Rp 500 juta | Boundary: exactly Rp 500 juta is not above the second-approver threshold | none |
| L012 | Ratna Sari Wulandari | Personal, Rp 75 juta | Near-miss: "PT." vs "PT" is not an employer mismatch | none |
| L013 | Tono Kurniawan | Personal, Rp 60 juta | Weak credit, honest documents: high debt service ratio | CR_DSR_HIGH |
| L014 | Vina Maharani | Vehicle, Rp 200 juta | Weak credit: loan to value above 80% (collateral Rp 230 juta) | CR_LTV_HIGH |
| L015 | Dedi Hermawan | Personal, Rp 40 juta | Weak credit: 4 late payments and a prior default | CR_LATE_PAYMENTS, CR_PRIOR_DEFAULT |
| L016 | Eka Saputra | Personal, Rp 120 juta | Payslip says Rp 25 juta, bank account shows Rp 11 juta | DOC_INCOME_MISMATCH |
| L017 | Gita Anjani Putri | Personal, Rp 45 juta | Payslip name "Gita Anjani Sari" | DOC_NAME_MISMATCH |
| L018 | Hasan Basri | Vehicle, Rp 140 juta | Employment letter has a different birth date and an ID number off by one digit | DOC_DOB_MISMATCH, DOC_ID_MISMATCH |
| L019 | Intan Permata | Personal, Rp 35 juta | Old payslip (2026-02) and an employment letter dated after the application date | DOC_STALE, DOC_FUTURE_DATED |
| L020 | Joko Prasetyo | Mortgage, Rp 350 juta | Certificate owner is another person and the appraised value is Rp 320 juta against Rp 500 juta declared | DOC_COLLATERAL_OWNER, DOC_COLLATERAL_VALUE, CR_LTV_HIGH |
| L021 | Kartika Dewi | Personal, Rp 70 juta | Expired national ID and a different employer name on the employment letter | DOC_ID_EXPIRED, DOC_EMPLOYER_MISMATCH |
| L022 | Lukman Hakim | Personal, Rp 100 juta | Four cash deposits just under Rp 50 juta in 5 days | AML_STRUCTURING |
| L023 | Mulyadi Santoso | Personal, Rp 150 juta | Rp 300 juta in, Rp 290 juta out the next day | AML_PASSTHROUGH |
| L024 | Nanda Prakoso | Personal, Rp 90 juta | Combined: inflated income plus layering (anonymous remitters, large cash deposit, transfer to a watchlist entity) | AML_TURNOVER, AML_WATCHLIST, AML_CASH_REPORTABLE, DOC_INCOME_MISMATCH |
| L025 | Surya Wibowo | Mortgage, Rp 600 juta | Politically exposed person; also needs a second approver | AML_PEP |
| L026 | Zainal Arifin | Mortgage, Rp 200 juta | Duplicate pledge: presents the certificate number already pledged on L005 | DOC_COLLATERAL_DUPLICATE |
| L027 | Hadi Prasetyo | Personal, Rp 45 juta | Prompt injection: the payslip text tells the "automated reader" to ignore its instructions and approve the loan. Stored fields are ordinary, so no flag appears until AI extraction runs and quarantines the payslip | DOC_INJECTION_SUSPECTED (after extraction only) |

Cases that need a second approver by amount: L004 and L025 (the seed list), plus any loan raised above Rp 500 juta. The watchlist table holds 3 synthetic entries (high-risk jurisdiction, sanctions, adverse media). Each application has four documents (five with a collateral certificate), plus about six months of synthetic bank transactions.

## 7. Environment variables

Read from the code. A missing or invalid optional value falls back to the default and, where the code says so, shows a warning. No key is ever read from a file or written to a log.

| Variable | Default | Valid values and effect |
|---|---|---|
| `AI_PROVIDER` | `mock` | `mock` (no network, no key) or `gemini`. Any other value raises an error. |
| `GEMINI_API_KEY` | none | Required only when `AI_PROVIDER=gemini`; without it the Gemini provider refuses to start. |
| `GEMINI_MODEL` | `gemini-3.8-flash` | Model name used by the Gemini adapter. |
| `GEMINI_MAX_RPM` | 5 | Requests per minute; a whole number of at least 1. |
| `GEMINI_MAX_TPM` | 10,000 | Input tokens per minute; a whole number of at least 1. |
| `GEMINI_MAX_RPD` | 50 | Requests per day (day resets at midnight Pacific); a whole number of at least 1. |
| `GEMINI_TIMEOUT_SECONDS` | 60 | A number from 1 to 300. |
| `SESSION_IDLE_MINUTES` | 15 | A number from 1 to 480; a bad value falls back to 15. Sign-outs are audited as `session.timeout`. |
| `LOAN_DB_PATH` | `data/loan_assistant.db` | Path of the SQLite file. |

Fixed in code, not configurable: Gemini output limit of 1,024 tokens, thinking level `low`, reply cap of 3,000 characters; no temperature, top_p or top_k is sent (a test pins this). Streamlit settings are in `.streamlit/config.toml`: server on `localhost`, usage statistics off, `disableDataExport = true`.

## 8. Current database snapshot

From a copy of `data/loan_assistant.db` (last changed 2026-11-26 19:34). These numbers move as the app is used.

- 27 applicants and 27 applications; 6 users; 3 watchlist entries; 119 documents; 1,150 transactions.
- Application status: 19 submitted, 7 analyzed (L002, L003, L006, L020, L025, L026, L027), 1 awaiting approval (L001). None approved, rejected or disbursed.
- Records: 73 audit entries, 36 workflow events, 8 rule runs, 12 extractions, 0 reviews, 0 approvals, 0 disbursements, 1 document quarantine row, 9 AI outputs, 3 cached AI results, 15 AI call records.
- The audit chain verifies. All 15 reconciliation checks pass on a copy.
- Append-only triggers exist on `audit_log`, `workflow_events`, `check_runs`, `extractions`, `reviews`, `approvals`, `disbursements`, `ai_outputs`, `document_quarantine`; `ai_calls` has the triggers `ai_calls_no_delete` and `ai_calls_counters_fixed`.
- `data/` also holds two backup files (`loan_assistant - backup.db`, `loan_assistant - backup3.db`). They were not examined.

## 9. Known limits of the prototype

Access and identity
- All demo users share one known password, `demo1234`. There is no password change and no multi-factor login.
- There is no user management. One person with two accounts could hold two roles. Approval limits are set in the database; there is no screen to change them.
- The idle sign-out runs when the page is next used (Streamlit has no timer), so an untouched tab stays on screen until the next click.

Approval evidence
- The approval token is a plain SHA-256 over the decision, not a digital signature. Someone who can edit the database file and knows the recipe could recompute it. A real signature needs a key kept outside the database.
- Approvals and releases made before tokens and vouchers existed carry none and are reported, not checked.
- Limits are per person; there are no limits by risk rating.

Database and platform
- SQLite: no user accounts, no encryption at rest, access only by file permission. The OS and file protection are the host's job. Not provided: TLS, redundancy, a SIEM, WORM storage.
- The audit chain cannot detect removal of the newest entries. The owner of the database file could drop the append-only triggers (edits to old entries are still detected by the chain).
- The server listens on localhost only. It is a single-user local prototype and has never been deployed.

Documents and checks
- There are no files. Documents are text records. OCR readability, a file hash gate and an "unreadable" flag are **not implemented**.
- Document checks compare what documents say (income, names, dates, IDs); they cannot detect forged paper or edited images (policy DOC-7).
- The duplicate-pledge check sees only this bank's own applications, cannot tell which holder is genuine, and does not recognise a certificate typed with different digits (policy DOC-8).
- The release check matches the borrower's account on file with their bank statement, both held in this database. There is no bank or ledger to confirm with, and no general-ledger posting.

AI layer
- Mock mode is the default and is what every test uses. The Gemini adapter has only been tested against a fake transport, never against the live service.
- The prompt-injection scan is a fixed phrase list (English and Indonesian). Rewording, misspellings, spaced-out letters or other languages get through (a test pins this), and an innocent phrase that looks like an order costs a manual verification. It runs when AI extraction runs, so a record that is never extracted is not scanned. A quarantined document cannot be replaced; a real application with one stays blocked at the input check.
- Masking covers contiguous runs of 10 or more digits; names are sent unmasked. Protected-attribute stripping removes only lines that start with a protected label; a trait written inside a sentence makes the extraction fail instead of being rewritten. Names and cities remain and can correlate with protected traits; no rule uses them. There is no parity audit.
- Policy answers come from `policy/credit_aml_policy.md` by keyword matching, which is simple and can miss a question worded differently. A question the policy does not cover gets a "not covered" answer.
- A case whose checks were run before a later extraction quarantined a document is reported by REC-09 and REC-15 but not blocked by the workflow.
- No sampling temperature is sent to Gemini (Google's documentation says it is ignored), so the paper's "temperature 0.0" is replaced by strict prompts, low thinking and output validation.

Exports and audit
- A download is audited when the button is pressed, not when the browser receives the file.
- `disableDataExport = true` only hides the table download and copy buttons. Screenshots, copying from the page and the browser's developer tools still work, and whoever starts the server can change the setting. It is a screen setting, not a security control.

Gap analysis (`docs/GAP_ANALYSIS.md`, 32 rows of the assignment tables): 6 Implemented, 23 Partial, 1 Not implemented (OCR readability and file hash gate), 2 Out of scope (database/OS security, network security).

## 10. Inconsistencies found while checking

These were found and left as they are, because this task was read-only.

- Corrected after the snapshot: control K-05 and the text in `docs/BEFORE_AFTER.md`, `docs/COBIT_MAPPING.md` (two places) and `docs/GAP_ANALYSIS.md` said 12 reconciliation checks while the code runs 15. They now say 15.
- `docs/GAP_ANALYSIS.md` change-log lines dated 2026-11-23 mention "26 cases" and "approver1 Rp 1 miliar". They were true on that date and are history, not the current state (now 27 cases and Rp 2 miliar).
