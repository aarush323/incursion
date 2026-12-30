<p align="center">
  <img src="assets/icon.svg" width="72" height="72" alt="Fieldmark icon">
</p>

<p align="center">
  <img src="assets/banner.png" width="100%" alt="Fieldmark — Verified proof of work">
</p>

<p align="center">
  <a href="docs/rp4-architecture.md">Architecture</a> ·
  <a href="docs/05-product.md">Product</a> ·
  <a href="docs/04-trust.md">Trust model</a> ·
  <a href="docs/06-release.md">Release status</a>
</p>

---

## Why Fieldmark

Hiring teams struggle to tell genuine engineering ability from padded résumés and
manufactured activity, while candidates have to hand over personal data with no
control over who sees it.

Fieldmark solves both sides:

- **For candidates** — connect real work (GitHub, GitLab, Codeforces, AtCoder,
  Hugging Face, PyPI, and replayable Rings sessions), review the evidence
  Fieldmark extracts, and share a **blind, signed skill card** without revealing
  identity.
- **For employers** — rank applicants on anchored, deterministic skill evidence,
  work a review queue for ambiguous cases, and request identity disclosure only
  through a candidate-approved, recipient-bound grant.
- **For anyone verifying** — open a public `/verify/<handle>` link and check the
  card's issuer signature, evidence limits and disclosed fields in seconds.

Every score is computed by a deterministic scoring engine. Every card is a real
[OWF SD-JWT](docs/04-trust.md) signed by an Ed25519 issuer key and bound to an EC
P-256 holder key. AI is used only in clearly disclosed, allowlisted stages and
can never make a hiring decision.

## Highlights

- **Consent-gated collection** — scoped, expiring authorizations for each source;
  no provider read happens before approval, and withdrawal revokes access
  synchronously.
- **Evidence with integrity checks** — event graphs, deduplication, platform
  attribution and findings for padded, scripted and copied work. Findings are
  routed to human review, never auto-concluded.
- **Deterministic skill matching** — versioned role rubrics, per-skill alignment,
  coverage bounds and cutoff states; partial evidence stays partial.
- **Tamper-evident credentials** — selective-disclosure JWTs with Ed25519 issuer
  signatures, holder binding, expiry, revocation and recipient-bound reveals.
- **Bilingual reports** — grounded English and Hindi summaries with citations and
  limitations, plus accessible PDF export.
- **Employer workspace** — pipeline decisions with reversible history, private
  notes, candidate-visible feedback, cohort analytics with small-cohort
  suppression, and a read-only assistant.
- **Reviewer queue** — independent adjudication of conflicting evidence with a
  recorded decision trail.
- **Default-on AI where it helps** — Jev (`typesafe/jev-1.13`) for bounded
  evidence-to-skill relevance, JD priority and triage routing; a configurable
  OpenRouter reasoning model for grounded summaries and investigation notes.
  Both are skipped explicitly when `OPENROUTER_API_KEY` is unconfigured.
- **Deterministic evaluation harness** — seeded synthetic profiles, frozen rule
  versions and reproducible coverage/accuracy/review metrics.

## Architecture

Fieldmark is a **modular monolith**: one FastAPI application owns every domain
rule, one Next.js app owns every screen, and PostgreSQL owns all durable state.
There is no separate queue, vector store or graph database — a single in-process
worker drains durable jobs and leases from Postgres.

### System overview

```mermaid
flowchart TB
  WEB["Next.js 16 web app<br/>candidate · employer · reviewer · public verify"]

  subgraph API["FastAPI monolith · all routes under /v1"]
    AUTH["Auth, RBAC & consent"]
    COL["Collection & source adapters"]
    TRUST["Trust · SD-JWT issue, reveal & verify"]
    EMPL["Employer & candidate services"]
    PIPE["LangGraph evidence pipeline"]
    SCORE["Deterministic scoring"]
  end

  WORKER["In-process worker<br/>durable Postgres jobs & leases"]
  DB[("PostgreSQL 18<br/>RLS on private evidence")]
  KEYS["Issuer keys<br/>key file or issuer_keys table"]
  SOURCES["Authorized sources<br/>GitHub · GitLab · Codeforces · AtCoder<br/>Hugging Face · PyPI"]
  RINGS["Synthetic Rings replay"]
  AI["Jev + OpenRouter<br/>closed allowlists only"]

  WEB -->|"/v1 proxy"| AUTH
  AUTH --> COL
  AUTH --> TRUST
  AUTH --> EMPL
  COL --> SOURCES
  COL --> RINGS
  COL -->|"immutable observations"| DB
  COL -->|"enqueue collection"| WORKER
  WORKER --> PIPE
  PIPE -->|"relevance · priority · triage"| AI
  AI -->|"validated facts & summaries"| PIPE
  PIPE --> SCORE
  SCORE --> DB
  PIPE --> DB
  TRUST --> KEYS
  TRUST --> DB
  EMPL --> DB
```

### Credential and disclosure lifecycle

```mermaid
sequenceDiagram
  actor C as Candidate
  participant F as Fieldmark API
  actor V as Public verifier
  actor E as Employer

  C->>F: Approve sources & scope
  F-->>C: Evidence preview + deterministic result
  Note over F: Validation → optional human review → scoring
  C->>F: Share blind card
  F-->>V: Signed SD-JWT card at /verify/{handle}
  Note over V: Checks issuer signature, status, limits & fields
  E->>F: View blind card & request identity
  F-->>C: Consent request (name / college)
  C->>F: Approve recipient-bound grant
  F-->>E: Holder-bound presentation with released fields only
```

### Module map

| Module | Owns | Key files |
| --- | --- | --- |
| **Platform** | Auth, workspaces, RBAC, API bootstrap | `app/main.py`, `app/identity.py`, `app/db.py` |
| **Collection** | Consent scopes, provider adapters, Rings replay, review endpoints | `app/collection/` |
| **Inference** | Jev relevance/priority/triage, OpenRouter summaries and briefs | `app/inference/` |
| **Analysis & scoring** | Deterministic validation, evidence graph, versioned rubrics, arithmetic | `app/validation/`, `app/scoring/` |
| **Trust** | Issuer keys, SD-JWT issuance, holder binding, recipient-bound reveals | `app/trust/` |
| **Passports** | Candidate workspace, sharing, disclosure preview, access grants | `app/passports.py` |
| **Employer** | Roles, invitations, pipeline stages, notes, feedback, analytics | `app/employer.py` |
| **Evaluation** | Seeded synthetic profiles, metrics, reproducible harness | `app/evaluation/` |
| **Web** | Candidate, employer, reviewer and public verification surfaces | `apps/web/` |

### Architectural guarantees

- **Server authoritative** — every read and mutation is authenticated and
  authorized by the API; browser state is limited to interactions and unsaved
  edits.
- **Consent before collection** — no provider is read without an explicit,
  scoped, expiring consent, and withdrawal revokes access before data is purged.
- **Deterministic core, bounded AI** — scoring, verdicts, cryptography and
  hiring decisions never depend on a model. Jev and OpenRouter receive only
  closed, allowlisted facts; invalid output is rejected and provider failures
  surface as explicit `unresolved` or `disabled` states.
- **Versioned, immutable stages** — evidence, analyses, role rubrics and cards
  flow as immutable revisions; changes create new versions rather than mutating
  history.
- **Cryptography stays server-owned** — cards are OWF SD-JWTs with Ed25519 issuer
  signatures and EC P-256 holder binding; identity fields are released only
  through candidate-approved, audience-bound grants.
- **One data store** — PostgreSQL 18 holds jobs, records, grants and private
  evidence (row-level security on `observations` and `batches`), keeping
  deployment and recovery simple.

For the full design, see [docs/rp4-architecture.md](docs/rp4-architecture.md) and
the module contracts under [`docs/`](docs/).

## Technology stack

| Layer | Tools |
| --- | --- |
| **Frontend** | Next.js 16 (App Router), React 19, TypeScript, CSS Modules, Lucide |
| **Backend** | FastAPI, Python 3.12, SQLAlchemy (async), Pydantic, LangGraph |
| **Data** | PostgreSQL 18, row-level security on private evidence tables |
| **Intelligence** | Jev decision engine + configurable OpenRouter reasoning model |
| **Trust** | OWF SD-JWT, Ed25519 issuer signatures, EC P-256 holder binding |
| **Infra** | Docker Compose, pnpm, uv, pytest, Playwright |

## Quick start — local demo stack

The fixture-mode stack can be seeded with realistic synthetic people, evidence,
roles, applications, manager notes, feedback and public cards. Seeding goes
through the real HTTP API and worker: real collection, deterministic scoring,
SD-JWT signing, reveal verification and review-queue creation. Nothing is
inserted as a canned analysis or verdict.

### Prerequisites

- Docker with Compose
- Python 3.12 and `uv` (or the checked-in `apps/api/.venv`)
- Node.js 20+ and `pnpm`

### 1. Start the stack

From the repository root:

```sh
docker compose up -d --wait db

# API (fixture mode, port 8047)
cd apps/api
.venv/bin/uvicorn app.main:app --host 127.0.0.1 --port 8047 --no-access-log

# Web (port 3000), in another terminal
cd apps/web
pnpm dev
```

`python -m app.bootstrap` is only needed on a fresh `.local/` directory; it
creates the database schema and the original four local accounts in
`.local/access.txt`.

### 2. Seed the demo data

With the API and its worker running (the worker starts with the API):

```sh
# from the repository root
apps/api/.venv/bin/python scripts/seed_demo.py

# or, with uv from apps/api
cd apps/api && uv run python ../../scripts/seed_demo.py
```

The script uses `http://127.0.0.1:8047` by default. Override with
`--api http://127.0.0.1:<port>` (and `--origin` if `FIELD_ORIGIN` differs from
`http://127.0.0.1:3000`). It refuses to run unless `/v1/health` reports fixture
(`synthetic`) mode.

The script is safe to re-run: it logs in to each demo account, checks what
already exists, and only creates missing roles, evidence collections,
applications, cards, reveals, decisions, notes and feedback. Progress and local
demo wallet material for seeded cards live in `.local/seed-demo.json` (mode
600, gitignored). New credentials are written once to
`.local/demo-accounts.txt` (mode 600, gitignored). Existing accounts and the
existing "AI engineer" application are left untouched.

### 3. Sign in

Existing accounts (credentials in `.local/access.txt`):

| Email | Role | Organisation |
| --- | --- | --- |
| `manager@fieldmark.example` | Manager | Summit Systems |
| `manager2@fieldmark.example` | Manager | Orbit Works |
| `candidate@fieldmark.example` | Candidate | Personal workspace (existing AI engineer application) |
| `reviewer@fieldmark.example` | Reviewer | Review desk |

New accounts created by the seeder (credentials in `.local/demo-accounts.txt`):

| Email | Role | Person / Organisation |
| --- | --- | --- |
| `manager3@fieldmark.example` | Manager | Meridian Labs |
| `ananya.sharma@fieldmark.example` | Candidate | Ananya Sharma, IIT Bombay |
| `rohan.mehta@fieldmark.example` | Candidate | Rohan Mehta, BITS Pilani |
| `meera.pillai@fieldmark.example` | Candidate | Meera Pillai, VIT Vellore |
| `aditya.rao@fieldmark.example` | Candidate | Aditya Rao, NIT Surathkal |
| `ishita.banerjee@fieldmark.example` | Candidate | Ishita Banerjee, Jadavpur University |
| `priya.nair@fieldmark.example` | Candidate | Priya Nair, NIT Trichy |
| `kabir.verma@fieldmark.example` | Candidate | Kabir Verma, Delhi Technological University |
| `tara.joshi@fieldmark.example` | Candidate | Tara Joshi, IIT Delhi |
| `sneha.kulkarni@fieldmark.example` | Candidate | Sneha Kulkarni, COEP Technological University |
| `arjun.iyer@fieldmark.example` | Candidate | Arjun Iyer, IIIT Hyderabad |

All demo emails use the reserved `.example` domain; names and colleges are
synthetic personas, not real individuals.

### What is seeded

- **7 new roles** (plus the existing "AI engineer"):
  - Summit Systems: Senior Backend Engineer, Payments; Platform Engineer,
    Release Infrastructure; Full-Stack Product Engineer.
  - Orbit Works: Machine Learning Engineer, Search Ranking; Data Platform
    Engineer.
  - Meridian Labs: Software Engineer, Developer Tools; Junior Software
    Engineer (Graduate).
- **11 synthetic evidence collections** across the ten candidates using the
  fixture sources (`rings` with `summit`/`terrace`/`ridge`, `github`,
  `codeforces`, `huggingface`). Results are real worker analyses: 9 `clear`,
  1 `flagged` (Sneha, `ridge`) and 1 `review` (Arjun, `terrace`).
- **23 new applications** (invitations accepted by candidates). 21 have a
  signed shared card; 2 remain in `draft` with no card shared yet (Arjun →
  Platform Engineer, Kabir → Junior Software Engineer).
- **21 employer cards** with identity fields (name, college) encrypted as
  selective disclosures, plus **5 public blind cards** with no identity fields.
  Public verification links are printed by the seeder and stored under
  `public_cards` in `.local/seed-demo.json` (path `/verify/<handle>`).
- **4 pre-approved identity disclosures** so managers can test disclosed
  identity immediately: Ananya → Summit Payments (name + college), Aditya →
  Summit Payments (college only, credential check), Priya → Orbit ML (name +
  college), Meera → Meridian Developer Tools (name only). No request is left
  pending.
- **13 manager decisions** across submitted/approved/waitlisted/rejected stages,
  21 private notes and 8 feedback messages (one marked read in Ananya's inbox).
- **2 open reviews** in the reviewer queue: Sneha's flagged `ridge` analysis
  and Arjun's `review` `terrace` analysis.
- **Cohorts ready to explore**:
  - Summit Payments and Meridian Developer Tools each have 5 applications with
    both search and cohort consent, so Cohort Analytics shows real aggregates.
  - The read-only assistant works on those roles with questions such as
    `List all candidates.` or `Sort by coverage.`. Narrow filters are suppressed
    by the product's small-cohort rule (e.g. a filter matching only 3 of 5
    leaves a remainder below 5).

Scores are computed by the real scoring engine. For example, candidates with
Rings recovery + GitHub + Codeforces evidence reach full coverage (91.7 on
Payments, 100 on the Graduate role), while missing skills produce ranges such
as `76.7–91.7` with cutoff state `incomplete`.

### Demo limits

- Fixture-mode only. With no `OPENROUTER_API_KEY`, relevance decisions and
  evidence briefs are explicitly `disabled`; cards carry no model summary.
- Seeded employer cards are bound to holder keys held by the seeder, not by
  the browser wallet. This lets managers view cards, request disclosures and
  work the pipeline, and the pre-approved disclosures above work in the UI.
  A candidate's browser cannot approve a *new* identity request on a seeded
  card; create a fresh card from the browser wallet (or re-run the seeder) to
  exercise that holder flow end to end.
- Approved identity disclosures expire within 24 hours and cards expire after
  45–90 days. Re-running the seeder refreshes expired demo content.
- Collection scopes expire after 365 days. Reviewer adjudication is real
  product behaviour; resolving a review retires the old analysis/card, so
  re-run the seeder if you want fresh demo state afterwards.

## Deployment

The repository ships a root [`Dockerfile`](Dockerfile) for API deployment (for
example on Render) and `compose.production.yaml` for a self-contained local
production-style stack. Configuration is environment-driven — copy
`.env.example` and set database credentials, `FIELD_SECRET`, `FIELD_ORIGIN` and,
optionally, `OPENROUTER_API_KEY` / `OPENROUTER_MODEL`.

```sh
docker compose --env-file .local/stack.env -f compose.production.yaml up --build --wait
# http://127.0.0.1:3047/login
```

## Live connectors

Checked on 2026-12-29 (see [docs/06-release.md](docs/06-release.md)):

| Connector | Status |
| --- | --- |
| GitHub, GitLab, Codeforces, AtCoder, Hugging Face, PyPI | Verified live (public data) |
| Kaggle | Blocked — requires a configured token |
| Rings | Synthetic replay until the sponsor export format is available |

## Testing

```sh
# API unit and integration tests
cd apps/api && .venv/bin/pytest

# Web type check
cd apps/web && pnpm check
```

The release acceptance journeys and evaluation harness are documented in
[docs/06-release.md](docs/06-release.md) and `apps/api/app/evaluation/`.

## Project structure

```
apps/
  api/                 FastAPI monolith, worker, connectors, scoring, trust
    app/
      collection/      Source adapters and consent scopes
      inference/       Jev decisions and OpenRouter reasoning
      scoring/         Rubrics, deterministic matching, evaluation
      trust/           SD-JWT issuance, holder binding, verification
      evaluation/      Synthetic profile generator and metrics harness
  web/                 Next.js app (candidate, employer, reviewer, verify)
scripts/
  seed_demo.py         Idempotent synthetic demo seeder
  journey.py           End-to-end browser journey runner
  verify_live_connectors.py
docs/                  Architecture, product, trust, scoring and release contracts
assets/                Icon and visual assets
```

## Documentation

- [Architecture](docs/rp4-architecture.md) — design, boundaries and invariants
- [Platform & RBAC](docs/00-platform.md) — auth, ownership, API conventions
- [Collection & connectors](docs/01-collection.md) — sources, consent, gaps
- [Evidence analysis](docs/02-analysis.md) — validation, findings, review
- [Scoring](docs/03-scoring.md) — anchored rubric and arithmetic
- [Trust & wallet](docs/04-trust.md) — SD-JWT profile, selective disclosure
- [Product](docs/05-product.md) — screens, journeys, visual language
- [Assistant & match map](docs/05b-assistant.md) — search and inference rules
- [Evaluation & release](docs/06-release.md) — connector status, acceptance, harness

## Principles

- Consent and scoped authorization before every provider read.
- Deterministic scoring and human decisions — models never decide hiring outcomes.
- Real cryptography and real product behaviour — no mock verdicts or fabricated
  results.
- Strict allowlists for inference: no raw user text, identity data, private
  notes or credentials reach a model.
- Synthetic inputs in competition mode; the same code paths run for every mode.

---

<p align="center"><sub>Built for the Incursion 2027 — Track 1: Rogue Protocol hackathon.</sub></p>
