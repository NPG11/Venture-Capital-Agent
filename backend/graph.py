"""Agent pipeline.

    research ┐
    data     ├─> analysis -> verify -> END
    filing   ┘

The three collection agents run in parallel (same LangGraph superstep);
analysis waits for all of them.
"""

import time
from typing import Iterator

from langgraph.graph import END, START, StateGraph

from backend.agents.analysis import run_analysis_agent
from backend.agents.data import run_data_agent
from backend.agents.filing import run_filing_agent
from backend.agents.research import run_research_agent
from backend.agents.verify import run_verify_agent
from backend.state import AgentState

COLLECTORS = {
    "research": run_research_agent,
    "data": run_data_agent,
    "filing": run_filing_agent,
}


def build_graph():
    graph = StateGraph(AgentState)
    for name, fn in COLLECTORS.items():
        graph.add_node(name, fn)
        graph.add_edge(START, name)
    graph.add_node("analysis", run_analysis_agent)
    graph.add_node("verify", run_verify_agent)
    graph.add_edge(list(COLLECTORS), "analysis")
    graph.add_edge("analysis", "verify")
    graph.add_edge("verify", END)
    return graph.compile()


agent_graph = build_graph()


def initial_state(company: str, stage: str) -> AgentState:
    return {
        "company": company,
        "stage": stage,
        "sources": [],
        "errors": [],
        "timings": {},
        "research": None,
        "structured_data": None,
        "sec_financials": None,
        "filing_data": None,
        "similar_deals": None,
        "scores": None,
        "risk_flags": None,
        "memo": None,
        "verdict": None,
        "final_score": None,
        "claims": None,
        "verification": None,
    }


def _sort_sources(state: dict) -> dict:
    order = {"F": 0, "D": 1, "W": 2}
    state["sources"] = sorted(state.get("sources") or [], key=lambda s: (order.get(s["id"][0], 9), int(s["id"][1:])))
    return state


def run_analysis(company: str, stage: str) -> dict:
    started = time.perf_counter()
    state = agent_graph.invoke(initial_state(company, stage))
    state["timings"] = {**(state.get("timings") or {}), "total": round(time.perf_counter() - started, 2)}
    return _sort_sources(state)


def stream_analysis(company: str, stage: str) -> Iterator[tuple[str, dict]]:
    """Yield ("step", {...}) as each agent finishes, then ("done", final_state)."""
    started = time.perf_counter()
    final: dict = {}
    for mode, chunk in agent_graph.stream(initial_state(company, stage), stream_mode=["updates", "values"]):
        if mode == "updates":
            for node, update in chunk.items():
                yield "step", {
                    "agent": node,
                    "seconds": (update or {}).get("timings", {}).get(node),
                    "elapsed": round(time.perf_counter() - started, 2),
                    "sources_found": len((update or {}).get("sources") or []),
                }
        else:
            final = chunk
    final["timings"] = {**(final.get("timings") or {}), "total": round(time.perf_counter() - started, 2)}
    yield "done", _sort_sources(final)
