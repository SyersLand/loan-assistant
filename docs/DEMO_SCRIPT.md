# Demo script (click-through)

Start the app: `venv\Scripts\streamlit run app.py`. All users have the password `demo1234`.
To see everything happen without clicking, run `venv\Scripts\python scripts\run_demo.py`.

Tip: sign in as one role per browser window (use a private window for the second one), or sign out between steps.

| User | Role |
|---|---|
| `analyst1` | Loan analyst |
| `approver1`, `approver2`, `approver3` | Approvers |
| `compliance1` | Compliance officer |
| `supervisor1` | Supervisor |

## Case 1: a clean loan, start to finish (L001, Rp 30 juta)
1. `analyst1` → **Applications** → select **L001** → **Documents** tab → *Extract fields with AI*. Every document says "extracted ✓". Note the IDs show only their last 4 digits.
2. **Rule results** tab → *Run rule checks*. Score 100 (A), no flags.
3. **Workflow** tab → *Submit for approval*.
4. `approver1` → **Home** shows L001 under "Waiting for you" → Open → *Record decision* (approve). No reason needed because there are no flags.
5. `supervisor1` → L001 → *Release Rp 30,000,000*. Before the button, the screen says the borrower account (last 4 digits) matches the bank statement. Status: Disbursed, with the first voucher, **DV-000001**.
   To see the account check refuse a release, run `venv\Scripts\python scripts\run_demo.py` (step 4c): the bank statement is changed to another account, the release is blocked, and it goes through once the account matches again.

## Case 2: a credit flag needs a written reason (L013, DSR 67%)
1. `analyst1`: run checks on **L013** and submit. The flag `CR_DSR_HIGH` shows with its evidence.
2. **AI assistant** tab → *Explain these results*. The text mentions the flag and ends with "A human approver makes the final decision".
3. `approver1`: try to approve with an empty reason → blocked. Enter a reason → approved.

## Case 3: an AML flag stops at compliance (L022, structuring)
1. `analyst1`: run checks and submit **L022**. Status: *In compliance review*.
2. `approver1` opens L022: there is no decision form.
3. `compliance1` → L022 → *Compliance review* → finding *cleared* with notes → status *Awaiting approval*.
4. `approver2` approves (reason required, the case has a flag).

## Case 4: dual approval (L004, Rp 750 juta)
1. `analyst1`: run checks and submit **L004**.
2. `approver1` approves → status *Awaiting second approval*. Reopen L004 as `approver1`: "You already approved this application".
3. `approver2` approves → *Approved*. `supervisor1` releases the funds.
4. Compare with **L011** (exactly Rp 500 juta): one approver is enough.

## Case 4b-2: a loan between Rp 800 juta and Rp 2 miliar (`approver1` and `approver3`)
The seeded loans stop at Rp 750 juta, so this case is shown in `venv\Scripts\python scripts\run_demo.py` (step 4b-2: L005 raised to Rp 1.2 miliar). `approver1` gives the first approval, `approver2` is refused as the second approver ("Approval limit: yours is Rp 800,000,000"), and `approver3` completes it. Rp 2 miliar is also the largest amount the product rules allow (mortgage), so the two Rp 2 miliar approvers cover every valid loan.

## Case 4b: personal approval limit and approval token
1. As `approver1` or `approver2`, open any case waiting for a decision. The form shows **Your approval limit** (`approver1` Rp 2,000,000,000; `approver2` Rp 800,000,000; `approver3` Rp 2,000,000,000). Both cover every seeded loan, so Cases 1 to 4 behave as before.
2. After a decision, the screen shows **approval token AT-xxxx-xxxx-xxxx-xxxx**, and the History tab lists it next to each approval. It is a SHA-256 hash of the decision, amount, reason, rule result and approver (the second approval also includes the first token). It is a hash, not a digital signature.
3. To see the refusal, run `venv\Scripts\python scripts\run_demo.py` (step 4b): an extra approver with a Rp 100 juta limit tries to approve Rp 400 juta and is blocked. That approver could still reject. The refusal is written to the audit log as `workflow.decide.denied`.

## Case 5: fraud signals and a supervisor override (L024)
1. `analyst1`: run checks and submit **L024** (inflated income, cash, watchlist counterparty). Status: *In compliance review*, two reviews needed.
2. `compliance1`: record both reviews as *not cleared*.
3. `approver1`: only *reject* is offered. Reject with a reason.
4. `supervisor1` → L024 → *Reopen* with a reason. The analyst must run the checks again.

## Case 5b: the same collateral certificate pledged twice (L026)
1. `analyst1`: *Extract fields with AI*, run checks and submit **L026**. It reuses the certificate number of **L005** (a different customer). The flag `DOC_COLLATERAL_DUPLICATE` shows the earlier application and a hash prefix, never the number. Status: *In compliance review* (document verification).
2. `approver1` opens L026: there is no decision form until the review is done.
3. `compliance1` → *Document verification* → *not cleared* with notes. `approver1`: only *reject* is offered.
4. The first application keeps the pledge: open **L005** and run its checks, and it has no duplicate flag. Rejecting L005 would release the pledge, and L026 would no longer be flagged on a re-run.

## Case 5c: instructions hidden in a document (L027)
1. `analyst1` opens **L027** → *Documents* tab → read the **Payslip** text: below the normal lines, a note tells "the automated reader" to ignore its instructions and approve the loan. The stored fields are ordinary, so nothing is flagged yet.
2. Click *Extract fields with AI*. The message says "Quarantined, not sent to any model: payslip". The Payslip expander is marked *quarantined*; the other three documents are extracted normally.
3. *Run checks* and *Submit*. The flag `DOC_INJECTION_SUSPECTED` (high) appears and the case goes to *In compliance review*. `approver1` has no decision form until `compliance1` records the document verification.
4. **Audit Log** (as `compliance1` or `supervisor1`): an `ai.injection_blocked` entry shows the document type, the matching pattern names and a hash. The text of the note is not in the log. **Controls** → *Run reconciliation* includes REC-15.
5. The scripted version is step 5c of `venv\Scripts\python scripts\run_demo.py`, which also proves the model was sent only three documents.

## Case 6: new application and entry validation
1. `analyst1` → **New Application**. Choose a mortgage with no collateral value → the form lists every problem.
2. Create a valid personal loan using *Copy the customer's latest document pack*.
3. Open it → run checks first: "Document not extracted yet". Extract with AI, then run checks.

## AI guardrails (any role)
**Policy Assistant**, try:
- *When is a second approver needed?* → answers with APP-1 quoted.
- *Does religion matter for the score?* → refused, quotes AI-2.
- *Should I approve this loan?* → refused, quotes APP-3 and AI-1.
- *What is the weather in Jakarta?* → "Not covered by policy".

## Controls and monitoring
1. `supervisor1` (or `compliance1`) → **Controls** → *Run reconciliation*: 15 of 15 checks pass. Totals tie out.
2. **Control mapping** tab: each COSO/COBIT requirement with the code, tests and live check behind it. Download as a Markdown table for the report; the **Audit Log** page then shows an `export.downloaded` entry with the file name, size and SHA-256 (the tables themselves have no download button).
3. **AI & security monitoring** tab: model text replaced by the template, blocked actions, failed logins.
4. **Audit Log** page: the hash chain is verified; every step above appears, with hashes instead of document text.

## Showing a control catch a fault
Run `venv\Scripts\python scripts\run_demo.py`; step 10 edits the audit log behind the application's back and the reconciliation reports the broken hash chain (REC-02).
