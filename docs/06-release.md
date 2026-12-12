# 06 · Evaluation, delivery and release contract

Planning only. This is a future acceptance checklist, not a record of executed product tests. [AGENTS](../AGENTS.md) is binding. The orchestrator owns integration, user-visible behavior and verification. A delegated report, screenshot or isolated unit suite is not release evidence by itself.

## Environments and proof of completion

| Environment | Inputs | Allowed network | Required result |
| --- | --- | --- | --- |
| Offline CI | Generated documents, source-shaped synthetic records, time-controlled failure inputs | Isolated application, database and browser network only | Deterministic migrations, ingestion, real scoring, signing, review, authorization and export |
| RP-4 demonstration | Synthetic identities, Rings sessions, portfolios and issuers | Isolated competition environment per event rules | Same product paths, visible synthetic origin, no live personal records or remote inference |
| Live connector verification | Authorized test accounts or explicitly selected permitted artifacts | Approved endpoints for each connector and configured services only | Actual provider call, normalized response, attributable gaps, revocation and clean logs |
| Deployment rehearsal | Separate empty infrastructure, disposable key material, controlled identities | Private test origin | Upgrade, rollback, restore, key rotation, secret separation and access control |

No production accounts, public deployment, invitations to third parties, paid inference or destructive changes to the host are part of the plan. Never record raw PII, browser cookies, authorization headers or real source payloads in evidence. Test output stays out of version control unless intentionally redacted. Do not reuse demo signing keys, domains or database in live releases. Required capability blocked by external conditions stays explicitly unfinished. Do not invent test results.

## Build dependencies and integration order

1. Establish schema and UI vocabulary, app directories, generated API client, environment validation and migration chain. Prove sign-in, isolated PG18 + pgvector + AGE capability check, session revocation, real cryptographic vectors and Hindi print rendering early. If AGE fails parity use SQL and report the deferred extension. If issuer interoperability fails, block signing rather than switching to a pretend verifier.
2. Build one thin path through all layers: author role, issue invitation, consent, process a Rings trace, derive one debugging unit, review disclosure, sign, independently verify. Require two actual browser sessions and a worker restart. This does not finish the remaining connectors.
3. Add independent adapters, failure recovery, private passport mode, review workflow, evidence paths, weight extraction, multilingual variants and provider opt-ins. Run one live connector contract per provider outside event flow. Test no-model and configured-provider behavior separately.
4. Complete employer studio, supported analytics, editable assistant plans, status checks, grant isolation, notes, self-reflection, access history, export and accessible mobile views. Validate all cross-module invariants against the integrated app.
5. Freeze rules and acceptance data before benchmark. Record outcomes, inspect failures, run privacy release gate, verify clean checkout setup and prepare an operator runbook. Any post-holdout rule change requires a fresh unseen holdout and new results version.

### Future work packages

| Owner scope | Exclusive implementation area | Inputs required | Handback |
| --- | --- | --- | --- |
| Orchestrator | Root config, shared types, migration order, API wiring, browser journeys, final UX | This index and signed-off contracts | Integrated build, checked results, blocker list |
| Identity and tenancy | platform, workspace access | Principal and policy matrix | Database and browser isolation proof |
| Collection | collection and provider adapters | Scope DTOs and feature enums | Per-connector status and real integration evidence |
| Analysis | validation, graph and reviewer assignment | Observation snapshot, review grants | Idempotent versioned findings and graph parity |
| Intelligence | scoring, assistant and approved language packets | Work-unit contract, role revision and consent | Arithmetic cases, privacy results and search parity |
| Trust | trust and wallet integration | Immutable approved projection | Browser/server signature and presentation tests |
| Experience | web surfaces after client generation | Live API contract, visual tokens | All states and responsive candidate/employer journeys |
| Evaluation | evaluation generator, independent labels and benchmark | Frozen rule versions | Reproducible results with denominators |

Before parallel implementation, freeze contracts and assign distinct migration IDs. No agent edits another package's migrations, installer or shared root files unilaterally. When a dependency is incomplete, write tests against documented fixtures at the boundary only. No fake success response in the shipped app. Merge and run an integrated test before marking any vertical path complete.

## Evaluation dataset

Implement evaluation/{generate,manifest,run,metrics,report} separately from application code. CLI inputs: scenario family, seed, output directory, distribution and policy version. Never expose scenario family, generator metadata, answer key or filename to the analyst. Generate ordinary input records plus a separate evaluator-owned label file. No hidden persona-specific branch in ingestion, rules or UI. Use fully synthetic artifact and people data. Fixture mode label remains visible without naming the ground truth.

- Development set: at least one genuine trace with failure, changed revision and pass, one padded trace claiming overlapping activity, one scripted trace reusing output across separate claimed deliveries. Designated demo examples remain outside the holdout. Add partial support, review, denied sources, stale signatures and corrected follow-up cases.
- Holdout: 30 independent profiles, 10 per primary class. Use different seed and template families from development. Split by scenario family before generation. Randomize event counts, exact times, missing streams, projects, naming and source order. Keep same base trace and its derivatives in the same split. Labels follow known construction and independent reviewer rubric. Cases with genuine uncertainty retain review as an acceptable route and remain separately reported.
- Challenge suite: starter template, copied artifact with contradictory independent-origin claim, legitimate fork, credited reuse, long reading session, assistive tools, CI-driven regular activity, team project, repeated API result, sparse profile, delayed mirror, non-final verdict, ambiguous alias, changed workload, disclosure withdrawal and access removal. Include mirrored English/Hindi narratives with the same structured facts. Use an identity-permutation set and a popularity-only change.
- Freeze dataset hash, scenario configuration, policy versions, inference settings, release commit and test environment. Rerun from a clean DB and different input order. Compare facts and outcomes, never random opaque IDs. Score whether copied evidence was identified separately from the three main classes.

### Metrics

Binary objective is finding manipulated evidence in the stipulated synthetic task. Positive = padded/scripted. Negative = genuine. Predictions clear, flagged or review. A routing flag plus an open review counts as flagged at first automated output. Record post-review result separately. Unavailable, incomplete and nonterminal cases must remain in the report with reason; report automated coverage against all submitted profiles. No removal of failed runs from headline denominators.

| Metric | Definition |
| --- | --- |
| Decision coverage | (clear + flagged) / submitted |
| Review burden | routed to humans / submitted, plus cases and reviewer time |
| Selective accuracy | Correct automatic outcomes / (clear + flagged) |
| Final accuracy | Correct final outcomes / submitted, with unresolved count |
| False positive rate | Genuine flagged / genuine total, before and after review |
| Flag precision | Padded or scripted flagged / all flagged |
| Escape rate | Manipulated cleared / all manipulated |
| Verification time | From unfamiliar reviewer opening link to correctly identifying signing status, evidence limitation and disclosed fields |
| Disclosure | Approved versus actually returned field sets per audience, unauthorized extras and expired accesses |
| Retrieval | Top-3 curated relation relevance on labelled pairs versus exact aliases. Separately count invalid skill awards from similarity |
| Operation | Per-source records, observed gaps, time to first evidence, total elapsed, retry outcomes and model unavailability |

Publish counts beside every percentage. Null for no denominator. Distinguish median and p95 from human verification. Give Wilson intervals for small binary samples and state the sample size. A single first-time reviewer is an individual observation. Never claim population-level accuracy. For example, with 8 legitimate clear, 1 legitimate flagged, 1 legitimate review, 14 manipulated flagged, 2 manipulated clear and 4 manipulated review, coverage is 25/30, selective accuracy 22/25, false positive rate 1/10 and escape rate 2/20. This arithmetic example is not a measured result.

Compare to a declared elapsed-time baseline, e.g. flag above the 95th percentile of genuine development durations. Freeze its threshold before holdout. Treat missing duration as review. Separately run rule-only, rules plus typed graph, optional decision model enabled, exact tags versus embedding suggestions and behavior with models disabled. The model comparison measures relevant suggestions, missed evidence, abstention, cost and latency. Invariance requires no model-only upgrade. Human adjudication tracks analyst disagreements and conflict reasons. Do not fit a probability model on the 30 demo records.

## Acceptance journeys

Use disposable PostgreSQL under non-owner app and worker identities, real HTTP and separate authenticated browser contexts. Preserve traces only with synthetic data. Use the available native browser for orchestrator inspection and repeatable browser automation for regression. No browser route overrides to make a test pass. Inspect response bytes and accessibility tree as well as screenshots. Exercise the [ten audit cases](analysis-audit.md) with the resolution notes below.

| ID | Exercise | Pass condition |
| --- | --- | --- |
| J01 | New user without employer creates private passport, signs out and back | Real history survives, no invented organization or score |
| J02 | Manager pastes JD with duplicate skills, negation and contact information | No raw JD in inference or DB, locked weights sum to 100, view persists and invite is versioned |
| J03 | Candidate considers invitation, deselects one source and confirms | No reads before approval, deselected source never invoked, purpose and recipient visible |
| J04 | Interrupt paged read after DB commit, concurrent worker restarts | No lost fact or duplicate, other streams finish and a resume cannot replay stale scope |
| J05 | Analyze three personas and manually adjudicate a conflict | Explainable paths, scripted delivery flag, padded ambiguity, genuine recovery, no label input |
| J06 | Correct evidence while a reviewer holds old case | Old submission rejected, new case bound to new facts, prior credential status updated |
| J07 | Publish blind English/Hindi card and export both languages | Browser and server agree, QR resolves, no identity in file content, metadata or network |
| J08 | Independently alter a signed byte, import wrong issuer, simulate offline status | Invalid or unknown states cannot render active badge |
| J09 | A and B request disclosure. Grant name to A only, then withdraw with worker stopped | B sees no name, neither sees college, A loses online access immediately, no stale graph or grant after resume |
| J10 | Same applicant and JD with optional weak evidence omitted | Confirmed points and coverage never increase. No ranked 100% from one revealed skill |
| J11 | Ask for SQL and debugging, compare selected results, try unsupported and private filters | Search parity, scope checks, evidence references, refusal for restricted requests and suppression where required |
| J12 | Manager changes a decision, writes a note and explicitly sends feedback | Correct actor, undo history, candidate sees only previewed feedback, unrelated manager denied |
| J13 | Refresh, history navigation, sign out, account switch and same browser reused | No private response cache, stale disclosure, cross-tenant count or draft leak |
| J14 | Fresh verifier explains a credential without assistance | Record elapsed time and answer. Target below 60 seconds. No synthetic timing claim |
| J15 | Separate live transport for each supported provider | Authorized read actually occurred, visible data maps to response, coverage and deletion verified |
| J16 | Change issuer keys, restart worker, restore DB to isolated environment | Prior valid signature verifiable, compromised keys denied, revoked data remains inaccessible |

### Audit resolution

A1 withdrawal closes active grants synchronously before purge. A2 no runtime provider calls without purpose consent; the shared taxonomy is precomputed independently. A3 claim drafts exist in browser memory only. A4 reject running snapshots before analysis. A5 all policy and model inputs included in the immutable manifest. A6 cutoff changes version; re-sharing is explicit. A7 semantic matches alone give no points. A8 shared taxonomy persists on withdrawal; candidate relationships do not. A9 sort by confirmed lower bound and include unknowns. A10 suppression applies to group search only; manual assigned individual views remain authorized. Findings in research notes describe the prior draft.

## Quality, privacy and launch

- Browser matrix: desktop Chromium, Firefox and WebKit where available, phone width 390, tablet 768 and desktop 1440. Real keyboard navigation, visible focus, labelled forms, accessible chart table, reduced motion, 200% zoom, high contrast, slow network, English and Hindi. Check the candidate print, employer stage controls, loading, empty, unavailable and access-denied states. Record blocked engines rather than substituting another result.
- Synthetic canaries include names, transliterations, Hindi strings, contact data, institutions, tokens and secret URL parameters. Search raw responses, HTML, logs, storage, prompts, graph properties, browser history and PDFs. Identity vault and expressly approved recipient payloads are separately tested exceptions. Verify credential file and PDF integrity semantics independently.
- Test migration up on empty and prior supported schema, rollback on disposable copy, startup config errors and restore. No issuer secret in DB, images, static bundles or source. Disable debug traces. Check public service TLS, approved origins, delivery and alerting privately before live deployment. Run dependency license and known-vulnerability checks and record unresolved findings.
- Report per journey: test ID, environment, commit, tested_at UTC, actor class, result pass/fail/blocked/untested, expected, observed, sanitized evidence, limitation and next action. Report synthetic and live results separately. For each connector include access method, streams, upstream date, requested and observed window, fields and unavailable data. Manual import cannot satisfy a live adapter gate.
- Stop a release for any privacy leak, forged acceptance, wrong-tenant read, lost revocation, fabricated result, model-only hiring action, unverified mandatory flow or unreviewed critical dependency. A working demo does not certify production readiness.
