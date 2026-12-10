import json
import logging
import os
from contextlib import asynccontextmanager
from typing import Literal

from dotenv import load_dotenv

load_dotenv()

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy import text

from backend import graph
from backend.db import database as db
from backend.sources import public_view

log = logging.getLogger("vc_agent")

Stage = Literal["seed", "series_a", "series_b"]


@asynccontextmanager
async def lifespan(app: FastAPI):
    db.init_db()
    yield


app = FastAPI(
    title="VC Deal Research API",
    version="2.0.0",
    description="Multi-agent company research: web search, market data and SEC filings in, "
                "a cited and fact-checked investment memo out.",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[o.strip() for o in os.environ.get("CORS_ORIGINS", "*").split(",")],
    allow_methods=["*"],
    allow_headers=["*"],
)


# ---------- Request models ----------

class AnalyzeRequest(BaseModel):
    company: str = Field(..., min_length=1, max_length=120, examples=["Snowflake"])
    stage: Stage = "series_a"


class CompareRequest(BaseModel):
    company_a: str
    company_b: str


# ---------- Serialization ----------

def _load(raw, default):
    try:
        return json.loads(raw) if raw else default
    except (TypeError, ValueError):
        return default


def _deal_summary(deal) -> dict:
    return {
        "id": deal.id,
        "company": deal.company,
        "stage": deal.stage,
        "final_score": deal.final_score,
        "verdict": deal.verdict,
        "sector": deal.sector,
        "supported_pct": deal.supported_pct,
        "duration_seconds": deal.duration_seconds,
        "analyzed_at": deal.analyzed_at.isoformat() if deal.analyzed_at else None,
    }


def _deal_detail(deal) -> dict:
    return {
        **_deal_summary(deal),
        "scores": _load(deal.scores_json, {}),
        "risk_flags": _load(deal.risk_flags_json, []),
        "structured_data": _load(deal.structured_data_json, {}),
        "sec_financials": _load(deal.sec_financials_json, None),
        "memo": deal.memo,
        "research": deal.research,
        "sources": public_view(_load(deal.sources_json, [])),
        "claims": _load(deal.claims_json, []),
        "verification": _load(deal.verification_json, {}),
        "similar_deals": _load(deal.similar_deals_json, []),
        "timings": _load(deal.timings_json, {}),
        "errors": _load(deal.errors_json, []),
    }


def _persist(state: dict) -> dict:
    deal = db.save_deal(state)
    try:
        from backend.memory import remember_deal

        remember_deal(deal.id, state)
    except Exception as e:  # vector memory is best-effort
        log.warning("could not index deal %s in vector memory: %s", deal.id, e)
    return _deal_detail(deal)


# ---------- Endpoints ----------

@app.get("/health", tags=["meta"])
def health():
    try:
        with db.engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        database = "ok"
    except Exception as e:
        database = f"error: {e.__class__.__name__}"
    return {"status": "ok", "database": database, "dialect": db.engine.dialect.name}


@app.post("/analyze", tags=["analysis"])
def analyze(req: AnalyzeRequest):
    """Run the full pipeline and return the saved deal, including sources and claim checks."""
    state = graph.run_analysis(company=req.company.strip(), stage=req.stage)
    return _persist(state)


@app.post("/analyze/stream", tags=["analysis"])
def analyze_stream(req: AnalyzeRequest):
    """Same as /analyze, streamed as Server-Sent Events: one `step` event per agent,
    then a `result` event with the saved deal."""

    def events():
        try:
            for kind, payload in graph.stream_analysis(req.company.strip(), req.stage):
                if kind == "step":
                    yield f"event: step\ndata: {json.dumps(payload)}\n\n"
                else:
                    yield f"event: result\ndata: {json.dumps(_persist(payload), default=str)}\n\n"
        except Exception as e:
            log.exception("analysis stream failed")
            yield f"event: error\ndata: {json.dumps({'detail': str(e)})}\n\n"

    return StreamingResponse(events(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


@app.get("/deals", tags=["deals"])
def list_deals():
    return [_deal_summary(d) for d in db.get_all_deals()]


@app.get("/deals/{deal_id}", tags=["deals"])
def get_deal(deal_id: int):
    deal = db.get_deal_by_id(deal_id)
    if not deal:
        raise HTTPException(status_code=404, detail="Deal not found")
    return _deal_detail(deal)


@app.delete("/deals/{deal_id}", status_code=204, tags=["deals"])
def delete_deal(deal_id: int):
    if not db.delete_deal(deal_id):
        raise HTTPException(status_code=404, detail="Deal not found")


@app.post("/compare", tags=["deals"])
def compare_deals(req: CompareRequest):
    deal_a = db.get_latest_deal_for(req.company_a)
    deal_b = db.get_latest_deal_for(req.company_b)
    missing = [name for name, d in ((req.company_a, deal_a), (req.company_b, deal_b)) if not d]
    if missing:
        raise HTTPException(
            status_code=404,
            detail=f"Companies not yet analyzed: {', '.join(missing)}. Run /analyze first.",
        )

    def side(deal):
        raw = _load(deal.scores_json, {})
        return {
            **_deal_summary(deal),
            "scores": {k: v for k, v in raw.items() if k not in ("rationale", "sources")},
        }

    return {"company_a": side(deal_a), "company_b": side(deal_b)}


@app.get("/sectors", tags=["deals"])
def sectors():
    return db.get_sector_stats()
