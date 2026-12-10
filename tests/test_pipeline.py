"""End-to-end pipeline and API tests with the LLM and every network call faked."""

import json

import pytest
from fastapi.testclient import TestClient

from backend import graph
from backend.tools import sec
from tests.test_sec import FACTS

WEB_RESULTS = [
    {"title": "Acme raises Series B", "url": "https://news.example/acme-b",
     "content": "Acme Corp announced it raised $50 million in a Series B led by Sequoia Capital."},
    {"title": "Acme CEO profile", "url": "https://news.example/ceo",
     "content": "Acme was founded in 2019 by Jane Doe, previously at Stripe."},
]

MEMO = """## Executive Summary
Acme raised $50 million in a Series B [W1]. Revenue was $1000 for fiscal year 2024 [F1].
Acme has 10,000 paying customers [W1]. Gross margin was 70%.
## Recommendation
Watch.
"""

VERDICTS = [
    {"id": 1, "verdict": "supported", "source_id": "W1",
     "quote": "raised $50 million in a Series B led by Sequoia Capital", "note": "matches"},
    # model claims support but invents the quote -> must be downgraded
    {"id": 2, "verdict": "supported", "source_id": "F1",
     "quote": "Revenue for the year was one thousand dollars exactly", "note": "matches"},
    {"id": 3, "verdict": "unsupported", "source_id": "W1", "quote": "", "note": "no customer count"},
]

REPLIES = {
    "VC research analyst": "Acme raised $50M [W1]. Founded 2019 by Jane Doe [W2].",
    "VC data analyst": json.dumps({"company_name": "Acme", "sector": "Software", "founded_year": 2019,
                                   "field_sources": {"founded_year": ["D1"]}}),
    "Score each dimension": json.dumps({
        "scores": {"team": 7, "market": 6, "traction": 6, "moat": 5, "financial": 6},
        "score_rationale": {"team": "Experienced founder [W2]"},
        "score_sources": {"team": ["W2"]},
        "risk_flags": [{"severity": "moderate", "label": "Competition", "detail": "Crowded", "sources": []}],
    }),
    "formal investment memo": MEMO,
    "fact-checker": "```json\n" + json.dumps(VERDICTS) + "\n```",
}


@pytest.fixture
def offline(monkeypatch, fake_llm_factory):
    monkeypatch.setattr("backend.agents.research._search_all", lambda c: (WEB_RESULTS, []))
    monkeypatch.setattr(sec, "resolve_company", lambda q: {"cik": 1, "ticker": "ACME", "name": "Acme Inc."})
    monkeypatch.setattr(sec, "fetch_company_facts", lambda cik: FACTS)
    monkeypatch.setattr(sec, "fetch_submissions", lambda cik: {"filings": {"recent": {}}})
    monkeypatch.setattr("backend.agents.data._fetch_wikipedia", lambda c: {
        "title": "Wikipedia: Acme", "url": "https://en.wikipedia.org/wiki/Acme",
        "text": "Acme is a software company founded in 2019."})
    monkeypatch.setattr("backend.agents.data._fetch_yfinance", lambda t: None)
    monkeypatch.setattr("backend.agents.data._fetch_clearbit", lambda c: None)
    monkeypatch.setattr("backend.agents.analysis.similar_deals", lambda c, q: [])
    monkeypatch.setattr("backend.memory.remember_deal", lambda deal_id, state: None)
    return fake_llm_factory(REPLIES)


def test_pipeline_collects_sources_from_parallel_agents(offline):
    state = graph.run_analysis("Acme", "series_a")
    ids = [s["id"] for s in state["sources"]]
    assert ids == ["F1", "D1", "W1", "W2"]  # merged from three parallel agents, sorted
    assert set(state["timings"]) >= {"research", "data", "filing", "analysis", "verify", "total"}
    assert state["structured_data"]["ticker"] == "ACME"
    assert state["sec_financials"]["metrics"]["revenue"]["value"] == 1000
    assert state["verdict"] in {"Invest", "Watch", "Pass"}
    assert state["errors"] == []


def test_claim_check_downgrades_fabricated_quotes(offline):
    state = graph.run_analysis("Acme", "series_a")
    status = {c["id"]: c["status"] for c in state["claims"]}
    assert status == {1: "supported", 2: "unverified", 3: "unsupported", 4: "uncited"}
    v = state["verification"]
    assert v["total_claims"] == 4 and v["supported"] == 1 and v["supported_pct"] == 25.0


@pytest.fixture
def client(offline):
    from backend.main import app

    with TestClient(app) as c:
        yield c


def test_api_analyze_saves_and_serves_deal(client):
    res = client.post("/analyze", json={"company": "Acme", "stage": "seed"})
    assert res.status_code == 200
    body = res.json()
    assert body["supported_pct"] == 25.0
    assert {s["id"] for s in body["sources"]} == {"F1", "D1", "W1", "W2"}
    assert all("text" not in s for s in body["sources"])

    detail = client.get(f"/deals/{body['id']}").json()
    assert detail["claims"][0]["status"] == "supported"
    assert detail["sector"] == "Software"
    assert any(d["id"] == body["id"] for d in client.get("/deals").json())


def test_api_rejects_bad_stage(client):
    assert client.post("/analyze", json={"company": "Acme", "stage": "series_z"}).status_code == 422


def test_api_stream_emits_steps_then_result(client):
    with client.stream("POST", "/analyze/stream", json={"company": "Acme"}) as res:
        raw = "".join(res.iter_text())
    events = [block.split("\n")[0].removeprefix("event: ") for block in raw.strip().split("\n\n")]
    assert events[-1] == "result"
    assert {"research", "data", "filing", "analysis", "verify"} <= {
        json.loads(b.split("data: ", 1)[1])["agent"] for b in raw.strip().split("\n\n") if b.startswith("event: step")
    }


def test_api_compare_delete_and_health(client):
    a = client.post("/analyze", json={"company": "Acme"}).json()
    b = client.post("/analyze", json={"company": "Beta"}).json()
    cmp = client.post("/compare", json={"company_a": "acme", "company_b": "Beta"}).json()
    assert cmp["company_a"]["id"] == a["id"] and "rationale" not in cmp["company_a"]["scores"]
    assert client.post("/compare", json={"company_a": "acme", "company_b": "nope"}).status_code == 404
    assert client.delete(f"/deals/{b['id']}").status_code == 204
    assert client.get(f"/deals/{b['id']}").status_code == 404
    assert client.get("/health").json()["database"] == "ok"
    assert client.get("/sectors").status_code == 200


def test_verify_splits_long_memos_into_batches(monkeypatch, fake_llm_factory):
    from backend.agents import verify

    src = {"id": "W1", "kind": "web", "title": "t", "url": "u",
           "text": "Acme Corp announced it raised $50 million in a Series B led by Sequoia Capital."}
    memo = " ".join(f"Fact number {i} about Acme [W1]." for i in range(25))

    def reply(messages):
        claims = json.loads(messages[1].content.split("Claims:\n", 1)[1])
        return json.dumps([{"id": c["id"], "verdict": "supported", "source_id": "W1",
                            "quote": "raised $50 million in a Series B"} for c in claims])

    llm = fake_llm_factory({"fact-checker": reply})
    out = verify.run_verify_agent({"memo": memo, "sources": [src]})
    assert len(llm.calls) == 3  # 25 claims in batches of 10
    assert out["verification"]["supported"] == 25 and out["errors"] == []
