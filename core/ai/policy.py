"""Policy text as citable sections, with simple keyword retrieval (no embeddings, nothing leaves the machine)."""
import math
import re
from dataclasses import dataclass
from pathlib import Path

POLICY_PATH = Path(__file__).resolve().parent.parent.parent / "policy" / "credit_aml_policy.md"

RARE_DF = 2
_SECTION = re.compile(r"^\*\*([A-Z]+-\d+)\s+([^*]+?)\*\*\s*(.*)$", re.M)
_STOP = {
    "a", "an", "the", "is", "are", "was", "be", "to", "of", "in", "on", "for", "and", "or", "what", "which", "who",
    "how", "when", "does", "do", "can", "i", "we", "it", "this", "that", "with", "by", "at", "as", "if", "me",
    "my", "our", "there", "any", "about", "tell", "policy", "says", "say", "than", "then", "from", "should",
}


@dataclass(frozen=True)
class PolicySection:
    id: str
    title: str
    text: str  # body only

    @property
    def full(self) -> str:
        return f"{self.title} {self.text}"


def load_sections(path: Path = POLICY_PATH) -> list[PolicySection]:
    raw = path.read_text(encoding="utf-8")
    return [PolicySection(m.group(1), m.group(2).strip(" ."), m.group(3).strip()) for m in _SECTION.finditer(raw)]


def _stems(text: str) -> set[str]:
    words = re.findall(r"[a-z0-9]+", text.lower())
    return {w[:-1] if len(w) > 3 and w.endswith("s") else w for w in words if w not in _STOP}


def retrieve(question: str, sections: list[PolicySection], top_k: int = 2) -> list[PolicySection]:
    """Sections that share enough meaningful words with the question; empty means 'not covered'.

    A section qualifies if it shares two question words, or one word that is rare in the policy
    (appears in at most RARE_DF sections, such as "DSR"). Common words alone never qualify."""
    q = _stems(question)
    if not q:
        return []
    index = {s.id: _stems(f"{s.id} {s.title} {s.text}") for s in sections}
    df = {w: sum(w in v for v in index.values()) for w in q}
    idf = {w: math.log(1 + len(sections) / (1 + df[w])) for w in q}
    scored = []
    for s in sections:
        matched = q & index[s.id]
        if len(matched) >= 2 or any(df[w] <= RARE_DF for w in matched):
            scored.append((sum(idf[w] for w in matched), s))
    scored.sort(key=lambda x: -x[0])
    return [s for _, s in scored[:top_k]]
