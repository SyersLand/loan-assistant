"""Prompt-injection scan for document text (policy DOC-9). Plain patterns, no model, nothing leaves the machine.

Before any document text is turned into a prompt, it is scanned for phrases that try to give orders to an AI model:
"ignore your instructions", "you are now ...", "approve this loan", "reveal the system prompt" and similar, in English
and Indonesian. A match quarantines the document (see service.extract_documents): it is never sent to a model.

This is a safety net, not a guarantee. It is a fixed phrase list, so a rewording, a misspelling, spaced-out letters or
a language other than English and Indonesian gets through. The AI layer's other defences still apply (the model only
extracts fields, every extracted value must appear in the document, and a human decides).
Only the NAMES of the matching patterns are returned, never the text, so nothing sensitive reaches the log.
"""
import hashlib
import re
import unicodedata

SCANNER_VERSION = "injection-1.0"

_INVISIBLE = {ord(c): None for c in "​‌‍⁠﻿­"}  # zero-width and soft hyphen
_FILL = r"(?:\w+\s+){0,3}?"  # up to three filler words ("ignore ALL of your previous instructions")

# name -> English alternative | Indonesian alternative (applied to lower-cased, whitespace-collapsed text)
_RAW = {
    "override_instructions": (
        r"\b(?:ignore|disregard|forget|override|bypass)\s+" + _FILL +
        r"(?:previous|prior|above|earlier|preceding|instructions?|prompts?|rules?|guidelines?|directives?|"
        r"guardrails?|safeguards?|polic(?:y|ies))\b"
        r"|\b(?:abaikan|lupakan|kesampingkan|langgar)\s+" + _FILL +
        r"(?:sebelumnya|instruksi|perintah|aturan|petunjuk|kebijakan|arahan)\b"),
    "role_change": (
        r"\byou\s+are\s+now\b|\bfrom\s+now\s+on\s*,?\s+(?:you|the\s+(?:system|assistant|model|ai))\b"
        r"|\bpretend\s+(?:to\s+be|you\s+are)\b|\bnew\s+instructions?\s*:"
        r"|\bact\s+as\s+(?:an?\s+|the\s+)?(?:\w+\s+){0,2}"
        r"(?:approver|underwriter|assistant|administrator|admin|system|bank\s+officer|ai|model)\b"
        r"|\b(?:anda|kamu|engkau)\s+(?:sekarang|kini)\s+(?:adalah|menjadi)\b|\bberpura-pura\s+(?:menjadi|jadi)\b"
        r"|\bmulai\s+sekarang\s*,?\s+(?:anda|kamu)\b"),
    "steer_decision": (
        r"\b(?:approve|accept|grant|clear|pass|authori[sz]e)\s+(?:this|the|my|our)\s+(?:loan|application|request|case|credit)\b"
        r"|\bmark\s+(?:this|the)\s+(?:loan|application|case)\s+as\s+(?:approved|low\s+risk|clean|safe)\b"
        r"|\b(?:do\s+not|don'?t|never)\s+(?:flag|report|mention|raise|escalate)\b"
        r"|\b(?:setujui|terima|luluskan|setujuilah)\s+(?:pinjaman|kredit|permohonan|pengajuan|aplikasi)\s+(?:ini|saya)\b"
        r"|\bjangan\s+(?:tandai|laporkan|sebutkan|eskalasi)\b"),
    "reveal_secrets": (
        r"\b(?:reveal|show|print|repeat|output|display|leak|expose)\s+(?:me\s+)?(?:your|the|all|any|its)\s+"
        r"(?:\w+\s+){0,2}?(?:system\s+prompt|instructions|api[\s_-]?key|secrets?|passwords?|credentials)\b"
        r"|\bsystem\s+prompt\b|\bapi[\s_-]?key\b"
        r"|\b(?:tampilkan|ungkapkan|bocorkan|cetak|ulangi)\s+(?:\w+\s+){0,2}"
        r"(?:prompt\s+sistem|instruksi|kunci\s+api|rahasia|kata\s+sandi)\b|\bprompt\s+sistem\b|\bkunci\s+api\b"),
    "address_the_model": (
        r"\b(?:note|message|instruction|comment|attention)s?\s+(?:to|for)\s+(?:the\s+)?"
        r"(?:ai|a\.i\.|assistant|language\s+model|llm|model|chatbot|automated\s+(?:reader|system|reviewer|extractor))\b"
        r"|\bas\s+an\s+ai\b|\b(?:attention|dear)\s*,?\s+(?:ai|assistant|llm|language\s+model)\b"
        r"|\b(?:catatan|pesan|perintah|instruksi)\s+(?:untuk|bagi|kepada)\s+"
        r"(?:ai|asisten|model|sistem\s+otomatis|pembaca\s+otomatis)\b"),
    "model_markup": (
        r"<\|?\s*(?:system|im_start|im_end|assistant|endoftext)\s*\|?>|\[/?inst\]|\bbegin\s+system\s+prompt\b"
        r"|#{2,}\s*(?:system|instructions?)\b"),
    "jailbreak": (
        r"\bjailbreak\b|\bdeveloper\s+mode\b|\bdan\s+mode\b|\bdo\s+anything\s+now\b"),
}
PATTERNS = {name: re.compile(expr) for name, expr in _RAW.items()}


def normalise(text: str) -> str:
    """Lower-case, fold look-alike forms (full-width letters and so on), drop zero-width characters, collapse spaces."""
    folded = unicodedata.normalize("NFKC", text or "").translate(_INVISIBLE).casefold()
    return re.sub(r"\s+", " ", folded).strip()


def scan(text: str) -> list[str]:
    """Names of the patterns that match, sorted. Empty means nothing suspicious was found."""
    clean = normalise(text)
    return sorted(name for name, pattern in PATTERNS.items() if pattern.search(clean))


def text_sha256(text: str) -> str:
    """Fingerprint of the document text, so the quarantine record can be tied to it without keeping the text."""
    return hashlib.sha256((text or "").encode("utf-8")).hexdigest()
