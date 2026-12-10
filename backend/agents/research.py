import os
import time
from concurrent.futures import ThreadPoolExecutor

from langchain_core.messages import HumanMessage, SystemMessage

from backend.llm import content_text, get_llm
from backend.sources import format_for_prompt, make_source
from backend.state import AgentState

SEARCH_CATEGORIES = [
    "{company} total funding raised valuation investors",
    "{company} revenue growth ARR traction metrics",
    "{company} founding team CEO background",
    "{company} competitors competitive landscape market",
    "{company} latest news",
]

MAX_RESULTS_PER_QUERY = 3

SYSTEM_PROMPT = """You are a VC research analyst. Synthesize the numbered search results into a
research brief with sections: Company overview, Founding team, Market & competitors,
Recent news & signals, Key unknowns.

Citation rules (strict):
- Every factual sentence must end with the id of the source that supports it, e.g. [W3] or [W1, W4].
- Only cite ids that appear in the results. Never invent a source.
- If the results do not support a fact, do not state it; list it under Key unknowns instead.
Max 600 words."""


def _search_all(company: str) -> tuple[list[dict], list[str]]:
    from tavily import TavilyClient

    tavily = TavilyClient(api_key=os.environ["TAVILY_API_KEY"])
    errors: list[str] = []

    def run(template: str):
        query = template.format(company=company)
        try:
            return tavily.search(query=query, max_results=MAX_RESULTS_PER_QUERY).get("results", [])
        except Exception as e:  # one failed query should not sink the brief
            errors.append(f"Tavily query failed '{query}': {e}")
            return []

    with ThreadPoolExecutor(max_workers=len(SEARCH_CATEGORIES)) as pool:
        batches = list(pool.map(run, SEARCH_CATEGORIES))

    seen, results = set(), []
    for batch in batches:
        for r in batch:
            url = r.get("url")
            if url and url not in seen and (r.get("content") or "").strip():
                seen.add(url)
                results.append(r)
    return results, errors


def run_research_agent(state: AgentState) -> dict:
    started = time.perf_counter()
    company = state["company"]
    errors: list[str] = []
    sources = []
    research = None

    try:
        results, search_errors = _search_all(company)
        errors.extend(search_errors)
        sources = [
            make_source(f"W{i}", "web", r.get("title"), r.get("url"), r.get("content"))
            for i, r in enumerate(results, start=1)
        ]

        if sources:
            evidence = format_for_prompt(sources, max_chars=1200)
            response = get_llm("fast").invoke([
                SystemMessage(content=SYSTEM_PROMPT),
                HumanMessage(content=f"Company: {company}\n\nSearch results:\n{evidence}"),
            ])
            research = content_text(response)
        else:
            errors.append("Research agent: no web results retrieved")
    except Exception as e:
        errors.append(f"Research agent error: {e}")

    return {
        "research": research,
        "sources": sources,
        "errors": errors,
        "timings": {"research": round(time.perf_counter() - started, 2)},
    }
