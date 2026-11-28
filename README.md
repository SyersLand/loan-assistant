# AI Loan Underwriting & Compliance Assistant

A local prototype for an Accounting Information Systems assignment (Banking, sub-cycle *Loan Disbursement & AML Verification*). It speeds up credit review, flags AML and document-consistency risks with plain rules, lets an AI model explain the results, and keeps every action in a tamper-evident audit log. **A human always makes the final decision.**

- **All data is synthetic.** About 25 invented applicants, a fictional policy, invented thresholds. Nothing here is real customer data or real regulation.
- **It runs only on your computer** (`localhost`). It is not published anywhere.
- **Mock AI mode is the default** and needs no account or key.

## Quick start (Windows)

From the project folder, in PowerShell:

```powershell
python -m venv venv                       # first time only
venv\Scripts\pip install -r requirements.txt
venv\Scripts\streamlit run app.py
```

Open the address shown in the terminal (`http://localhost:8501`). The database (`data\loan_assistant.db`) and the demo users are created on first start.

| User | Role | Password |
|---|---|---|
| `analyst1` | Loan analyst | `demo1234` |
| `approver1`, `approver2`, `approver3` | Approvers | `demo1234` |
| `compliance1` | Compliance officer | `demo1234` |
| `supervisor1` | Supervisor | `demo1234` |

These are demo accounts for a local prototype. Change them before using the code for anything else.

Things to try (full click-through in [docs/DEMO_SCRIPT.md](docs/DEMO_SCRIPT.md)):

- Run the whole story without clicking: `venv\Scripts\python scripts\run_demo.py`
- Idle sign-out: `$env:SESSION_IDLE_MINUTES = "15"` (default 15, allowed 1 to 480). It acts on the next click after the idle time, is audited as `session.timeout`, and the sidebar shows the limit.
- Add newer synthetic cases (such as L026 and L027) to a database you already have, without wiping it: `venv\Scripts\python scripts\add_seed_cases.py` (stop the app first; copy `data\loan_assistant.db` if you want a backup)
- Run the tests: `venv\Scripts\python -m unittest discover -s tests -t .`

## What it does

| Step | Who | What happens |
|---|---|---|
| Intake | Analyst | Create an application; the rules validate the entry. |
| Extraction | Analyst | The AI reads each document (ID, payslip, bank statement, collateral) into fields. Every value must literally appear in the document. |
| Rule checks | Analyst | Plain rules compute DSR, LTV, score and 20 kinds of flags (credit, document consistency, AML). The AI is not involved. |
| Explanation | Analyst | The AI explains the rule results. The text is rejected if it mentions a flag that was not raised, invents a number, or gives approve/reject advice. |
| Review | Compliance officer | Required before approval when AML or document flags are raised. |
| Approval | Approver(s) | One approver; two different approvers above Rp 500 juta. Each approver has a personal approval limit (demo: `approver1` Rp 2 miliar, `approver2` Rp 800 juta, `approver3` Rp 2 miliar) and may always reject. A written reason is required for flagged cases. Every decision gets an approval token (a SHA-256 hash, not a signature). |
| Release | Supervisor | Releases funds only for approved loans whose borrower account matches the bank statement, against a pre-numbered voucher; can reopen rejected cases. |
| Account unlock | Supervisor | Lifts the 15-minute lockout of another user early, with a written reason, recorded in the audit log. |

Every step is written to an append-only, hash-chained audit log. The **Controls** page (supervisor, compliance officer) reconciles the records, maps each COSO/COBIT/AI-guardrail requirement to its code and tests, and shows AI usage.

## AI modes

The AI sits behind one interface (`core/ai/providers.py`). Everything the AI returns is checked by plain code before it is used, and every AI feature has a non-AI fallback, so the app works the same with the AI off.

| `AI_PROVIDER` | What it does |
|---|---|
| `mock` (default) | Deterministic stand-in: no network, no key. Used by all tests. |
| `gemini` | Google Gemini through its standard (non-batch) API. |

### Using Gemini (optional, Windows PowerShell)

Set variables in the same PowerShell window you start the app from. They apply only to that window and the programs it starts. The key is read only from the environment: it is never written to code, files, the database or logs.

```powershell
# Enter the key without echoing it or leaving it in the command history
$secure = Read-Host "Gemini API key" -AsSecureString
$env:GEMINI_API_KEY = [System.Net.NetworkCredential]::new("", $secure).Password

$env:AI_PROVIDER    = "gemini"
$env:GEMINI_MODEL   = "gemini-3.8-flash"   # optional, this is the default

# Limits - put in the values for your own key. Defaults are deliberately small.
$env:GEMINI_MAX_RPM = "5"       # requests per minute        (default 5)
$env:GEMINI_MAX_TPM = "10000"   # input tokens per minute    (default 10000)
$env:GEMINI_MAX_RPD = "50"      # requests per day           (default 50)

# Seconds to wait for Gemini on each connect or read of one request (default 60, allowed 1 to 300)
$env:GEMINI_TIMEOUT_SECONDS = "60"

venv\Scripts\streamlit run app.py
```

Useful checks and cleanup:

```powershell
if ($env:GEMINI_API_KEY) { "key is set" } else { "key is NOT set" }   # never prints the key
Remove-Item Env:GEMINI_API_KEY                                        # forget the key for this window
```

Avoid `setx` or system-wide variables for the key: they store it permanently on the machine. If you set `AI_PROVIDER=gemini` without a key, the app starts anyway, uses the mock and shows "AI unavailable, using template".

**How the Gemini adapter protects you** (`core/ai/gemini.py`, `core/ai/ratelimit.py`, `core/ai/cache.py`):

- **Rate-limit guard on every call.** Before each request it checks requests per minute, estimated input tokens per minute (estimated generously, then replaced by the real count the API reports) and requests per day. If any limit would be exceeded, **no request is sent**; the app uses the template and shows **"AI limit reached, using template"**. A retry counts as a request and passes the guard too.
- **Counters live in the database** (`ai_calls`), so every browser session and restart shares them, and rows cannot be edited or deleted. The daily count resets at **midnight Pacific time** (daylight saving handled). The count covers requests made by this app only, so if the same key is used elsewhere, set the limits lower. Deleting the database file also resets the counters.
- **Strict output checks, one retry.** The reply must have the expected format (exact JSON keys and types for extraction; non-empty plain text for explanations and answers). A **timeout**, an **HTTP 429 or 5xx** reply, or a malformed reply is retried **once** after 2 seconds, then the app falls back and shows **"AI unavailable, using template"**. Anything else is not retried: client errors such as a wrong key (HTTP 400/401/403) and other connection failures (for example a refused connection). The timeout is `GEMINI_TIMEOUT_SECONDS` (default 60 s), so one question can take up to about 2 minutes in the worst case.
- **Duplicate requests are sent once.** If the same request is already waiting for Gemini (a second browser tab, a page refresh, a double click), the second caller waits for the first and shares its outcome. It sends nothing and uses none of the limits.
- **Content checks stay on top.** Even a well-formed reply is rejected if it breaks the guardrails (invented flags or numbers, approve/reject advice, uncited or unsupported policy answers).
- **Output cap and low thinking.** `max_output_tokens` is 1024 (this includes thinking tokens) and `thinking_level` is `low`.
- **Cache.** Validated results are stored per application and document (explanations per application; policy answers per question), so re-running the same case does not call the API again. Fallback text is never cached. Cached values contain only masked text.
- **Masking.** Names are sent as they are; ID and account numbers are replaced by placeholders before any request, and a second check blocks any raw identifier. Gender, religion and ethnicity lines are removed. The request asks the service not to store the interaction (`store: false`).
- **Orders hidden in documents are caught before any request.** Each document's text is scanned for phrases that try to instruct a model ("ignore previous instructions", "approve this loan", "reveal the system prompt", and Indonesian equivalents). A match means that document is never sent: it is quarantined, the audit log gets `ai.injection_blocked`, and the case is flagged `DOC_INJECTION_SUSPECTED` for document verification. The scan is a fixed phrase list, so a reworded attack can get through; the other guardrails still apply.
- **Limit refusals are named and recorded.** When a limit stops a request the screen keeps the wording "AI limit reached, using template" and adds which limit it was, for example "(limit of 4 requests per minute reached)". A refused request leaves no row in `ai_calls`, so the app writes an `ai.limit_blocked` entry to the audit log (feature, limit, reason).
- **Visibility.** The supervisor's Home and Controls pages show the **AI usage (Gemini only)** panel: **"AI calls today: X of Y"** with how many were ok, failed or timed out, the last-minute usage, input and output tokens today as reported by Gemini, the timeout in use, and the last failed call with the time it was sent and whether a call has succeeded since. Failed and timed-out requests, and the automatic retry, count toward the daily limit.

**Not verified live.** The tests use a fake transport and never contact the API. The request format follows Google's published Interactions API documentation (`POST /v1beta/interactions`, key in the `x-goog-api-key` header, `generation_config.max_output_tokens` and `thinking_level`). That documentation does not say whether `store: false` is accepted; if the first real call fails, look at **Controls → AI & security monitoring → Last failed call** (for example `http_error: HTTP 400`). A failure only means the template is used, never a broken workflow. For a first live trial, use low limits (for example `GEMINI_MAX_RPD=10`), extract one application, and check the result in the Documents tab.

Check Google's terms for your key type about how prompts may be used. This app only ever holds synthetic data.

## Project layout

```
app.py              login and navigation (pages depend on role)
core/               business logic, no Streamlit code
  workflow.py       all approval, segregation-of-duties and release rules
  rules/            credit, document and AML rules
  ai/               provider interface, mock, Gemini adapter, masking, guardrails,
                    rate-limit guard, cache, service layer
  reconciliation.py output controls (15 live checks) and monitoring numbers
  controls.py       COSO / COBIT / AI-guardrail mapping used by the Controls page
  audit.py db.py auth.py access.py seed.py ...
views/ ui/          screens only; they call core services
policy/             the fictional credit and AML policy the assistant may quote
scripts/run_demo.py end-to-end demo on a throwaway database
tests/              unittest suite (mock mode only, no network)
docs/               DEMO_SCRIPT.md, BEFORE_AFTER.md, process_before.mmd,
                    process_after_part1.mmd and process_after_part2.mmd
                    (Mermaid flowcharts: open in VS Code with a Mermaid preview extension or paste into mermaid.live)
```

## Known limits

- It is a prototype: SQLite has no user accounts or encryption; the host operating system protects the files. Passwords are hashed, but this is not production authentication.
- The audit hash chain and the reconciliation detect edits to records; someone who rewrites the whole database consistently from the start would not be detected.
- Credit scoring ignores document and AML flags on purpose (they raise the *risk level* instead), so a case can score 100 and still be high risk.
- Policy retrieval is keyword-based. The mock proves the plumbing, not the behaviour of a real model.
- Document "fraud checks" are consistency checks across documents (income, names, dates). They do not detect forged images.
- Identifier masking covers contiguous runs of 10 or more digits.
- A supervisor can unlock another user's account early (Locked Accounts page), but not their own: a locked supervisor waits out the 15 minutes. There is no password change, no user management and no editing of customer data.
