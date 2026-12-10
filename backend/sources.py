"""Source registry helpers.

Every piece of evidence an agent collects becomes a Source with a stable id.
Ids are prefixed per agent so agents can run in parallel without colliding:
  W* = web search (Tavily), D* = data providers (Wikipedia, Yahoo Finance, Clearbit),
  F* = SEC EDGAR (XBRL financials and filings).
Claims in the memo cite these ids inline, e.g. "Revenue grew 40% [F1]".
"""

import re
from typing import TypedDict

MAX_SOURCE_TEXT = 4000  # characters of source text kept for claim verification


class Source(TypedDict):
    id: str
    kind: str  # web | wikipedia | market_data | sec_xbrl | sec_filing | company_data
    title: str
    url: str
    text: str


def make_source(id: str, kind: str, title: str, url: str, text: str) -> Source:
    return {
        "id": id,
        "kind": kind,
        "title": (title or url or id)[:300],
        "url": url or "",
        "text": (text or "")[:MAX_SOURCE_TEXT],
    }


def format_for_prompt(sources: list[Source], max_chars: int = 1500) -> str:
    """Render sources as an evidence block the model can cite by id."""
    blocks = []
    for s in sources:
        body = s["text"][:max_chars]
        blocks.append(f"[{s['id']}] {s['title']} ({s['url']})\n{body}")
    return "\n\n".join(blocks)


CITATION_RE = re.compile(r"\[((?:[WDF]\d+)(?:\s*,\s*[WDF]\d+)*)\]")


def cited_ids(text: str) -> list[str]:
    """Return the source ids cited in text, in first-seen order."""
    seen: list[str] = []
    for group in CITATION_RE.findall(text or ""):
        for sid in re.split(r"\s*,\s*", group):
            if sid not in seen:
                seen.append(sid)
    return seen


def public_view(sources: list[Source], snippet_chars: int = 280) -> list[dict]:
    """Strip full source text for API responses, keeping a short snippet."""
    return [
        {
            "id": s["id"],
            "kind": s["kind"],
            "title": s["title"],
            "url": s["url"],
            "snippet": s["text"][:snippet_chars],
        }
        for s in sources
    ]
