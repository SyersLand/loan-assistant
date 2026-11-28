# Business process: before and after the AI Loan Underwriting & Compliance Assistant

Sub-cycle: **Loan Disbursement & AML Verification** (Expenditure & Credit cycle, commercial/digital bank).

**About the "before" process.** The case description names three problems: slow underwriting, money-laundering (AML) risk, and non-compliant verification of collateral documents. The "before" steps below are an assumed typical manual process that fits those problems, written for this assignment. They are not measurements of a real bank. The "after" steps are what the prototype actually does, and each one points to the code or screen where you can see it.

All data in the prototype is synthetic. Thresholds (DSR 40%, LTV 80%, cash Rp 50 juta, second approver above Rp 500 juta, and so on) are invented policy assumptions in `policy/credit_aml_policy.md`.

## Before: manual process and its control problems

| # | Step | Who | Control problem |
|---|---|---|---|
| 1 | Customer submits paper or scanned documents (ID, payslip, bank statement, collateral certificate). | Analyst | Documents are retyped by hand, so input errors are likely and nothing checks the entry. |
| 2 | Analyst reads the documents and calculates income, debt service and collateral cover in a spreadsheet. | Analyst | **Slow.** Calculations differ between analysts; the formulas are not enforced. |
| 3 | Analyst compares names, IDs, dates and incomes across documents by eye. | Analyst | **Collateral and document verification is skipped or incomplete** under time pressure; no record shows what was checked. |
| 4 | Analyst screens for money-laundering patterns (large cash, many deposits just under a limit, money in and out within days) by scanning statements. | Analyst | **AML risk.** Patterns are easy to miss in long statements; screening is not consistent. |
| 5 | Analyst writes a recommendation; a manager signs. | Analyst, manager | The same person can prepare and approve; no rule forces a second approver for large loans. |
| 6 | Funds are released. | Operations | Release may not be tied to what was approved; the record of who did what is in emails or paper files. |
| 7 | Month-end: someone checks that approved and released amounts agree. | Accounting | Reconciliation is manual and after the fact. |

## After: with the assistant

| # | Step | Who / what | What changed | Control it carries |
|---|---|---|---|---|
| 1 | **Intake.** The analyst creates the application; entry is validated (amount and tenor limits per product, collateral for mortgages, required documents, ID format). | Analyst, rules | Bad input is refused at the door. | Input controls (COBIT); *Transaction authorization* starts here. |
| 2 | **Extraction.** The AI reads each document into fields. Every extracted value must literally appear in the document, or the extraction is rejected. | AI model (or mock) | Retyping is removed. | Hallucination guardrail; data-leak guardrail (IDs and account numbers masked before the model sees them). |
| 3 | **Rule checks.** Plain rules compute DSR, LTV, score and flags for credit, document consistency (names, ID numbers, birth dates, income and employer across documents; document age, future dates and expired ID; collateral owner and appraised-versus-claimed value) and AML (cash threshold, structuring, pass-through, turnover, watchlist, politically exposed person). | Rules engine, no AI | Same formulas every time; consistency checks run on every case; each flag cites the policy section and its evidence. | Processing controls; *Independent verification*; bias guardrail (no gender, religion or ethnicity anywhere). |
| 4 | **Explanation.** The AI turns the rule results into plain English. The text is rejected and replaced by a template if it invents a flag or number or gives approve/reject advice. | AI model (or mock) | Analysts read one clear summary instead of recalculating. | Hallucination guardrail; human decision boundary. |
| 5 | **Escalation.** AML or document flags require a compliance review (and document verification) before anyone can approve. A "not cleared" finding blocks approval. | Compliance officer | Risky cases cannot skip review. | *Independent verification*; *Supervision*. |
| 6 | **Approval.** One approver, or two different approvers above Rp 500 juta. The preparer can never approve. Flagged cases need a written reason. | Approver(s) | Rules are enforced by the system rather than by habit. | *Transaction authorization*; *Segregation of duties*; *Access control* (role permissions). |
| 7 | **Release.** Only the supervisor can release, only approved loans, only the approved amount, and not if they took part in the case. The supervisor can reopen a rejected case with a reason. | Supervisor | Release is tied to the approval record. | *Supervision*; *Segregation of duties*. |
| 8 | **Record keeping.** Every action goes into an append-only audit log; each entry carries a hash of the previous one. Entries hold hashes and statuses, not document text. | System | Who did what, when, is always answerable, and edits are detectable. | *Accounting records & audit trail*; database security. |
| 9 | **Reconciliation.** Fifteen checks recompute everything from raw records: status against history, approvals against the amount, separation of duties, funds released against approved, rule results reproduced, no identifiers in logs. | Supervisor, compliance officer | Reconciliation is on demand rather than month-end. | Output controls (COBIT); *Supervision*. |
| 10 | **Monitoring.** The supervisor sees how often AI text was replaced by a template, failed logins, blocked actions and AI calls used today. | Supervisor | The AI is watched like any other control. | COSO *Monitoring*; availability of the AI service (rate limit, retry, fallback). |

Flowcharts of both processes are in `process_before.mmd` and, in two parts, `process_after_part1.mmd` (steps 1 to 5) and `process_after_part2.mmd` (steps 6 to 10). In the flowcharts, step 5 of the before process is drawn as **5a** (analyst writes the recommendation) and **5b** (manager signs), and step 6 of the after process is drawn as **6a** (first approver) and **6b** (second, different approver, only above Rp 500 juta), and the audit log (step 8) is shown as a note because every step writes to it. Release (step 7) is drawn in an Operations lane; the supervisor still triggers it, as the table says.

## Which problem each change addresses

| Problem in the case | How the prototype addresses it | Where to see it |
|---|---|---|
| Slow underwriting | Extraction, scoring and a written explanation are produced in seconds from the stored documents. | Demo scenario 1; `scripts/run_demo.py` |
| AML risk | Four transaction-pattern rules (cash threshold, structuring, pass-through, turnover) plus watchlist and politically-exposed-person checks, with escalation to compliance that cannot be skipped. | Demo scenarios 3 and 5 (L022, L024) |
| Non-compliant verification of collateral documents | Ten consistency rules across ID, payslip, bank statement, employment letter and collateral certificate, including the collateral's registered owner and its appraised value against the value claimed. | Rule results tab; `core/rules/documents.py` |
| Weak internal control | Dual approval, segregation of duties, role permissions, audit trail, reconciliation. | Demo scenarios 4 and 6; Controls page |
| New Gen AI risks | Hallucination, bias and data-leak guardrails with a template fallback. | Demo scenario 8; Controls → Control mapping |

## What is deliberately not claimed

- **No measured time savings.** The prototype shows that the steps are automated, not how many minutes they save. A real evaluation would time the "before" and "after" processes on the same cases.
- **Detection is rule-based and limited to what the rules encode.** The planted test cases show each rule firing; they do not show how well the rules would perform on real traffic, and the thresholds are invented.
- **"Fraud detection" means consistency checking.** It compares what the documents say with each other and with the bank's own records. It cannot tell a forged image from a genuine one.
- **The AI does not decide.** It reads documents, writes explanations and answers policy questions. Scores, flags, reviews and approvals come from rules and people.
- **Mock mode proves the plumbing, not a real model's behaviour.** The Gemini adapter is tested with a simulated model only; its guardrails (strict output format, content checks, rate limits, fallback) are what keep an unreliable model from affecting decisions.
