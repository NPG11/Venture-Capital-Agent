"""Deterministic parts of the claim check: splitting a memo into claims and
confirming that quoted evidence really appears in the cited source."""

import re
from difflib import SequenceMatcher

from backend.sources import CITATION_RE, cited_ids

_SENTENCE_END = re.compile(r"(?<=[.!?])\s+")
_LEADING_CITE = re.compile(r"^((?:\[[WDF]\d+(?:\s*,\s*[WDF]\d+)*\]\s*)+)")
_FACTUAL = re.compile(r"\d|\$|%")
# The memo restates our own score and verdict; those come from the scoring model, not a source.
_SELF_REFERENCE = re.compile(r"\b(score|verdict)\b.*?(/\s?10|\b(invest|watch|pass)\b)", re.I)


def _clean_line(line: str) -> str:
    line = line.strip()
    line = re.sub(r"^(#+|[-*+]|\d+\.)\s+", "", line)
    return line.replace("**", "").replace("__", "").strip()


def split_sentences(markdown: str) -> list[str]:
    sentences: list[str] = []
    for raw in (markdown or "").splitlines():
        if raw.strip().startswith("#"):
            continue  # headings are not claims
        line = _clean_line(raw)
        if not line:
            continue
        for frag in _SENTENCE_END.split(line):
            frag = frag.strip()
            if not frag:
                continue
            lead = _LEADING_CITE.match(frag)
            if lead and sentences:
                # "...grew 40%. [F1] Next sentence" -> attach [F1] to the previous sentence
                sentences[-1] = f"{sentences[-1]} {lead.group(1).strip()}"
                frag = frag[lead.end():].strip()
                if not frag:
                    continue
            sentences.append(frag)
    return sentences


def strip_citations(text: str) -> str:
    text = re.sub(r"\s+", " ", CITATION_RE.sub("", text))
    return re.sub(r"\s+([.,;:!?)])", r"\1", text).strip()


def extract_claims(memo: str, valid_ids: set[str]) -> list[dict]:
    """Every cited sentence is a claim; uncited sentences with numbers are flagged too."""
    claims = []
    for sentence in split_sentences(memo):
        ids = cited_ids(sentence)
        text = strip_citations(sentence)
        if len(text) < 12 or (not ids and _SELF_REFERENCE.search(text)):
            continue
        if ids:
            claims.append({
                "text": text,
                "cited": ids,
                "invalid_ids": [i for i in ids if i not in valid_ids],
            })
        elif _FACTUAL.search(text):
            claims.append({"text": text, "cited": [], "invalid_ids": []})
    for n, c in enumerate(claims, start=1):
        c["id"] = n
    return claims


def _norm(s: str) -> str:
    s = s.lower().replace("’", "'").replace("“", '"').replace("”", '"')
    return re.sub(r"\s+", " ", s).strip()


def quote_in_source(quote: str, source_text: str, threshold: float = 0.88) -> bool:
    """True if quote appears in source_text verbatim, or nearly so (allows for
    whitespace, punctuation and small transcription differences)."""
    q, s = _norm(quote), _norm(source_text)
    if len(q) < 8:
        return False
    if q in s:
        return True
    window = len(q)
    step = max(1, window // 4)
    best = 0.0
    for start in range(0, max(1, len(s) - window + 1), step):
        best = max(best, SequenceMatcher(None, q, s[start:start + window + 10]).ratio())
        if best >= threshold:
            return True
    return False


def summarize(claims: list[dict]) -> dict:
    counts = {k: 0 for k in ("supported", "partial", "unsupported", "unverified", "uncited", "bad_citation")}
    for c in claims:
        counts[c["status"]] = counts.get(c["status"], 0) + 1
    total = len(claims)
    checked = total - counts["uncited"]
    return {
        "total_claims": total,
        **counts,
        "supported_pct": round(100 * counts["supported"] / total, 1) if total else None,
        "citation_coverage_pct": round(100 * checked / total, 1) if total else None,
    }
