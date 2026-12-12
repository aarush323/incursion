# RP-4 · High-level design

[Organizer brief, pages 4 and 8–9](https://www.incursion.tech/ps/Incursion2027_Track1_Rogue_Protocol.pdf#page=8) · Architecture baseline for design review

## Implementation handoff

Planning status: design complete for a first implementation pass. No working app, provider verification or production certification is implied. Use these documents in order. [Engineering agreement](../AGENTS.md) governs delivery. [Platform](00-platform.md) governs authentication, ownership and API conventions. Each domain contract owns its endpoint details. [Trust](04-trust.md) and [assistant](05b-assistant.md) govern disclosure and inference even when other documents use abbreviated language. Research notes and the Excalidraw sketch are background. External dependencies and interop gates remain explicit.

| Read first | Then |
| --- | --- |
| [00 Platform, RBAC, hosting](00-platform.md) | [01 Collection and connectors](01-collection.md) |
| [02 Evidence and adjudication](02-analysis.md) | [02A GitHub](02a-github.md) |
| [03 Skill matching and scoring](03-scoring.md) | [04 Trust, wallet and exports](04-trust.md) |
| [05 Product journeys](05-product.md) | [05B Assistant and match map](05b-assistant.md) |
| [06 Verification and release](06-release.md) | [Contract examples](contracts/acceptance.json) |

## First milestone

An employer invites a candidate for a full-stack role. The candidate opts into a synthetic Rings source. The agent picks up a completed session, identifies a failed test followed by an edit and a passing rerun, and proposes a debugging claim with event references. The candidate previews and shares a blind card. A new reviewer verifies it, then sees verification fail after changing one digit. Only employer A can see the fields the candidate subsequently releases to A.

Use a single FastAPI application with Python modules, PostgreSQL with SQLModel and optional pgvector, and a Next.js TypeScript client with Tailwind. Generate client types from FastAPI OpenAPI. Use one application worker and PostgreSQL for durable collection state. See [the collection contract](01-collection.md) for LangGraph boundaries and acceptance tests. No separate queue service needed for the demo.

## System boundaries and data flow

One modular monolith. Next.js handles candidate, reviewer, employer and public verification surfaces. FastAPI authenticates each operation. A LangGraph worker processes durable jobs. A separate PostgreSQL 18 instance owns relational records, Apache AGE 1.7.0 graph projections and optional pgvector retrieval. No changes to the host database. Enable graph queries only after consent isolation and parity tests.

```mermaid
flowchart TD
  R[Role and invitation] --> C[Candidate intake and consent]
  W[Standalone passport] --> C
  C --> A[Source adapters and Rings session trigger]
  A --> D[Private immutable observation snapshot]
  D --> G[Evidence graph and deduplication]
  G --> V[Atomic claims and validation]
  V -->|uncertain| H[Human review]
  H --> V
  V --> S[Skill rubric and role coverage]
  S --> P[Candidate disclosure preview]
  P --> I[Signed blind card]
  I --> T[Public integrity verification]
  I --> E[Consenting employer view]
  E --> Q[Identity request]
  Q -->|candidate approves| B[Audience-bound presentation]
```

| Module | Owns | Output |
| --- | --- | --- |
| 01 [Collection](01-collection.md) | Intake, identity boundaries, consent, real adapters and isolated demo replay | Versioned observations and explicit gaps |
| 02 [Validation](02-analysis.md) and [GitHub](02a-github.md) | Graph, platform attribution, gaming checks, evidence deduplication and review | Work units, atomic verdicts and evidence paths |
| 03 [Scoring](03-scoring.md) | Versioned requirements, evidence depth, unknowns and explanation | Per-skill alignment, coverage and role range |
| 04 [Trust](04-trust.md) | Issuer key, immutable signed claims, status check, candidate wallet | Signed card and recipient-bound release |
| 05 Product | Invitation studio, private workspace, review inbox, blind results, verification | Accessible English and Hindi journeys |
| 06 [Evaluation](06-release.md) | Seeded holdout, benchmark, leak checks and first-time verification timer | Measured counts, failures and timings |

Each stage consumes an immutable predecessor revision. A change creates a new version. Never re-fetch a platform just to change a role. Revocation blocks access synchronously and jobs purge derived data. No employer reads from evidence tables. Live and fixture environments have distinct credentials and databases. Sponsor demo uses synthetic data only. A model outage leaves baseline collection and rule evaluation usable.

## Integration contract

Agree on one JSON fixture per boundary before building screens. Use Pydantic models with explicit field allowlists.

- RoleVersion carries role ID, version, weights summing to 100, required sources and cutoff.
- EvidenceEvent carries source, opaque event ID, session ID, UTC time, event kind, opaque task reference and typed outcome. Keep names, raw paths, clipboard text and raw code out. The fixture format is provisional until Rings documentation arrives.
- Finding carries rule version, reason code, supporting event IDs, severity, uncertainty and a plain-language alternative explanation.
- Assessment carries coverage by source, item-level integrity, disposition, skill breakdown, role version, role fit and findings. Keep the full assessment private.
- PublicCard carries a random card ID, issuer, issued time, approved claims, disposition, role snapshot if shared, summaries and limitations. No internal passport ID or raw evidence links.
- RevealGrant binds card, authenticated employer, selected fields, expiry and candidate approval. Record access without logging identity values.

### Runtime routing

All endpoints use /v1, with /api as the browser proxy prefix. Domain documents give request shapes. Route groups below are examples and do not create aliases.

| Actor | Primary operations |
| --- | --- |
| Employer | POST /roles, POST /role-versions/{id}/invitations, POST /role-versions/{id}/search, POST /applications/{alias}/reveal-requests |
| Candidate | POST /collection/scopes, POST /collection/batches, POST /analyses, POST /assessments, POST /cards/preview, POST /cards |
| Reviewer | GET /reviews, POST /reviews/{id}/claim, POST /reviews/{id}/decision |
| Verifier | GET /public/cards/{handle}, GET /public/status/{handle}, GET /public/keys |
| Assigned employer | GET /applications/{alias}/identity after selective approval |

## Agent and decision rules

1. After consent, watch a synthetic session inbox. Deduplicate by source and event ID. Recheck consent before reads and issuance. Stop on withdrawal. Purge temporary inputs when processed or cancelled.
2. Correlate events by task and time. For padding, compare elapsed time with meaningful transitions and completions. For scripting, combine interval regularity with repeated sequences across tasks. For copying, compare synthetic artifacts with known templates and inspect original changes. Treat a missing session, rebase or regular schedule alone as inconclusive.
3. If evidence conflicts, inspect the collected snapshot and request additional consent only for evidence outside scope. The LLM may draft a reviewer brief with evidence references. Require a human decision for unresolved cases and record the rationale.
4. Use the [anchored rubric](03-scoring.md). A partial role result has observed alignment, coverage and bounds. Show separate integrity findings. Human reviewers resolve conflicts without automated hiring decisions.
5. Produce a status card for each persona. Pending and flagged cards explicitly state their status and carry no positive skill endorsement. Signature validity and evidence assessment have separate indicators.
6. Use the [approved reporting contract](05b-assistant.md) for optional grounded summaries. No provider, model family or hosting location is fixed. Validate cited findings and fall back to reviewed English/Hindi templates. One multilingual model is sufficient for optional phrasing. Suppress identifying project names and rare awards from blind summaries unless approved. Only show a signature strength with supporting evidence. An allowlist can identify a distinction but cannot establish a percentile.

## Verification and privacy

- Use the Module 04 SD-JWT profile with Ed25519 support. Test issuer and browser interoperability first. Verify the original signed bytes and disclosure digests against a configured issuer key. Render only verified claims. Test a modified payload with its original signature. Avoid custom JSON reserialization or describing a custom salted hash as SD-JWT.
- Keep disclosure material in the candidate wallet. Use authenticated employer sessions and short-lived audience-bound presentations with a fresh challenge and holder binding. Validate recipient, challenge, expiry and replay on the server. A public URL never returns identity. Test employer B directly against A's endpoint. A recipient can still copy information already seen.
- Changing role weights produces a preview. Issue a new signed snapshot to publish a changed score. Keep the previous credential immutable.
- Explain that a signature authenticates the issuer and protects integrity. Identify whether input was synthetic, imported or provider-sourced. Authorship, completeness and independent skill remain uncertain.

## Build order and acceptance tests

1. **Walking demo** — one role, consent, Rings replay, one claim, blind issuance, browser verification and tamper failure. Test a denied source causes zero reads.
2. **Trust demo** — all three personas, uncertain case paused and reviewed, employer A reveal and B denial, expired and replayed presentations denied. Test that hidden fields never appear in public responses or summaries.
3. **Product demo** — add the four secondary fixture adapters, dynamic role previews, evidence timeline, signature strength, distinctions, English/Hindi reports and skill-only search. Build live connectors in Module 01 alongside offline replay. Include downloadable bilingual PDF, private passport history, employer feedback and scoped notes in product acceptance.
4. **Evaluation** — freeze rules before running 30 held-out synthetic profiles. Include benign repetitive workflows, sparse logs and copied templates. Compare against an elapsed-time-only baseline on the same fixtures. Publish counts by true class and disposition, review rate, automatic decision coverage, accuracy after review and genuine profiles wrongly flagged divided by all genuine profiles. Record fields disclosed per employer. Time an unfamiliar person from opening the link to correctly explaining validity and limits, targeting under 60 seconds. Measure crypto latency separately. No performance claims until measured.

## Product review

See [product journeys and visual direction](05-product.md), [JD weighting](03-scoring.md#job-description-to-approved-weights) and the [engineering agreement](../AGENTS.md).

## Excalidraw reconciliation · delivery requirements

Source: Untitled-2026-03-13-2222(1).svg. Later agreed decisions about skill weights, privacy and reach govern conflicts. See [analysis signals](02-analysis.md), [scoring](03-scoring.md) and [product acceptance](05-product.md).

1. Employer defines role, priorities and minimum cutoff. JD suggestions are editable before freezing the role. Invite a candidate. Authenticate, preview detected profiles, verify control, show coverage and authorize source reads independently.
2. Collect every selected stream. First phase computes evidence features, links Rings tasks, resolves objective claims and evaluates the rubric. Second phase uses bounded Jev decisions for relevance and a configurable reasoning model for ambiguous evidence and qualitative summaries. Use only approved structured facts. Any claim whose context cannot be safely represented goes to human review. A model cannot override objective evidence or make hiring decisions.
3. Show strength (MVP), verified distinctions, skill breakdown, coverage, decision reasons, limitations and multilingual report. A complete role score is higher-is-better out of 100. The sketch's inverse z-score is superseded because a z-score has no fixed 0–1 range. The suggested 0.30/0.75 risk bands remain benchmark hypotheses only. Preserve clear, uncertain and flagged routing with human adjudication.
4. Employer comparison, PDF, candidate feedback, history and notes are required. A decision does not release identity. Sharing is explicit by audience.
5. End-to-end acceptance requires real integrations outside the synthetic event environment. An unavailable source never becomes a synthetic success. Each release lists unverified connectors separately.
