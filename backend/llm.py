"""Shared LLM helpers: model construction, response normalization, JSON parsing."""

import json
import os
import re
from functools import lru_cache

MAIN_MODEL = os.environ.get("VC_MAIN_MODEL", "claude-sonnet-5-5")
FAST_MODEL = os.environ.get("VC_FAST_MODEL", "claude-haiku-5-5")


@lru_cache(maxsize=4)
def get_llm(kind: str = "main"):
    """Return a cached ChatAnthropic client. kind: "main" (reasoning) or "fast" (extraction)."""
    from langchain_anthropic import ChatAnthropic

    model = FAST_MODEL if kind == "fast" else MAIN_MODEL
    return ChatAnthropic(model=model, max_tokens=8192, timeout=60, max_retries=2)


def content_text(resp) -> str:
    """Normalize an LLM response to plain text.

    Newer Claude models return .content as a list of typed blocks
    (thinking, text, ...) instead of a plain string.
    """
    c = getattr(resp, "content", resp)
    if isinstance(c, str):
        return c
    if isinstance(c, list):
        parts = []
        for block in c:
            if isinstance(block, str):
                parts.append(block)
            elif isinstance(block, dict) and block.get("type") == "text":
                parts.append(block.get("text", ""))
            elif hasattr(block, "text"):
                parts.append(block.text)
        return "\n".join(p for p in parts if p).strip()
    return str(c)


_FENCE = re.compile(r"```(?:json)?\s*(.*?)```", re.DOTALL)


def parse_json(text: str):
    """Parse JSON from a model reply, tolerating code fences and surrounding prose.

    Raises ValueError if no JSON object or array can be found.
    """
    text = (text or "").strip()
    candidates = [text]
    m = _FENCE.search(text)
    if m:
        candidates.insert(0, m.group(1).strip())
    spans = []
    for open_ch, close_ch in (("{", "}"), ("[", "]")):
        start, end = text.find(open_ch), text.rfind(close_ch)
        if start != -1 and end > start:
            spans.append((start, text[start : end + 1]))
    # Whichever bracket opens first is the outer value: '[{...}]' is a list, not its first object.
    candidates.extend(span for _, span in sorted(spans))
    for cand in candidates:
        try:
            return json.loads(cand)
        except (json.JSONDecodeError, TypeError):
            continue
    raise ValueError("no JSON found in model response")
