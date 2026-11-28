# AI Loan Underwriting & Compliance Assistant

Local prototype for a university assignment (see `ASSIGNMENT.md`). Banking sector, loan disbursement and AML verification. Runs only on the student's own computer; never published or deployed.

## Stack
- Python, Streamlit, SQLite. UI text in English.

## Roles
- Loan analyst, approver, compliance officer, supervisor. Demo approvers: `approver1` (limit Rp 2 miliar), `approver2` (Rp 800 juta), `approver3` (Rp 2 miliar). A loan between Rp 800 juta and Rp 2 miliar completes dual approval with `approver1` and `approver3`.
- Loans above Rp 500 juta need a second approver. Each approver has a personal approval limit (`users.approval_limit`; none recorded means no approval authority; rejecting is always allowed). Every decision stores an approval token (SHA-256, not a signature). Release needs the borrower account to match the bank statement and issues a pre-numbered voucher.

## Data
- Synthetic data only: about 25 fake applicants (some clean, some suspicious, some that trigger AML rules). No real personal data, ever.

## Decision logic
- Credit scoring and AML flags use plain rules (deterministic, testable).
- The LLM only extracts fields from documents and writes the explanation. It never scores, flags, or decides.
- A human always makes the final decision.
- Document fraud check means consistency checks (income, names, dates across documents), not real forgery detection.

## Audit
- Every action goes into an append-only audit log (no update or delete).

## AI layer
- Swappable behind one interface: mock mode first (no API key needed), real provider later.
- API key only from an environment variable, never in code, config files, or logs.

## Guardrails
- Answers only from the provided policy text; refuse or say "not in policy" otherwise.
- No gender, religion, ethnicity or marital status as inputs to scoring or prompts. No temperature/top_p/top_k is sent to Gemini (docs say they are ignored); a test pins it.
- Mask ID and account numbers before sending anything to an LLM.
- Scan document text for prompt-injection phrases before any prompt is built (`core/ai/injection.py`). A hit quarantines the document (never sent to a model, `document_quarantine`, audit `ai.injection_blocked`) and raises `DOC_INJECTION_SUSPECTED` (policy DOC-9). It is a phrase list, so state its limits.

## Commands (Windows, from the project folder)
- Run: `venv\Scripts\streamlit run app.py` (demo users `analyst1`, `approver1`, `approver2`, `approver3`, `compliance1`, `supervisor1`; password `demo1234`)
- Test: `venv\Scripts\python -m unittest discover -s tests -t .`
- Demo without clicking: `venv\Scripts\python scripts\run_demo.py` (click-through version in `docs\DEMO_SCRIPT.md`)
- Idle sign-out: env var `SESSION_IDLE_MINUTES` (default 15, 1 to 480; a bad value falls back to 15). Audited as `session.timeout`.
- Add newer planted cases to an existing database (additive, audited): `venv\Scripts\python scripts\add_seed_cases.py`

## Layout
- `core/` has no Streamlit code: `workflow.py` (all approval rules), `rules/` (credit, document, AML), `ai/` (provider interface, masking, guardrails, service), `reconciliation.py` (output controls), `controls.py` (COSO/COBIT mapping), `audit.py`, `seed.py`.
- `views/` and `ui/` are screens only; they call `core` services and never write workflow state themselves.
- `policy/credit_aml_policy.md` is the only text the policy assistant may quote; thresholds live in `core/policy_params.py` and a test keeps the two in sync.
- Controls named in `core/controls.py` must reference real tests and reconciliation checks (a test enforces it).

## Gemini adapter (Stage 7)
- Real provider: Google Gemini, standard (non-batch) Interactions API, selected with `AI_PROVIDER=gemini`. Mock stays the default and the fallback.
- Env vars only: `GEMINI_API_KEY`, `GEMINI_MODEL` (default `gemini-3.8-flash`), `GEMINI_MAX_RPM` / `GEMINI_MAX_TPM` / `GEMINI_MAX_RPD` (defaults 5 / 10000 / 50), `GEMINI_TIMEOUT_SECONDS` (default 60).
- Every call passes `core/ai/ratelimit.py` (counters in SQLite table `ai_calls`, daily reset at midnight Pacific). Over a limit: no request, template used, UI says "AI limit reached, using template". A timeout, HTTP 429/5xx or malformed output: one retry, then "AI unavailable, using template". The same request in flight twice is sent once. A refused request is recorded in the audit log as `ai.limit_blocked`.
- Validated results are cached in `ai_cache` (per application and document). Fallback text is never cached.
- Tests never touch the network: they use a fake transport and patch `urllib.request.urlopen`. Never make live Gemini calls while building or testing; the user sets the key in their own terminal.
