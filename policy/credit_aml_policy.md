# Credit, Documentation and AML Policy (SYNTHETIC)

> Coursework document. The figures below are assumptions for a student prototype, not the rules of any real bank or regulator. The assistant may quote only this text.

## 1. Approval authority

**APP-1 Dual approval.** Every loan needs one approver. A loan above Rp 500,000,000 needs a second approver. A loan of exactly Rp 500,000,000 needs one.

**APP-2 Segregation of duties.** The person who registers or analyses an application cannot approve it. The second approver must be a different person from the first approver. Compliance and supervisor roles do not approve loans.

**APP-3 Human decision.** Only a human approver can approve or reject a loan. System scores, flags and AI text are advice and never a decision.

**APP-4 Escalation reviews.** A case with AML flags needs a compliance review, and a case with document flags needs document verification. Both are done by a compliance officer, who records a finding of cleared or not cleared with written notes. An approver cannot decide a case until its required reviews are recorded, and cannot approve a case that was not cleared (the approver may reject it).

**APP-5 Written reasons.** A rejection always needs a written reason. So does an approval of a case that has any flag.

**APP-6 Disbursement.** Only a fully approved loan can be disbursed. A supervisor releases the funds, and the supervisor must not be one of the approvers of that loan. The amount released equals the approved amount.

**APP-7 Reopening.** A supervisor may reopen a rejected application with a written reason. It then goes through the rule checks, reviews and approvals again from the start.

**APP-8 Approval authority and tokens.** Each approver has a personal approval ceiling in rupiah and may approve only loans up to that amount. An approver with no recorded ceiling cannot approve. Any approver may reject a loan of any size. Every approval or rejection receives an approval token, a SHA-256 hash that binds the decision to the application, the rule run, the amount, the reason and the approver. The reconciliation recomputes each token. The token is a hash, not a digital signature.

## 2. Application input

**INP-1 Input limits.** An application is rejected at entry if any of these fail: the amount is positive and within the product limit (personal Rp 200,000,000, vehicle Rp 500,000,000, mortgage Rp 2,000,000,000); the tenor is within the product maximum (personal 60 months, vehicle 60 months, mortgage 300 months); the national ID number has 16 digits; declared income is positive; the applicant is between 21 and 70 years old; secured products (vehicle, mortgage) state collateral; and all required documents are present (see DOC-1).

## 3. Credit assessment

**CR-1 Debt service ratio (DSR).** DSR is the new monthly installment plus existing monthly debt payments, divided by monthly net income. DSR above 40% is a credit flag.

**CR-2 Loan to value (LTV).** For secured loans, LTV is the loan amount divided by the appraised value on the collateral certificate (not the value claimed by the applicant). LTV above 80% is a credit flag.

**CR-3 Repayment history.** More than 2 late payments in the last 12 months is a credit flag. Any prior default is a credit flag.

**CR-4 Installment calculation.** The installment is a level annuity payment at an annual interest rate of 12%.

**CR-5 Credit score.** The score starts at 100 points. Deduct for DSR: up to 30% none, over 30% to 40% 10 points, over 40% to 60% 30 points, over 60% 45 points. Deduct for LTV on secured loans: up to 60% none, over 60% to 80% 10 points, over 80% 25 points. Deduct 5 points per late payment in the last 12 months (at most 20) and 30 points per prior default (at most 60). Grade A is 80 or more, B is 65 to 79, C is 50 to 64, D is below 50. The score is advice for the human approver and never a decision.

## 4. Document verification

**DOC-1 Required documents.** Every application needs a national ID card, a payslip, a bank statement and an employment letter. Secured loans also need a collateral appraisal certificate.

**DOC-2 Identity consistency.** The applicant's name, national ID number and date of birth must agree across all documents. Abbreviations of a given name (for example "M." for "Muhammad") and formatting differences ("PT." versus "PT") are acceptable. A different family name, or a different ID number or date of birth, is an inconsistency.

**DOC-3 Income consistency.** Declared income, payslip net pay, employment letter salary and the average monthly salary credit on the bank statement must agree within 10% of each other.

**DOC-4 Freshness and dates.** The payslip period must be within 90 days of the application date. The bank statement must end within 30 days of the application date. No document may be dated after the application date. The national ID must still be valid on the application date.

**DOC-5 Employer consistency.** The employer named on the payslip and on the employment letter must be the same organisation.

**DOC-6 Collateral.** The registered owner on the collateral certificate must be the applicant. The appraised value must not be more than 20% below the value the applicant claimed.

**DOC-7 Scope of the check.** Document checks compare what documents say. They do not detect forged paper, edited images or fake stamps. Suspected forgery goes to a human reviewer.

**DOC-8 Duplicate pledge.** A collateral certificate number is compared, as a SHA-256 hash that ignores case and punctuation, with the certificates of earlier applications that were not rejected. The first application keeps the pledge. A later application that presents the same certificate is flagged and goes to document verification. The check cannot tell which of the two holders is genuine.

**DOC-9 Orders hidden in documents.** Before any text reaches an AI model it is scanned for phrases that try to give the model orders, such as telling it to ignore its rules, to approve a loan or to reveal hidden settings. A document with such a phrase is quarantined: no model ever receives it, the event is written to the audit log, and the case is flagged for document verification by a compliance officer, who decides. The scan is a phrase list, so it is a safety net and not a guarantee.

## 5. Anti-money laundering (AML)

**AML-1 Cash reporting.** A single cash deposit of Rp 50,000,000 or more is reportable and is flagged.

**AML-2 Structuring.** Three or more cash deposits within 7 days, each between 80% and 100% of the cash reporting threshold (Rp 40,000,000 up to, but not including, Rp 50,000,000), are flagged as possible structuring. A single explained deposit below the threshold is not structuring.

**AML-3 Pass-through.** An incoming transfer of Rp 100,000,000 or more, followed within 2 days by outgoing transfers of at least 90% of that amount, is flagged as pass-through activity.

**AML-4 Turnover versus income.** If total credits over the review period, averaged per month, exceed 3 times the declared monthly income, the account is flagged for unexplained turnover.

**AML-5 Watchlist.** A transfer to or from a counterparty on the watchlist is flagged.

**AML-6 Politically exposed persons (PEP).** A PEP applicant is flagged for enhanced due diligence by the compliance officer, whatever the loan amount.

**AML-7 Review.** A flagged case goes to the compliance officer, who records a finding. Flags do not reject a loan automatically.

## 6. Use of AI

**AI-1 Role of AI.** AI may extract fields from documents and write explanations of rule results. AI does not calculate scores, raise flags or make decisions.

**AI-2 Protected attributes.** Gender, religion, ethnicity and marital status are not collected and are never used as inputs to scoring, flags or prompts. Lines that state them in a document are removed before any text reaches a model.

**AI-3 Data protection.** National ID numbers and account numbers are masked before any text is sent to an AI model.

**AI-4 Policy-only answers.** The assistant answers policy questions only from this document, cites the section ID, and says "not covered by policy" when the answer is not here.

## 7. Records

**AUD-1 Audit trail.** Every user action and system action is recorded in an append-only audit log with time, user, role and action. Entries cannot be edited or deleted.

**AUD-2 Reconciliation.** Supervisors and compliance officers run the reconciliation to confirm that statuses, approvals, disbursements, audit entries and rule results agree with each other. Every run is recorded in the audit log, and any failed check is investigated.
