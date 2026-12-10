# VC Agent

A multi-agent system for VC deal research. Enter any company name and 5 specialized AI
agents pull **SEC filings, market data and web search** into one investment memo. Every
claim is **cited and checked against its source**, scored against a stage-aware investment
rubric, and delivered in under 60 seconds.

## How it works

```
 research  (Tavily web search, 5 queries in parallel)  ┐
 data      (Wikipedia, Yahoo Finance, Clearbit)        ├─► analysis ─► verify
 filing    (SEC EDGAR XBRL financials + filings)       ┘   scoring     claim-by-claim
                                                           cited memo  source check
```

**Research agent**: runs targeted web searches through Tavily across 5 mandatory
categories (funding, traction, team, competitors and recent news), all at once. It then
writes a research brief that cites every fact.

**Data agent**: pulls structured company data from Wikipedia, Yahoo Finance and Clearbit,
and normalizes it into a clean JSON profile. Each field records the source that states it.

**Filing agent**: resolves the company to its SEC CIK and reads EDGAR's XBRL `companyfacts`
API for reported revenue, gross profit, operating and net income, cash flow, R&D and cash.
It then derives YoY growth, margins, burn and runway, and links the latest 10-K, 10-Q and
8-K filings. No LLM touches these figures.

**Analysis agent**: retrieves similar past deals from a ChromaDB vector store (RAG),
applies the stage-aware weighted scoring rubric across 5 dimensions, and writes a full
investment memo with inline citations.

**Verify agent**: splits the memo into claims. A model judges each claim against only the
sources it cites and must quote the supporting passage. The code then confirms the quote
really appears in that source. If it doesn't, the claim is marked `unverified`, so the
model cannot grade its own homework. Uncited numbers and citations to unknown sources are
flagged too.

The research, data and filing agents run in parallel, in the same LangGraph step. State
keys they share (`sources`, `errors`, `timings`) use reducers so their results merge.

### Citations

Every piece of evidence gets an id: `W*` for web, `D*` for data providers and `F*` for SEC.
The prompts require an inline citation like `[F1]` on every factual sentence. The dashboard
renders these as chips that jump to the source.

## Scoring model

Dimension scores (0–10) are weighted differently based on company stage:

| Dimension | Seed | Series A | Series B |
|---|---|---|---|
| Team | 35% | 25% | 15% |
| Market | 25% | 20% | 15% |
| Traction | 15% | 30% | 35% |
| Moat | 15% | 15% | 20% |
| Financial | 10% | 10% | 15% |

Risk flags apply score penalties (−0.3 critical, −0.1 moderate). Two or more critical flags
mean an automatic Pass. Otherwise: Invest at 7.5 or above, Watch at 5.5 or above.

## Tech stack

| Layer | Technology |
|---|---|
| Agent orchestration | LangGraph (parallel fan-out and fan-in) |
| LLM backbone | Claude API (Sonnet for scoring and memos, Haiku for extraction and fact-checking) |
| Web search | Tavily |
| Vector store / RAG | ChromaDB |
| Financial data | SEC EDGAR XBRL, Yahoo Finance |
| Backend API | FastAPI, with Server-Sent Events for live progress |
| Database | SQLite (dev) / PostgreSQL (prod) |
| Frontend | React + Vite + Tailwind + Recharts, served by nginx |
| Infrastructure | Docker, docker compose, GitHub Actions, AWS ECR/ECS |

## Features

- 5-agent pipeline with parallel data collection and shared LangGraph state
- Inline citations on every claim, and a per-claim source check with a "% supported" score
- Reported financials straight from SEC XBRL data
- Stage-aware weighted scoring (Seed / Series A / Series B)
- RAG-augmented analysis using past deal memos
- Persistent deal database with full memo, source and claim history
- Live per-agent progress while an analysis runs
- Head-to-head company comparison
- Sector trend analytics across all analyzed deals
- Interactive React dashboard

## Getting started

```bash
cp .env.example .env        # add ANTHROPIC_API_KEY, TAVILY_API_KEY, SEC_USER_AGENT
docker compose up --build   # Postgres + API on :8000 + dashboard on :8080
```

Or without Docker (uses SQLite):

```bash
# Backend
pip install -r requirements.txt
python scripts/dev_server.py        # API at http://localhost:8000, Swagger UI at /docs

# Frontend
cd frontend
npm install
npm run dev
```

`SEC_USER_AGENT` matters. SEC rejects company lookups that don't include a contact, for
example `VCAgent you@yourdomain.com`. Without it the filing step is skipped, and the analysis
shows that as a warning.

## API endpoints

| Method | Endpoint | Description |
|---|---|---|
| POST | /analyze | Run all agents on a company and return the saved deal |
| POST | /analyze/stream | Same, as Server-Sent Events: one `step` event per agent, then `result` |
| GET | /deals | List all past deals |
| GET | /deals/{id} | Full deal detail with sources, claim checks and timings |
| DELETE | /deals/{id} | Delete a deal |
| POST | /compare | Compare the latest analyses of two companies |
| GET | /sectors | Sector trend analytics |
| GET | /health | API and database status |

## Tests and CI

```bash
pip install -r requirements-dev.txt
pytest -q
```

The tests fake the LLM and every network call. They cover scoring, JSON parsing, claim
extraction, quote matching, SEC parsing (including name matching, so "Ramp" doesn't resolve
to LiveRamp's ticker), the parallel graph, and every endpoint including the SSE stream.

GitHub Actions (`.github/workflows/ci.yml`) runs the tests against SQLite and Postgres,
builds the frontend, and builds both Docker images.

## Deploy to AWS

`.github/workflows/deploy.yml` pushes both images to ECR and redeploys ECS services after
CI passes on `main`. It stays off until you set it up once:

1. Create ECR repositories `vc-agent-backend` and `vc-agent-frontend`.
2. Create an RDS Postgres instance and an ECS cluster with services `vc-agent-backend` and
   `vc-agent-frontend`. Their task definitions use the `:latest` images. The backend needs
   `DATABASE_URL`, `ANTHROPIC_API_KEY`, `TAVILY_API_KEY` and `SEC_USER_AGENT` from Secrets
   Manager. Enable Service Connect so the frontend's nginx can reach `backend:8000`.
3. Create an IAM role GitHub can assume through OIDC, with ECR push and
   `ecs:UpdateService` permissions.
4. In the GitHub repo, set the variables `AWS_REGION` and `ECS_CLUSTER`, and the secret
   `AWS_DEPLOY_ROLE_ARN`.
