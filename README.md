# VC Agent

Multi-agent company research for venture investors. Give it a company name and it pulls
**SEC filings, market data and web search** into one investment memo where every claim is
**cited and checked against its source**. Typical runs finish in under a minute.

## How it works

```
 research  (Tavily web search, 5 queries in parallel)  ┐
 data      (Wikipedia, Yahoo Finance, Clearbit)        ├─► analysis ─► verify
 filing    (SEC EDGAR XBRL financials + filings)       ┘   scoring     claim-by-claim
                                                           cited memo  source check
```

- **Parallel collection.** The three collection agents run in the same LangGraph step.
  State keys they share (`sources`, `errors`, `timings`) use reducers so their results merge.
- **Real SEC numbers.** The filing agent resolves the company to its SEC CIK and reads the
  XBRL `companyfacts` API: revenue, gross profit, operating and net income, cash flow, R&D and
  cash. It then derives YoY growth, margins, burn and runway. No LLM touches these figures.
- **Every source has an id.** Sources are `W*` (web), `D*` (data) and `F*` (SEC). Prompts
  require an inline citation like `[F1]` on every factual sentence.
- **Source check.** The verify agent splits the memo into claims. A model judges each
  claim against only the sources it cites and must quote the supporting passage. The code
  then confirms the quote really appears in that source. If it doesn't, the claim is marked
  `unverified`, so the model cannot grade its own homework. Uncited numbers and citations
  to unknown ids are flagged too.
- **Scoring.** Five dimensions with stage-specific weights, minus penalties for risk flags
  (`backend/scoring.py`). Two or more critical flags mean an automatic Pass.
- **Memory.** Each saved deal goes into ChromaDB, so later analyses can pull comparables.

## Run it

```bash
cp .env.example .env        # add ANTHROPIC_API_KEY, TAVILY_API_KEY, SEC_USER_AGENT
docker compose up --build   # Postgres + API on :8000 + dashboard on :8080
```

Or without Docker (uses SQLite):

```bash
pip install -r requirements.txt
python scripts/dev_server.py        # API at http://localhost:8000, Swagger UI at /docs
cd frontend && npm install && npm run dev
```

`SEC_USER_AGENT` matters. SEC rejects company lookups that don't include a contact, for
example `VCAgent you@yourdomain.com`. Without it the filing step is skipped, and the analysis
shows that as a warning.

## API

| Method | Path | |
|---|---|---|
| POST | `/analyze` | Run the pipeline and return the saved deal |
| POST | `/analyze/stream` | Same, as Server-Sent Events: one `step` event per agent, then `result` |
| GET | `/deals`, `/deals/{id}` | List deals, or get one with its sources, claims and timings |
| DELETE | `/deals/{id}` | Delete a deal |
| POST | `/compare` | Compare the latest analyses of two companies |
| GET | `/sectors` | Deal count, average score and invest rate per sector |
| GET | `/health` | API and database status |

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
