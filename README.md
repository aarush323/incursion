<img src="assets/icon.svg" width="64" height="64" alt="">

# incursion

Created in [T3 Code](https://t3.codes).

## Local demo stack with realistic synthetic data

The fixture-mode stack can be seeded with realistic synthetic people, evidence,
roles, applications, manager notes, feedback and public cards. Seeding goes
through the real HTTP API and worker: real collection, deterministic scoring,
SD-JWT signing, reveal verification and review-queue creation. Nothing is
inserted as a canned analysis or verdict.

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
