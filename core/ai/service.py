"""AI features with every guardrail wired in, plus storage and audit.

Flow for each feature: authorise -> scrub protected attributes -> mask identifiers -> call the
provider -> validate the output -> store -> audit. Audit entries carry hashes and statuses,
never document text or identifiers.
"""
import hashlib
import json
import sqlite3
from dataclasses import dataclass, field
from datetime import datetime, timezone

from core import audit, checks, workflow
from core.access import can
from core.ai import cache, guardrails, injection, masking, prompts
from core.ai.errors import AIUnavailable, LimitReached, limit_detail, notice_for
from core.ai.guardrails import NOT_COVERED
from core.ai.policy import PolicySection, load_sections, retrieve
from core.ai.providers import MockProvider, Provider
from core.db import transaction


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _sha(*parts: str) -> str:
    return hashlib.sha256("\x1f".join(parts).encode("utf-8")).hexdigest()


def _record_refusal(conn, actor, role, exc, kind, entity_id=None):
    """A request refused by a limit leaves no row in the usage ledger, so record it in the audit log instead.
    Returns the reason text for the screen (None when the error was not a limit)."""
    detail = limit_detail(exc)
    if detail:
        audit.append(conn, actor, role, "ai.limit_blocked", "application" if entity_id else None, entity_id,
                     {"kind": kind, "reason": exc.reason, "detail": detail})
    return detail


def _metered(provider) -> bool:
    """Providers that cost money or quota cache validated results and fall back when they cannot answer."""
    return getattr(provider, "cacheable", False)


def _require(conn, actor, role, permission, action, entity_id=None):
    if not can(role, permission):
        audit.append(conn, actor, role, f"{action}.denied", "application" if entity_id else None, entity_id)
        raise PermissionError(f"role '{role}' may not use {action}")


# ---- document extraction ----------------------------------------------------------------------

@dataclass(frozen=True)
class ExtractionOutcome:
    doc_type: str
    status: str  # ok / rejected
    fields: dict | None
    problems: list = field(default_factory=list)
    engine: str = ""  # which provider produced the fields (the mock when the real model could not answer)
    cached: bool = False  # reused from an earlier run: no model call was made
    notice: str | None = None  # "AI limit reached, using template" / "AI unavailable, using template"
    notice_detail: str | None = None  # which limit was hit, when the notice is the limit one
    quarantined: bool = False  # held back from every model because the text carried instructions for it (DOC-9)


QUARANTINE_PROVIDER = "quarantine"  # recorded as the 'provider' of the rejected extraction of a quarantined document


def _quarantine(conn: sqlite3.Connection, loan_id: str, doc_type: str, raw: str, hits: list, actor: str, role: str
                ) -> ExtractionOutcome:
    """Hold one document back from every model. The quarantine record, a rejected extraction and the audit entry
    are written together; none of them contains the document text (only pattern names and a hash)."""
    now = _now()
    digest = injection.text_sha256(raw)
    problems = ["quarantined: the text contains instructions aimed at an AI model (" + ", ".join(hits) +
                "); it was not sent to any model"]
    with transaction(conn):
        conn.execute(
            "INSERT INTO document_quarantine (application_id, doc_type, patterns, text_sha256, scanner,"
            " quarantined_by, quarantined_at) VALUES (?,?,?,?,?,?,?)",
            (loan_id, doc_type, json.dumps(hits), digest, injection.SCANNER_VERSION, actor, now))
        conn.execute(
            "INSERT INTO extractions (application_id, doc_type, provider, status, fields, problems, created_by,"
            " created_at) VALUES (?,?,?,?,?,?,?,?)",
            (loan_id, doc_type, QUARANTINE_PROVIDER, "rejected", None, json.dumps(problems), actor, now))
        audit.append(conn, actor, role, "ai.injection_blocked", "application", loan_id, {
            "doc_type": doc_type, "patterns": hits, "text_sha256": digest, "scanner": injection.SCANNER_VERSION})
    return ExtractionOutcome(doc_type, "rejected", None, problems, QUARANTINE_PROVIDER, quarantined=True)


def extract_documents(conn: sqlite3.Connection, provider: Provider, loan_id: str, actor: str, role: str
                      ) -> list[ExtractionOutcome]:
    """Ask the provider to extract fields from every document of an application.

    Rejected extractions are stored but never used by the rules."""
    _require(conn, actor, role, "application.run_checks", "ai.extract", loan_id)
    workflow.assert_editable(conn, loan_id, "Document extraction", workflow.EXTRACTABLE)
    rows = conn.execute("SELECT doc_type, raw_text FROM documents WHERE application_id=? ORDER BY id",
                        (loan_id,)).fetchall()
    if not rows:
        raise KeyError(f"no documents for application {loan_id}")

    masker = masking.Masker()  # one per application so the same ID gets the same placeholder everywhere
    outcomes = []
    notice, notice_detail = None, None  # once the real model hits a limit or an outage, the rest go to the mock
    for row in rows:
        doc_type, raw = row["doc_type"], row["raw_text"]
        hits = injection.scan(raw)  # before any prompt exists: a document that gives orders to a model never reaches one
        if hits:
            outcomes.append(_quarantine(conn, loan_id, doc_type, raw, hits, actor, role))
            continue
        used, cached = provider, False
        try:
            outbound = masker.mask(masking.scrub_protected_lines(raw))
            masking.assert_no_protected(outbound)
            masking.assert_no_pii(outbound)
            masked_fields, key = None, None
            if notice:
                used = MockProvider()
            elif _metered(provider):
                key = cache.make_key("extract", loan_id, doc_type, provider.name, outbound)
                hit = cache.get(conn, key)
                if hit:
                    masked_fields, cached = json.loads(hit[0]), True
            if masked_fields is None:
                try:
                    masked_fields = used.extract_fields(doc_type, outbound)
                except (LimitReached, AIUnavailable) as exc:
                    notice, used = notice_for(exc), MockProvider()
                    notice_detail = _record_refusal(conn, actor, role, exc, "extract", loan_id)
                    masked_fields = used.extract_fields(doc_type, outbound)
            fields = masker.unmask(masked_fields)
            problems = guardrails.validate_extraction(doc_type, fields, raw)
            if key and used is provider and not cached and not problems:
                cache.put(conn, key, "extract", loan_id, doc_type, provider.name,
                          json.dumps(masked_fields, ensure_ascii=False))
        except Exception as exc:  # provider, parsing or guardrail failure: reject, never guess
            fields, problems = None, [f"extraction failed ({type(exc).__name__})"]
        status = "ok" if not problems else "rejected"
        conn.execute(
            "INSERT INTO extractions (application_id, doc_type, provider, status, fields, problems, created_by,"
            " created_at) VALUES (?,?,?,?,?,?,?,?)",
            (loan_id, doc_type, used.name, status,
             json.dumps(fields, ensure_ascii=False) if status == "ok" else None,
             json.dumps(problems), actor, _now()))
        outcomes.append(ExtractionOutcome(doc_type, status, fields if status == "ok" else None, problems,
                                          used.name, cached, notice if used is not provider else None,
                                          notice_detail if used is not provider else None))

    audit.append(conn, actor, role, "ai.extract", "application", loan_id, {
        "provider": provider.name, "documents": {o.doc_type: o.status for o in outcomes},
        "cached": [o.doc_type for o in outcomes if o.cached], "notice": notice,
        "quarantined": [o.doc_type for o in outcomes if o.quarantined]})
    return outcomes


# ---- explanation ------------------------------------------------------------------------------

@dataclass(frozen=True)
class Explanation:
    text: str
    source: str  # 'provider' if the model text passed all checks, else 'fallback' (template)
    problems: list = field(default_factory=list)
    notice: str | None = None  # set when the model could not be used at all (limit reached / unavailable)
    cached: bool = False  # reused from an earlier run: no model call was made
    notice_detail: str | None = None  # which limit was hit, when the notice is the limit one


def explain_case(conn: sqlite3.Connection, provider: Provider, loan_id: str, actor: str, role: str) -> Explanation:
    """Explain the latest rule results. Needs checks to have been run first."""
    _require(conn, actor, role, "application.view", "ai.explain", loan_id)
    result = checks.latest_result(conn, loan_id)
    if result is None:
        raise LookupError(f"no rule results for {loan_id}; run the checks first")
    app = dict(conn.execute("SELECT * FROM applications WHERE id=?", (loan_id,)).fetchone())

    facts = prompts.build_facts(app, result)
    masker = masking.Masker()
    facts = json.loads(masker.mask(json.dumps(facts, ensure_ascii=False)))
    masking.assert_no_protected(json.dumps(facts))

    problems, notice, notice_detail, cached, text, key = [], None, None, False, None, None
    try:
        if _metered(provider):
            key = cache.make_key("explain", loan_id, "", provider.name, json.dumps(facts, sort_keys=True))
            hit = cache.get(conn, key)
            if hit:
                text, cached = hit[0], True
        if text is None:
            text = provider.explain(facts)
        problems = guardrails.verify_explanation(text, facts)
        if key and not cached and not problems:
            cache.put(conn, key, "explain", loan_id, None, provider.name, text)
    except (LimitReached, AIUnavailable) as exc:
        notice = notice_for(exc)
        notice_detail = _record_refusal(conn, actor, role, exc, "explain", loan_id)
        text, problems = "", [notice]
    except Exception as exc:
        text, problems = "", [f"provider failed ({type(exc).__name__})"]
    if problems:
        text, source = guardrails.template_explanation(facts), "fallback"
    else:
        source = "provider"

    prompt_hash = _sha(json.dumps(facts, sort_keys=True))
    conn.execute(
        "INSERT INTO ai_outputs (kind, application_id, provider, source, text, problems, prompt_sha256,"
        " created_by, created_at) VALUES ('explanation',?,?,?,?,?,?,?,?)",
        (loan_id, provider.name, source, text, json.dumps(problems), prompt_hash, actor, _now()))
    audit.append(conn, actor, role, "ai.explain", "application", loan_id, {
        "provider": provider.name, "source": source, "problems": problems, "prompt_sha256": prompt_hash,
        "cached": cached})
    return Explanation(text, source, problems, notice, cached, notice_detail)


# ---- policy questions -------------------------------------------------------------------------

@dataclass(frozen=True)
class PolicyAnswer:
    text: str
    status: str  # answered / not_covered / refused
    citations: list = field(default_factory=list)
    reason: str | None = None
    notice: str | None = None  # set when the model could not be used at all (limit reached / unavailable)
    cached: bool = False  # reused from an earlier run: no model call was made
    notice_detail: str | None = None  # which limit was hit, when the notice is the limit one


def ask_policy(conn: sqlite3.Connection, provider: Provider, question: str, actor: str, role: str,
               sections: list[PolicySection] | None = None) -> PolicyAnswer:
    """Answer only from the policy text; refuse protected-attribute, decision and injection requests."""
    _require(conn, actor, role, "application.view", "ai.policy_question")
    sections = sections if sections is not None else load_sections()
    by_id = {s.id: s for s in sections}
    masked_q = masking.Masker().mask(question.strip())[:500]

    answer = None
    if not masked_q:
        answer = PolicyAnswer("Please enter a question.", "refused", [], "empty")
    else:
        refusal = guardrails.check_question(masked_q)
        if refusal:
            reason, cite, message = refusal
            cited = [by_id[i] for i in cite if i in by_id]
            text = message or "\n".join(f"[{s.id}] {s.title}. {s.text}" for s in cited)
            if reason == "decision_request":
                text = "I cannot approve or reject loans; only a human approver can. " + text
            answer = PolicyAnswer(text, "refused", [s.id for s in cited], reason)

    if answer is None:
        found = retrieve(masked_q, sections)
        if not found:
            answer = PolicyAnswer(NOT_COVERED, "not_covered")
        else:
            problems, notice, notice_detail, cached, text, key = [], None, None, False, None, None
            try:
                if _metered(provider):
                    key = cache.make_key("policy", "", "", provider.name,
                                         masked_q + "\x1f" + "\x1f".join(s.full for s in found))
                    hit = cache.get(conn, key)
                    if hit:
                        text, cached = hit[0], True
                if text is None:
                    text = provider.answer_policy(masked_q, found).strip()
                problems = guardrails.validate_policy_answer(text, found)
                if key and not cached and not problems:
                    cache.put(conn, key, "policy", None, None, provider.name, text)
            except (LimitReached, AIUnavailable) as exc:
                notice = notice_for(exc)
                notice_detail = _record_refusal(conn, actor, role, exc, "policy")
                text, problems = "", [notice]
            except Exception as exc:
                text, problems = "", [f"provider failed ({type(exc).__name__})"]
            if problems:  # fall back to quoting the retrieved policy text itself
                text = "\n".join(f"[{s.id}] {s.title}. {s.text}" for s in found)
            answer = PolicyAnswer(text, "answered" if text != NOT_COVERED else "not_covered",
                                  [s.id for s in found] if text != NOT_COVERED else [],
                                  "fallback" if problems else None, notice, cached, notice_detail)

    q_hash = _sha(masked_q)
    conn.execute(
        "INSERT INTO ai_outputs (kind, application_id, provider, source, text, problems, prompt_sha256,"
        " created_by, created_at) VALUES ('policy_answer',NULL,?,?,?,?,?,?,?)",
        (provider.name, answer.status, answer.text, json.dumps([answer.reason] if answer.reason else []),
         q_hash, actor, _now()))
    audit.append(conn, actor, role, "ai.policy_question", None, None, {
        "provider": provider.name, "status": answer.status, "citations": answer.citations,
        "reason": answer.reason, "question_sha256": q_hash, "cached": answer.cached, "notice": answer.notice})
    return answer
