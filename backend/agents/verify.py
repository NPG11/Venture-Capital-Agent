"""Verify agent: checks every claim in the memo against the source it cites.

1. Split the memo into claims (deterministic, see backend/verification.py).
2. Ask the model, for each cited claim, whether the cited sources support it, and to
   quote the exact supporting passage.
3. Confirm the quote really appears in that source. A "supported" verdict whose quote
   cannot be found is downgraded to "unverified", so the model cannot grade its own homework.
"""

import json
import time
from concurrent.futures import ThreadPoolExecutor

from langchain_core.messages import HumanMessage, SystemMessage

from backend.llm import content_text, get_llm, parse_json
from backend.sources import format_for_prompt
from backend.state import AgentState
from backend.verification import extract_claims, quote_in_source, summarize

VERIFY_PROMPT = """You are a fact-checker for an investment memo. For each claim, decide whether the
sources it cites support it. Judge only against the cited sources, not your own knowledge.

Verdicts:
- "supported": the cited source states this (numbers must match, allowing rounding or unit changes).
- "partial": the source supports part of the claim, or the claim overstates it.
- "unsupported": the cited source does not say this, or contradicts it.

For "supported" and "partial", copy the exact supporting passage from the source into "quote"
(verbatim, 5 to 40 words) and give that source's id in "source_id".

Return ONLY a JSON array, one object per claim:
[{"id": <claim id>, "verdict": "supported|partial|unsupported", "source_id": "W1", "quote": "...", "note": "<short reason>"}]"""

MAX_CLAIMS = 60
BATCH_SIZE = 10


def _check_batch(batch: list[dict], by_id: dict) -> tuple[dict, str | None]:
    needed = sorted({i for c in batch for i in c["cited"]}, key=lambda x: (x[0], int(x[1:])))
    payload = [{"id": c["id"], "claim": c["text"], "cites": c["cited"]} for c in batch]
    try:
        resp = get_llm("fast").invoke([
            SystemMessage(content=VERIFY_PROMPT),
            HumanMessage(content=(
                f"Sources:\n{format_for_prompt([by_id[i] for i in needed], max_chars=2500)}\n\n"
                f"Claims:\n{json.dumps(payload, indent=1)}"
            )),
        ])
        parsed = parse_json(content_text(resp))
        if isinstance(parsed, dict):  # tolerate {"results": [...]}
            parsed = next((v for v in parsed.values() if isinstance(v, list)), [])
        return {v.get("id"): v for v in parsed if isinstance(v, dict)}, None
    except Exception as e:
        return {}, f"Verify batch (claims {batch[0]['id']}-{batch[-1]['id']}) failed: {e}"


def run_verify_agent(state: AgentState) -> dict:
    started = time.perf_counter()
    errors: list[str] = []
    sources = state.get("sources") or []
    by_id = {s["id"]: s for s in sources}

    claims = extract_claims(state.get("memo") or "", set(by_id))[:MAX_CLAIMS]
    to_check = [c for c in claims if c["cited"] and not c["invalid_ids"]]

    for c in claims:
        if not c["cited"]:
            c.update(status="uncited", note="Factual statement with no citation")
        elif c["invalid_ids"]:
            c.update(status="bad_citation", note=f"Cites unknown source(s): {', '.join(c['invalid_ids'])}")

    verdicts: dict = {}
    if to_check:
        # Small parallel batches: faster, and a long memo cannot overflow one reply.
        batches = [to_check[i:i + BATCH_SIZE] for i in range(0, len(to_check), BATCH_SIZE)]
        with ThreadPoolExecutor(max_workers=len(batches)) as pool:
            for result, err in pool.map(lambda b: _check_batch(b, by_id), batches):
                verdicts.update(result)
                if err:
                    errors.append(err)

        for c in to_check:
            v = verdicts.get(c["id"])
            if not v:
                c.update(status="unverified", note="Checker returned no verdict")
                continue
            verdict = v.get("verdict", "unsupported")
            quote, sid = (v.get("quote") or "").strip(), v.get("source_id")
            c.update(note=v.get("note", ""), evidence=quote or None, source_id=sid)
            if verdict in ("supported", "partial"):
                src = by_id.get(sid)
                if sid not in c["cited"] or not src or not quote_in_source(quote, src["text"]):
                    c.update(status="unverified",
                             note="Checker's quote was not found in the cited source")
                    continue
            c["status"] = verdict if verdict in ("supported", "partial", "unsupported") else "unsupported"

    return {
        "claims": claims,
        "verification": summarize(claims),
        "errors": errors,
        "timings": {"verify": round(time.perf_counter() - started, 2)},
    }
