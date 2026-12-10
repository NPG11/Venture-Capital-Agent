import operator
from typing import Annotated, Optional, TypedDict


def merge_dicts(a: Optional[dict], b: Optional[dict]) -> dict:
    return {**(a or {}), **(b or {})}


class AgentState(TypedDict):
    company: str
    stage: str
    # Research, data and filing agents run in parallel, so every key they all
    # write to needs a reducer that merges updates instead of overwriting.
    sources: Annotated[list, operator.add]
    errors: Annotated[list, operator.add]
    timings: Annotated[dict, merge_dicts]
    research: Optional[str]
    structured_data: Optional[dict]
    sec_financials: Optional[dict]
    filing_data: Optional[str]
    similar_deals: Optional[list]
    scores: Optional[dict]
    risk_flags: Optional[list]
    memo: Optional[str]
    verdict: Optional[str]
    final_score: Optional[float]
    claims: Optional[list]
    verification: Optional[dict]
