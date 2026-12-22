# AI Risk Sentinel

**Explainable, cost-sensitive merchant fraud and risk intelligence platform**

A full-stack fraud/risk analytics system that ingests transaction data, runs a real
(non-hardcoded) detection pipeline — rules, supervised ML, and anomaly detection —
and surfaces fraud spikes, coordinated fraud rings, financial exposure, and
honest held-out model metrics through an interactive dashboard.

> Design principle: **ML detects → rules constrain → GenAI explains → policy engine
> recommends → humans approve high-impact actions.** The LLM is a read-only
> investigator; it never decides whether a transaction is blocked.

---

## Demo Video 
https://drive.google.com/file/d/1vUlTxWlTkkxW5VUgytEgurowvfopNKoQ/view?usp=sharing

# Live 
https://ai-risk-manager-1-i6zc.onrender.com/

## Table of contents

- [Problem & Solution](#problem--solution)
- [Architecture](#architecture)
- [Tech stack](#tech-stack)
- [Methodology](#methodology)
- [Security model](#security-model)
- [Quick start](#quick-start)
- [Running locally without Docker](#running-locally-without-docker)
- [Environment variables](#environment-variables)
- [API overview](#api-overview)
- [Testing](#testing)
- [Known limitations](#known-limitations)
- [Future improvements](#future-improvements)

---

## Problem & Solution

Merchant fraud teams need more than a binary "fraud/not fraud" classifier — they
need to know *why* a transaction is risky, whether a spike is coordinated or
noise, what it will cost the business either way, and who is accountable for
the resulting action. AI Risk Sentinel treats each of those as a first-class,
independently verifiable component instead of hiding them behind a single
opaque model score.

Concretely, the platform:

1. Ingests transaction data (CSV/JSON or built-in synthetic generator).
2. Automatically infers the schema and profiles data quality.
3. Engineers features **without leaking the future into the past** (see
   [Methodology](#methodology)).
4. Scores every transaction 0–100 using a blend of a supervised model,
   anomaly detection, and transparent rules.
5. Detects statistically significant fraud-rate spikes against a rolling
   baseline (two-proportion z-test).
6. Finds coordinated fraud rings via entity-graph connected-components.
7. Calculates financial exposure and cost-sensitive threshold trade-offs.
8. Lets an LLM *investigate and explain* results — through a fixed set of
   read-only tools — but never lets it decide an enforcement action.
9. Routes high-impact actions through a deterministic policy engine that
   requires human approval before execution.
10. Logs every pipeline stage and human decision to an immutable audit trail.

---

## Architecture

```
+-------------+      +------------------------------------------------+      +-------------+
|   React SPA |<---->|                FastAPI Backend                  |<---->|  PostgreSQL |
| (Dashboard) | HTTP |                                                  |  ORM |  / SQLite   |
+-------------+      |  +--------------------------------------------+  |      +-------------+
                      |  |           Analysis Pipeline                |  |
                      |  |                                             |  |
                      |  | Upload -> Schema Inference -> Data Quality |  |
                      |  |        -> Feature Engineering              |  |
                      |  |        -> Rule Engine (transparent)        |  |
                      |  |        -> ML Detection (LogReg + IsoForest)|  |
                      |  |        -> Risk Score Engine (0-100)        |  |
                      |  |        -> Spike Detector (z-test)          |  |
                      |  |        -> Entity Graph / Clustering        |  |
                      |  |        -> Exposure & Threshold Analysis    |  |
                      |  |        -> Policy Engine (deterministic)    |  |
                      |  |        -> Audit Logger (immutable)         |  |
                      |  +--------------------------------------------+  |
                      |                                                  |
                      |  AI Risk Investigator (optional, OpenRouter API)  |
                      |  -- read-only tools only, cannot enforce actions  |
                      +---------------------------------------------------+
```

### Backend module map

```
backend/app/
|-- core/
|   |-- synthetic_data.py       # Demo data generator (10 fraud scenarios)
|   |-- schema_inference.py     # Column -> canonical field mapping
|   |-- data_quality.py         # Validation report + cleaning
|   |-- feature_engineering.py  # Leakage-safe feature pipeline
|   |-- rule_engine.py          # Transparent deterministic rules
|   |-- risk_score_engine.py    # 0-100 blended risk score + bands
|   |-- spike_detector.py       # Statistical spike detection
|   |-- entity_graph.py         # Fraud ring clustering (NetworkX)
|   |-- exposure_engine.py      # Financial exposure + threshold sweep
|   |-- policy_engine.py        # Deterministic bounded-action policy
|   |-- audit.py                # Immutable audit logging
|   `-- pipeline.py             # Orchestrates the full analysis run
|-- ml/
|   |-- detection_engine.py     # Supervised (LogReg) + IsolationForest
|   `-- investigator.py         # LLM tool-calling investigator
|-- api/                        # FastAPI route modules
`-- db/                         # SQLAlchemy models + session
```

---

## Tech stack

**Backend:** Python, FastAPI, SQLAlchemy, Pydantic, pandas, NumPy, scikit-learn,
SciPy, NetworkX, pytest.

**Frontend:** React 19, TypeScript, React Router, Tailwind CSS, Recharts,
lucide-react, Vite.

**AI:** OpenRouter (OpenAI-compatible chat completions + tool/function
calling, model-agnostic gateway), restricted to read-only analytical tools
(see [Security model](#security-model)).

**Infra:** Docker + docker-compose, SQLite (zero-config default) or
PostgreSQL (production).

---

## Methodology

### Risk scoring

Every transaction receives a 0-100 risk score combining, **when available**:

| Signal | Weight | Source |
|---|---|---|
| Calibrated fraud probability | 50% | Logistic regression (supervised mode only) |
| Anomaly score | 20% | Isolation Forest |
| Rule score | 30% | 10 transparent deterministic rules |

If a signal is unavailable (e.g. no ground-truth labels -> no fraud
probability), weights are **renormalized over the remaining signals** rather
than treating the missing signal as zero -- this avoids silently penalizing
datasets that lack labels.

Bands: `LOW` (0-29) -> Allow; `MEDIUM` (30-59) -> Allow + Monitor/Step-up;
`HIGH` (60-79) -> Manual Review; `CRITICAL` (80-100) -> Temporary Hold/Block
(subject to policy + human approval).

### Avoiding leakage: two real bugs this project caught

During development, two genuine correctness bugs were found and fixed, and
both now have regression tests locking in the fix:

1. **Schema inference greediness.** A low-quality fuzzy name match (e.g.
   `merchant_id` ~ `client_ip`) could claim a column before an exact-alias
   or value-pattern match for the *correct* field got a chance. Fixed with a
   three-pass matching order: exact alias -> value pattern (e.g. IP shape)
   -> fuzzy name, each pass only considering columns not yet claimed.
   (`test_schema_ip_pattern_not_stolen_by_fuzzy_match`)

2. **Temporal/target leakage in entity features.** `feat_device_fraud_rate`
   and `feat_accounts_per_device` were originally computed as whole-dataset
   aggregates (`.transform("mean")` / `.transform("nunique")`), which means
   a transaction's feature value could be informed by transactions that
   happen *after* it -- including, for the fraud-rate feature, its own label
   leaking back into itself. This produced a suspicious 100% precision /
   100% recall held-out result. Both features were rewritten as **strictly
   historical, expanding-window** calculations (only transactions *before*
   the current row, by chronological order, are counted). After the fix,
   held-out precision/recall dropped to realistic, non-perfect values.
   (`test_entity_fraud_rate_is_historical_only_not_whole_dataset`,
   `test_ml_metrics_are_not_suspiciously_perfect`)

### Fraud spike detection

Compares a recent window (default: last 24h) against a rolling baseline
(default: preceding 7 days) using a **two-proportion z-test**. A spike is
only reported if the increase is both directionally up and statistically
significant (confidence >= 80%). Every number in the resulting narrative --
baseline rate, current rate, percentage increase, dominant signals, exposure
-- is computed directly from the data at request time; nothing is templated.

### Entity clustering

Builds a graph connecting `customer_id` nodes to `device_id` / `ip_address` /
`card_id` nodes via shared transactions, then extracts connected components.
A component is only surfaced as a fraud cluster if it has **both** a minimum
size (>=3 customer accounts) **and** an elevated suspicious-transaction rate
(>=25%) -- this avoids flagging benign incidental sharing (e.g. a shared
household device) as coordinated fraud.

### Model evaluation

Chronological 60/20/20 train/validation/test split -- never randomly
shuffled, to avoid using future transactions to predict the past. If a
dataset has no usable fraud labels (or the training split ends up
single-class), the system explicitly falls back to unsupervised mode and
states: *"Ground-truth fraud labels are unavailable. Supervised performance
metrics cannot be calculated."* Precision/recall/F1 are never fabricated.

### Cost-sensitive evaluation

Reports business-relevant numbers, not just accuracy: false-positive cost
(lost margin + customer-impact cost on wrongly blocked legitimate
transactions), review cost per flagged case, missed exposure (fraud that
slipped through), and net benefit. All business assumptions (margin %,
customer impact cost, review cost) are configurable and always displayed
alongside the numbers they produced.

---

## Security model

- The LLM investigator only has access to **read-only, structured tools**
  (`get_risk_summary`, `get_transaction_details`, `get_cluster_details`,
  `get_spike_details`, `get_model_metrics`, `get_exposure_summary`,
  `get_top_risk_entities`) -- it cannot query the database arbitrarily and
  cannot trigger any action.
- **The policy engine is fully deterministic Python code.** The LLM never
  decides whether to block, hold, or allow a transaction.
- High-impact actions (`TEMPORARY_HOLD`, `BLOCK`) always require human
  approval before being recorded as executed.
- Raw payment card numbers are never stored; only tokenized `card_id`
  identifiers are used throughout.
- Every state-changing event (upload, analysis run, policy decision, human
  approval/rejection/override) is written to an **append-only** audit log --
  application code never issues UPDATE/DELETE against audit rows.
- Duplicate event/webhook submissions are detected and safely ignored (see
  `ProcessedEvent` model and `test_duplicate_event_ignored_safely`).

---

## Quick start

### With Docker (recommended)

```bash
git clone <this-repo>
cd ai-risk-sentinel
docker-compose up --build
```

- Frontend: http://localhost:5173
- Backend API: http://localhost:8000
- API docs (Swagger): http://localhost:8000/docs

The repository also includes a root [`Dockerfile`](Dockerfile) for platforms
that expect the Docker build context and Dockerfile at the repository root.
The Docker image runs only the FastAPI backend; use `docker-compose.yml` to
run the backend together with PostgreSQL and the frontend.

The first time you open the frontend, go to **Upload / Generate** and click
**"Generate & Analyze Demo Data"** -- this runs the entire pipeline end-to-end
on synthetic data with injected fraud rings and a concentrated recent burst,
so the Dashboard, Spikes, and Clusters pages all have real data to show
immediately.

To enable the AI Risk Investigator, set `OPENROUTER_API_KEY` in your shell
before running `docker-compose up`, or add it to a `.env` file at the repo
root (docker-compose reads it automatically). Get a key at
https://openrouter.ai/keys. Without a key, the Investigator page still works
but returns an honest "unavailable" message instead of answers.

### Postgres note

`docker-compose.yml` wires the backend to a Postgres 16 container by
default. The core pipeline itself was developed and extensively tested
against SQLite (the zero-config default); the Postgres path is standard
SQLAlchemy/psycopg2 and structurally verified (driver installs, dialect
resolves) but has not been run end-to-end against a live Postgres instance
in this development environment. If you hit any Postgres-specific issue,
switching `DATABASE_URL` back to `sqlite:///./risk_sentinel.db` is a safe
fallback for local evaluation.

---

## Running locally without Docker

**Backend:**

```bash
cd backend

# IMPORTANT: create the venv with an EXPLICIT Python 3.10, 3.11, or 3.12
# binary - not a bare `python3`. See below for why this matters.
python3.12 -m venv venv     # or python3.11 / python3.10
source venv/bin/activate    # Windows: venv\Scripts\activate

# Confirm the venv is actually using the Python you asked for:
python --version            # should print 3.10.x, 3.11.x, or 3.12.x

python -m pip install --upgrade pip setuptools wheel
python -m pip install -r requirements.txt
cp .env.example .env        # edit if needed; defaults work with SQLite
uvicorn app.main:app --reload --port 8000

python -m uvicorn app.main:app --reload --port 8000

```

> **Requires Python 3.10, 3.11, or 3.12.** Python 3.9 and Python 3.13+/3.14
> are deliberately excluded — see why below.
>
> **Why this project targets 3.10-3.12 specifically:** the scientific Python
> ecosystem (numpy/scipy/scikit-learn) has no single compatible version
> combination with prebuilt wheels covering both very old (3.9) and very new
> (3.13+) Python simultaneously — a numpy new enough to support 3.14 is too
> new to support 3.9, and vice versa. Rather than risk `pip` silently falling
> back to compiling numpy/scipy from source (which fails without a Fortran
> compiler — the telltale error is `Unknown compiler(s): gfortran...`, or a
> numpy C++ build error), this project targets the stable middle ground
> (3.10-3.12) where every dependency has mature prebuilt wheels everywhere.
>
> **macOS-specific gotcha:** if you have multiple Pythons installed
> (Homebrew, Xcode Command Line Tools, python.org installers, pyenv, etc.),
> a bare `python3 -m venv venv` can silently pick up whichever one happens
> to be first on your `PATH` - which could be a very old system Python (3.9)
> or a brand-new Homebrew Python (3.14), neither of which this project
> targets. Always create the venv with an explicit version as shown above.
> List what's actually installed with:
> ```bash
> ls /usr/bin/python3* /opt/homebrew/bin/python3* /usr/local/bin/python3* 2>/dev/null
> ```
> and use whichever explicit `python3.1x` binary is 3.10, 3.11, or 3.12. If
> none are installed, get one with `brew install python@3.12` (macOS) or
> from python.org, then recreate the venv with that exact binary.
>
> After activating, always confirm before installing anything:
> ```bash
> which python        # must point inside backend/venv/bin/
> which pip            # must point inside backend/venv/bin/
> python --version     # must be 3.10.x, 3.11.x, or 3.12.x
> ```
> If any of these look wrong, delete the venv (`rm -rf venv`) and recreate
> it with an explicit `python3.1x` binary before installing anything.

**Frontend** (separate terminal):

```bash
cd frontend
npm install
npm run dev
```

Open http://localhost:5173. The frontend defaults to talking to
`http://localhost:8000`; override with `VITE_API_BASE` if your backend runs
elsewhere.

---

## Environment variables

**Backend** (`backend/.env`, see `.env.example`):

| Variable | Default | Purpose |
|---|---|---|
| `DATABASE_URL` | `sqlite:///./risk_sentinel.db` | SQLAlchemy connection string |
| `OPENROUTER_API_KEY` | _(unset)_ | Enables the AI Risk Investigator (get one at https://openrouter.ai/keys) |
| `OPENROUTER_MODEL` | `anthropic/claude-sonnet-4.5` | Which OpenRouter-hosted model to use for the investigator |

**Frontend** (`frontend/.env`, optional):

| Variable | Default | Purpose |
|---|---|---|
| `VITE_API_BASE` | `http://localhost:8000` | Backend API base URL |

---

## API overview

Full interactive docs at `/docs` once the backend is running. Key routes:

```
POST /api/datasets/generate          Generate synthetic demo data
POST /api/datasets/upload            Upload CSV/JSON transaction data
GET  /api/datasets/{id}              Dataset status/metadata
GET  /api/datasets/{id}/quality      Data quality report
GET  /api/datasets/{id}/exposure     Financial exposure summary
POST /api/datasets/{id}/analyze      Run the full analysis pipeline

GET  /api/transactions               List/filter/search transactions
GET  /api/transactions/{id}          Full explanation + policy + audit trail

GET  /api/spikes                     Detected fraud spikes
GET  /api/clusters                   Detected coordinated fraud clusters
GET  /api/clusters/{id}              Cluster detail + member transactions

GET  /api/model/metrics              Held-out test set metrics
GET  /api/model/thresholds           Cost-sensitive threshold sweep

GET  /api/review/cases               Human review queue
POST /api/review/cases/{id}/approve
POST /api/review/cases/{id}/reject
POST /api/review/cases/{id}/override

POST /api/investigator/query         Ask the AI Risk Investigator
GET  /api/audit                      Immutable audit trail
```

---

## Testing

```bash
cd backend
pytest tests/ -v
```

50 tests covering: synthetic data generation, schema inference (including a
regression test for the greedy-matching bug), data quality detection,
feature engineering (including a regression test for the temporal-leakage
bug), rule engine correlation with ground truth, ML chronological splitting,
unsupervised fallback, risk scoring bounds, spike detection, entity
clustering (including a test that incidental sharing is *not* flagged),
exposure/threshold math, the full policy engine decision cascade, and a
full API integration suite (upload, analyze, review workflow, duplicate
event handling, audit trail, investigator degradation without an API key).

```bash
cd frontend
npx tsc -b --noEmit   # type-check
npm run build         # production build
```

---

## Known limitations

- **Postgres path is structurally verified but not end-to-end tested** in
  this development environment (no local Postgres server was available to
  run against); SQLite is the thoroughly-tested default.
- **Supervised mode requires enough early-chronological fraud examples.**
  With small or heavily front-loaded-fraud-free datasets, the training split
  can end up single-class, triggering the (correct, honest) unsupervised
  fallback rather than a supervised model.
- **The AI Investigator requires an OpenRouter API key** and network access;
  without it, that one feature is unavailable (by design, not silently
  broken) while everything else keeps working.
- **The frontend covers the core spec journey** (dashboard, upload/generate,
  transactions + detail, spikes, clusters + detail, review queue,
  investigator, model evaluation, audit trail) but does not implement every
  page listed in the original spec (e.g. a dedicated dispute/chargeback
  assistant UI, data-drift monitoring UI, and PDF/CSV report export are not
  built in this version).
- **Single JS bundle** (~730KB unminified reference) -- no route-based code
  splitting yet; fine for a demo, worth addressing before a larger
  production rollout.

## Future improvements

- Add XGBoost/LightGBM as an alternative to logistic regression, with SHAP
  values for per-transaction feature attribution instead of the current
  rule-based + coefficient-magnitude reason codes.
- PDF/CSV report export (spec section 28).
- Chargeback/dispute evidence assistant UI (backend data model already
  supports `Dispute`/`EvidenceItem` if extended).
- Data drift monitoring dashboard.
- Route-based code splitting in the frontend.
- Postgres-specific integration test suite.
