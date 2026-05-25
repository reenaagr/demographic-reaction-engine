# Demographic Reaction Engine

Test how the US population would react to a startup pitch, ad headline, product page, YouTube video, or policy proposal — before you ship it. The engine simulates a representative cross-section of America by combining Google Gemini with the **NVIDIA Nemotron-Personas-USA** dataset (synthetic personas grounded in US Census distributions for age, gender, education, occupation, marital status, city, and state).

Submit any copy or URL and the app fans out one Gemini call per simulated persona, then aggregates the reactions into: an overall stance score, per-segment breakdowns across eight demographic dimensions (age, education, region, gender, marital status, income, occupation category, ethnicity), a histogram of where individual agents land on the support/oppose spectrum, a heatmap of demographic archetypes, raw verbatim quotes, and a browsable directory of every simulated agent with the score and quote they personally produced.

## Repository layout

```
backend/                  FastAPI backend (Python)
  server.py               POST /api/react fan-out + static SPA serving in prod
  requirements.txt        Python dependencies
  scripts/                Data-prep scripts (fetch_nemotron.py)
  .env.example            Sample env file (copy to .env)

web-app/                  React + Vite frontend (TypeScript)
  src/App.tsx             Orchestrates pitch submission, fetch, render
  src/components/         Hero, InputConsole, LoadingState, ErrorBanner,
                          StanceDistribution, ExecutionSummary, VerbatimGrid,
                          ArchetypeHeatmap, AgentDirectory, Footer
  src/data/               Nemotron persona JSON + persona sampler
  src/utils/              evaluationMapper.ts (per-agent → dimension aggregation)
  vite.config.ts          Dev proxy forwards /api → backend

Dockerfile                Multi-stage build: Node → Vite build → Python runtime
deploy.sh                 Manual Cloud Run deploy (Secret Manager + gcloud run)
```

## How it works

1. **Persona pool** — On startup the frontend loads the personas shipped in [web-app/src/data/nemotron-agents.json](web-app/src/data/nemotron-agents.json) (a working-age sample drawn from the Nemotron dimensions; see [Dataset manipulations](#dataset-manipulations) below). You pick a subset size (100 up to the full pool) at simulation time via the slider in [InputConsole.tsx](web-app/src/components/InputConsole.tsx).
2. **Pitch submission** — You paste copy or a URL into the input console. The frontend snapshots the sampled agent IDs and POSTs `{ pitch, agentIds }` to `/api/react`. If a URL is detected, [backend/server.py](backend/server.py) scrapes the page title, meta description, and stripped body text (up to 2 URLs, 6s timeout each) and prepends the extracted context into the per-agent prompt.
3. **Per-agent fan-out** — The backend issues **one Gemini call per persona** (model `gemini-3.5-flash`, temperature 0.85) in parallel, bounded by an asyncio semaphore (default 25, override via `AGENT_FANOUT_CONCURRENCY`). Each call ships that persona's full Nemotron narrative (name, age, gender, city/state, region, education, occupation, marital status, income, and the persona/cultural/professional narratives) and asks the model to role-play that specific individual. The structured JSON response returns a single `score` (-100 to +100), a 1–3 sentence first-person `quote`, plus 1–3 `concerns` and 1–3 `benefits`. Per-agent failures degrade gracefully (score 0, empty quote) rather than failing the whole run.
4. **Dimension aggregation** — [web-app/src/utils/evaluationMapper.ts](web-app/src/utils/evaluationMapper.ts) is the single source of truth for derived views. It buckets the per-agent reactions into eight demographic dimensions — age group, education, region, gender, marital status, income bracket, occupation category, and ethnicity (inferred from the persona's cultural background narrative). For each bucket it averages the per-agent scores and surfaces the most frequently mentioned concerns and benefits. It also generates the executive synthesis (winners/losers narrative, key takeaway, polarization summary) from the same per-agent reactions.
5. **Visualization** — The frontend then renders:
   - **Stance distribution histogram** — [StanceDistribution.tsx](web-app/src/components/StanceDistribution.tsx) bins all agents into 20 stance buckets from strong oppose to strong support.
   - **Executive summary** — [ExecutionSummary.tsx](web-app/src/components/ExecutionSummary.tsx) shows overall score, support rate, oppose rate, polarization index, and the derived narrative summary.
   - **Verbatim grid** — [VerbatimGrid.tsx](web-app/src/components/VerbatimGrid.tsx) shows six raw Gemini quotes spread across the score range, color-coded by sentiment.
   - **Archetype heatmap** — [ArchetypeHeatmap.tsx](web-app/src/components/ArchetypeHeatmap.tsx) crosstabs demographic segments against stance.
   - **Agent directory** — [AgentDirectory.tsx](web-app/src/components/AgentDirectory.tsx) lists every individual agent with their bio, their actual per-agent score, and the verbatim quote Gemini returned for them.

## Run locally

### Prerequisites

- [Node.js](https://nodejs.org/) 18 or newer
- Python 3.12 or newer
- A [Google Gemini API key](https://aistudio.google.com/app/apikey)

### 1. Install dependencies

```bash
# Frontend
cd web-app && npm install && cd ..

# Backend
cd backend && pip install -r requirements.txt && cd ..
```

### 2. Configure environment variables

Copy the example env file in `backend/` and fill in your Gemini API key:

```bash
cp backend/.env.example backend/.env
```

Then edit [backend/.env](backend/.env) and set:

```
GEMINI_API_KEY="your-gemini-api-key-here"
APP_URL="http://localhost:3000"
```

Optional tuning:

- `PORT` — overrides the FastAPI listen port (default `3000`).
- `AGENT_FANOUT_CONCURRENCY` — max concurrent Gemini calls during fan-out (default `25`). Raise for higher throughput, lower if you hit rate limits.

### 3. (Optional) Refresh the persona dataset

The repo already ships with [web-app/src/data/nemotron-agents.json](web-app/src/data/nemotron-agents.json). To re-fetch a fresh balanced sample of 20,000 personas from the NVIDIA Nemotron-Personas-USA dataset via the HuggingFace datasets-server API, run from the repo root:

```bash
python backend/scripts/fetch_nemotron.py
```

The output is always written to `web-app/src/data/nemotron-agents.json`.

### 4. Start the dev servers (two terminals)

Backend (FastAPI on port 3000):

```bash
cd backend && python server.py
```

Frontend (Vite dev server on port 5173, proxies `/api` to the backend):

```bash
cd web-app && npm run dev
```

Open the URL printed by Vite (typically [http://localhost:5173](http://localhost:5173)).

## Dataset manipulations

The shipped [web-app/src/data/nemotron-agents.json](web-app/src/data/nemotron-agents.json) is the upstream Nemotron-Personas-USA sample with two local modifications applied:

### Minors removed

All personas with `age < 18` were dropped (3,746 records). The remaining pool is 13,354 working-age agents. This avoids meaningless income matches for children and aligns the pool with the workforce universe used by ACS.

### Income enriched from Census ACS PUMS

Each agent received an `income` field via k-nearest-neighbor lookup against the **2023 ACS 1-year PUMS person records** (~3.4M rows from the U.S. Census Bureau).

**Matching keys (exact)**

| Agent field | PUMS field | Notes |
| --- | --- | --- |
| `state` | `STATE` | mapped through FIPS code table |
| `gender` | `SEX` | Male=1, Female=2 |
| `education` | `SCHL` bucket | HS = SCHL 01–17, Some College/Associate = 18–20, Bachelor's = 21 |
| `occupation` | `OCCP` | fuzzy match (token-Jaccard + singularization) on the 530 OCCP labels, with ~30 hand overrides for short/ambiguous strings ("Lawyer", "Architect", "Radiologist", etc.) |

**Distance + aggregation**

Within the matched cell, the **25 records closest by age** are selected, and the **weighted median** of `PINCP × ADJINC` (total personal income adjusted to 2023 dollars) is taken, weighted by the PUMS person weight `PWGTP`.

**Fallback ladder** when the exact cell has fewer than 5 records:

1. Same state, broader occupation group (OCCP first digit), same education and sex.
2. Drop the state requirement; keep occupation + education + sex.
3. Drop the state requirement and broaden occupation.

Agents with `occupation` = `"Not in Workforce"` or `"No Occupation"` are matched against PUMS records with no occupation (retirees, students, unemployed); their `PINCP` reflects Social Security, retirement, and other non-wage income.

**Result distribution**

- Income range: $0 – $418,000
- 25th percentile: $16,300 / median: $31,200 / 75th percentile: $51,000
- Match-source breakdown: 55% exact cell, 15% state + broader occupation, 30% NILF, <0.1% national fallback.

**Caveats**

- A handful of agents in the upstream dataset list high-credential occupations (Physician, Lawyer) with only HS or Bachelor's education. Because the matcher honors the education bucket, those agents get lower incomes than typical for their stated occupation — the inconsistency is in the input, not the lookup.
- ACS PUMS is U.S.-only. Puerto Rico is included (state FIPS 72).

## Commands

### Backend (`cd backend`)

| Command | Purpose |
| --- | --- |
| `python server.py` | Run FastAPI on port 3000 (or `$PORT`) |
| `pip install -r requirements.txt` | Install Python deps |
| `python scripts/fetch_nemotron.py` | Re-fetch the Nemotron personas dataset |

### Frontend (`cd web-app`)

| Command | Purpose |
| --- | --- |
| `npm install` | Install Node deps |
| `npm run dev` | Vite dev server (proxies `/api` → backend) |
| `npm run build` | Production build into `web-app/dist/` |
| `npm run preview` | Serve the production bundle for a quick check |
| `npm run lint` | Type-check with `tsc --noEmit` |

### Production

```bash
# Build the frontend, then run the backend (which serves dist/ as static)
cd web-app && npm run build && cd ..
cd backend && python server.py
```

Or use the Dockerfile (multi-stage build that produces a single image with the built frontend embedded in the Python runtime).

## Project layout

- [backend/server.py](backend/server.py) — FastAPI server exposing `POST /api/react`. Accepts `{ pitch, agentIds }`, scrapes any URLs in the pitch (up to 2), fans out one `gemini-3.5-flash` call per persona behind a configurable concurrency semaphore, and returns `{ pitch, reactions: [{ agentId, score, quote, concerns, benefits }] }`. Also serves the built React SPA from `dist/` (Docker) or `../web-app/dist` (local) in production.
- [web-app/src/App.tsx](web-app/src/App.tsx) — Top-level React component. Snapshots the sampled agents at submit time, sends their IDs to the backend, and renders the dashboard from the returned reactions.
- [web-app/src/data/personaGenerator.ts](web-app/src/data/personaGenerator.ts) — Loads the Nemotron personas JSON and returns a session-stable shuffled subsample (seed rotates each minute).
- [web-app/src/utils/evaluationMapper.ts](web-app/src/utils/evaluationMapper.ts) — Aggregates per-agent reactions into the eight-dimension `EvaluationResult` consumed by the dashboard, picks the verbatim sample, and derives the executive narrative.
- [web-app/src/components/](web-app/src/components/) — Dashboard panels: [Hero](web-app/src/components/Hero.tsx), [InputConsole](web-app/src/components/InputConsole.tsx), [LoadingState](web-app/src/components/LoadingState.tsx), [ErrorBanner](web-app/src/components/ErrorBanner.tsx), [StanceDistribution](web-app/src/components/StanceDistribution.tsx), [ExecutionSummary](web-app/src/components/ExecutionSummary.tsx), [VerbatimGrid](web-app/src/components/VerbatimGrid.tsx), [ArchetypeHeatmap](web-app/src/components/ArchetypeHeatmap.tsx), [AgentDirectory](web-app/src/components/AgentDirectory.tsx), [Footer](web-app/src/components/Footer.tsx).
- [backend/scripts/fetch_nemotron.py](backend/scripts/fetch_nemotron.py) — One-off script to refresh the persona dataset from HuggingFace.
- [web-app/vite.config.ts](web-app/vite.config.ts) — Vite + Tailwind + React plugin configuration (includes the `/api` dev proxy, defaulting to `BACKEND_URL` or `http://localhost:3000`).

## Example inputs to try

- A startup elevator pitch ("AI-powered tax filing for gig workers — $9/mo, files your quarterlies automatically")
- An ad headline or product tagline
- A URL to a product page, YouTube video, or news article
- A draft policy proposal ("A federal $15/hr minimum wage with regional cost-of-living adjustments")

## Troubleshooting

- **`GEMINI_API_KEY environment variable is required`** — Make sure you created a `backend/.env` file (not `.env.local`) and that the backend process was restarted after the change.
- **Port 3000 already in use** — Stop the other process or run with a different port via the `PORT` env var (e.g. `PORT=4000 python server.py`), then set `BACKEND_URL=http://localhost:4000` before `npm run dev` so the Vite proxy points at the new port.
- **Simulations are slow at high agent counts** — Each agent is one Gemini call. At 1,000 agents with the default concurrency of 25, expect ~40 sequential rounds of LLM latency. Raise `AGENT_FANOUT_CONCURRENCY` if your quota allows, or lower the population sample size.
- **Hitting Gemini rate limits** — Lower `AGENT_FANOUT_CONCURRENCY` (e.g. `AGENT_FANOUT_CONCURRENCY=10 python server.py`). The backend logs the success/total ratio after each run so you can see how many calls were rejected.
- **URL scraping returns empty content** — Some sites block bots; the per-agent prompts include the raw URL so the model can fall back to its own world knowledge using the URL path, brand patterns, or video ID when scraping fails.
