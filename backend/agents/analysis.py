import json
import time

from langchain_core.messages import HumanMessage, SystemMessage

from backend.llm import content_text, get_llm, parse_json
from backend.memory import similar_deals
from backend.scoring import DIMENSIONS, compute_final_score
from backend.sources import format_for_prompt
from backend.state import AgentState

SCORING_PROMPT = """You are a senior VC analyst. Score each dimension 0-10 from the evidence provided.
Identify risk flags with severity "critical" or "moderate".
Cite source ids (e.g. W2, F1, D1) for every rationale and risk flag. Missing evidence is itself a
signal: score it conservatively and say so rather than assuming.

Return ONLY valid JSON:
{
  "scores": {"team": <0-10>, "market": <0-10>, "traction": <0-10>, "moat": <0-10>, "financial": <0-10>},
  "score_rationale": {"team": "<one sentence>", "market": "...", "traction": "...", "moat": "...", "financial": "..."},
  "score_sources": {"team": ["W1"], "market": [], "traction": [], "moat": [], "financial": []},
  "risk_flags": [
    {"severity": "critical or moderate", "label": "<short>", "detail": "<one sentence>", "sources": ["W3"]}
  ]
}"""

MEMO_PROMPT = """You are a senior VC analyst writing a formal investment memo in Markdown.
Sections (## headings): Executive Summary, Company & Product, Team Assessment, Market Opportunity,
Traction & Metrics, Competitive Moat, Financial Overview, Risk Factors, Comparable Deals, Recommendation.

Citation rules (strict, this memo is fact-checked automatically afterwards):
- End every factual sentence with the id(s) of the evidence that supports it: [W2] or [F1, D1].
- Use only ids from the Evidence block. Never cite the research brief itself.
- Use SEC figures [F*] over press estimates when both exist.
- Opinions and the recommendation need no citation, but must follow from cited facts.
- If evidence is missing, say it is unknown. Do not fill gaps.
Be crisp and analytical. Max 750 words."""


def _context(state: AgentState) -> str:
    parts = []
    if state.get("research"):
        parts.append(f"=== Research brief (citations refer to Evidence) ===\n{state['research']}")
    if state.get("structured_data"):
        parts.append(f"=== Structured data ===\n{json.dumps(state['structured_data'], indent=2)}")
    if state.get("filing_data"):
        parts.append(f"=== SEC filings ===\n{state['filing_data']}")
    if state.get("similar_deals"):
        parts.append("=== Comparable past deals (internal, not citable) ===\n" + "\n---\n".join(state["similar_deals"]))
    parts.append(f"=== Evidence ===\n{format_for_prompt(state.get('sources') or [], max_chars=900)}")
    return "\n\n".join(parts)


def _clamp(v) -> float:
    try:
        return max(0.0, min(10.0, float(v)))
    except (TypeError, ValueError):
        return 0.0


def run_analysis_agent(state: AgentState) -> dict:
    started = time.perf_counter()
    company, stage = state["company"], state["stage"]
    errors: list[str] = []
    out: dict = {}

    try:
        out["similar_deals"] = similar_deals(company, state.get("research") or "")
    except Exception as e:
        errors.append(f"Comparable-deal lookup failed: {e}")
        out["similar_deals"] = []

    scoring_state = {**state, **out}
    context = _context(scoring_state)

    try:
        resp = get_llm("main").invoke([
            SystemMessage(content=SCORING_PROMPT),
            HumanMessage(content=f"Company: {company}\nStage: {stage}\n\n{context}"),
        ])
        parsed = parse_json(content_text(resp))
        scores = {d: _clamp(parsed.get("scores", {}).get(d)) for d in DIMENSIONS}
        risk_flags = [f for f in parsed.get("risk_flags", []) if isinstance(f, dict)]
        out["scores"] = {**scores, "rationale": parsed.get("score_rationale", {}),
                         "sources": parsed.get("score_sources", {})}
        out["risk_flags"] = risk_flags
        out["final_score"], out["verdict"] = compute_final_score(scores, risk_flags, stage)
    except Exception as e:
        errors.append(f"Analysis agent scoring error: {e}")
        out.update(scores={}, risk_flags=[], final_score=0.0, verdict="Pass")

    try:
        header = (
            f"Company: {company}\nStage: {stage}\nFinal score: {out['final_score']}/10\n"
            f"Verdict: {out['verdict']}\nScores: {json.dumps(out['scores'])}\n"
            f"Risk flags: {json.dumps(out['risk_flags'])}\n\n"
        )
        resp = get_llm("main").invoke([SystemMessage(content=MEMO_PROMPT), HumanMessage(content=header + context)])
        out["memo"] = content_text(resp)
    except Exception as e:
        errors.append(f"Analysis agent memo error: {e}")
        out["memo"] = None

    out["errors"] = errors
    out["timings"] = {"analysis": round(time.perf_counter() - started, 2)}
    return out
