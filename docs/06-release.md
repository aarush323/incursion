# 06 · Evaluation, delivery and release contract

The synthetic competition journey, local stack, default-on Jev and OpenRouter reasoning stages and deterministic evaluation harness are implemented. Live connector verification was re-run on 2026-12-29 (see `logs/live-connectors-and-inference-2026-12-29.md`) and is recorded below. Configured-key live inference was exercised on the same date: Jev relevance decision, Jev JD priority, OpenRouter decision, OpenRouter JD priority and one cited reviewer brief all returned HTTP 200 and validated; the brief needed one internal retry after a verdict validation rejection. This is a provider smoke test, not a full consent-to-summary browser evidence run. This document is the acceptance checklist and status record; it is not evidence that unlisted checks passed. [AGENTS](../AGENTS.md) is binding. The orchestrator owns integration, browser inspection, accessibility, mobile/desktop verification and the final test report. A delegated report, screenshot or isolated unit suite is not release evidence by itself. Never invent test results.

## Live connector status

Live connectors are reported separately from synthetic competition fixtures. **Verified live** means an authorized end-to-end read was demonstrated with sanitized evidence. A **blocked** connector remains unfinished. **Offline-tested** means adapter transport and normalization were exercised only with scripted responses, with no live claim. **Synthetic-only** means no live provider exists and generated replay is used. The same analysis, storage, authorization, scoring, signing, verification, report and UI code runs in both input modes; a failed connector shows an explicit gap and never substitutes synthetic data. Manual imports and fixtures cannot satisfy a live gate.

| Connector | Status | Scope and limitation |
| --- | --- | --- |
| PyPI | Verified live | Release metadata and provenance/integrity reads exercised for live packages (`pydantic`, 60-day window). Limitation: public package metadata only. |
| Hugging Face | Verified live | Repository metadata, commit history and evaluation-result reads exercised (`prajjwal1/bert-tiny`). Weights and datasets are not downloaded; self-reported metrics remain limited. |
| GitHub | Verified live (2026-12-29) | Unauthenticated public reads for `pallets/click` (7-day window): 88 observations across projects, commits, changes and checks; `analyze()` accepted all 88. Limitation: public data only and unauthenticated rate limits can still interrupt longer windows. |
| GitLab | Verified live (2026-12-29) | Unauthenticated public reads for `gitlab-org/gitlab-shell` (30-day window): 258 observations across projects, commits, changes and checks; gap `missing_field` recorded. Limitation: public data only. |
| Codeforces | Verified live (2026-12-29) | Public handle `tourist`, 60-day window: 17 observations from ratings and submissions. Limitation: public handles only. |
| AtCoder | Verified live (2026-12-29) | Public user `tourist`, 30-day mirror window: 3 submission observations. Limitation: mirror data only. |
| Kaggle | Blocked | Unauthenticated read returns an honest `denied` gap (0 observations). Requires `FIELDMARK_KAGGLE_TOKEN`; the connector remains unfinished until a credentials-configured live read is recorded. |
| Rings | Synthetic-only | Sponsor export format has not arrived. Competition mode replays generated Rings sessions; live mode reports unsupported until the format arrives. |

Unlisted adapters remain untested and make no live claim. For each verified or blocked attempt, retain sanitized evidence with test environment, UTC date, access method, streams, upstream date, requested and observed window, checked fields, observed normalization and limitations. Never record tokens, cookies, authorization headers, PII or raw provider payloads. Update this table when the orchestrator records a status change.

## Environments and proof of completion

| Environment | Inputs | Allowed network | Required result |
| --- | --- | --- | --- |
| Offline CI | Generated documents, source-shaped synthetic records, time-controlled failure inputs | Isolated application, database and browser network only; `OPENROUTER_API_KEY` unconfigured | Deterministic schema bootstrap, ingestion, real scoring, signing, review, authorization and export; core model stages skipped explicitly with `disabled` states |
| RP-4 demonstration | Synthetic identities, Rings sessions, portfolios and issuers | Isolated competition environment per event rules; configured OpenRouter endpoints when permitted | Same product paths, visible synthetic origin, no live personal records; Jev and configured OpenRouter reasoning stages default-on for every authorized collection with upfront disclosure; skipped only when `OPENROUTER_API_KEY` is unconfigured |
| Live connector verification | Authorized test accounts or explicitly selected permitted artifacts | Approved endpoints for each connector and configured services only | Actual provider call, normalized response, attributable gaps, revocation and clean logs; current status is recorded above |
| Deployment rehearsal | Separate empty infrastructure, disposable key material, controlled identities | Private test origin | Upgrade, rollback, restore, key rotation, secret separation and access control |

No production accounts, public deployment, invitations to third parties, unapproved paid inference or destructive changes to the host are part of the plan. Never record raw PII, browser cookies, authorization headers, tokens, provider payloads or real source payloads in evidence. Test output stays out of version control unless intentionally redacted. Do not reuse demo signing keys, domains or database in live releases. Required capability blocked by external conditions stays explicitly unfinished. Do not invent test results.

## Build dependencies and integration order

1. Establish schema and UI vocabulary, app directories, environment validation and schema bootstrap/migration chain. Prove sign-in, isolated PostgreSQL 18 with forced row-level security on private tables, session revocation, real cryptographic vectors and Hindi print rendering early. If issuer interoperability fails, block signing rather than switching to a pretend verifier.
2. Build one thin path through all layers: author role, issue invitation, consent with upfront Jev and reasoning disclosure, process a Rings synthetic trace through LangGraph `evidence_pipeline` with default-on Jev relevance/priority/triage and reasoning summaries/notes when `OPENROUTER_API_KEY` is configured, derive one debugging unit, review disclosure, sign with Ed25519 issuer key and EC P-256 holder binding, independently verify. Require two actual browser sessions and a worker restart. This does not finish the remaining connectors.
3. Add independent adapters, failure recovery, private passport mode, review workflow, evidence paths, Jev evidence relevance, JD skill priority classification and structured triage routing, grounded English/Hindi summaries and reviewer investigation notes, weight extraction, and the configurable OpenRouter reasoning model through `OPENROUTER_MODEL` with no implicit fallback. Both Jev (`typesafe/jev-1.13` via OpenRouter `/api/alpha/decisions`) and the reasoning model (`OPENROUTER_MODEL` via OpenRouter `/api/v1/chat/completions`) are core default-on stages of every authorized collection with upfront disclosure, strict allowlists, citation validation and deterministic scoring/verdict/crypto guardrails; they are skipped only when `OPENROUTER_API_KEY` is unconfigured in offline mode. Verify live connectors separately and record actual status as above. Test configured-provider and offline unconfigured (`disabled`) behavior separately, plus explicit `unresolved` states on provider failure without fabricated output.
4. Complete employer studio, supported analytics, editable assistant plans, status checks, grant isolation, notes, self-reflection, access history, export and accessible mobile views. Validate all cross-module invariants against the integrated app.
5. Freeze rules and acceptance data before benchmark. Run the evaluation harness, inspect failures, run the privacy release gate, verify clean checkout setup and prepare an operator runbook. Any post-holdout rule change requires a fresh unseen holdout and new results version.

### Work packages

| Owner scope | Exclusive implementation area | Inputs required | Handback |
| --- | --- | --- | --- |
| Orchestrator | Root config, shared types, schema order, API wiring, browser journeys, final UX | This index and signed-off contracts | Integrated build, checked results, blocker list |
| Identity and tenancy | Platform, workspace access | Principal and policy matrix | Database and browser isolation proof |
| Collection | Collection and provider adapters | Scope DTOs and feature enums | Per-connector status and sanitized live integration evidence |
| Analysis | Validation, deterministic evidence graph and reviewer assignment | Observation snapshot, review grants | Idempotent versioned findings and evidence paths |
| Intelligence | Scoring, assistant, Jev decision engine, configurable OpenRouter reasoning adapter and approved language packets | Work-unit contract, role revision and consent | Jev decision validation, arithmetic cases, privacy results and search parity |
| Trust | Trust and wallet integration | Immutable approved projection | Browser and server signature and presentation tests |
| Experience | Web surfaces | Live API contract and visual tokens | All states and responsive candidate/employer journeys |
| Evaluation | `apps/api/app/evaluation/{generate,metrics,run}.py` | Frozen rule versions | Reproducible results with denominators and disclosed limitations |

Before parallel implementation, freeze contracts and assign distinct schema changes. No agent edits another package's schema, installer or shared root files unilaterally. When a dependency is incomplete, write tests against documented fixtures at the boundary only. No fake success response in the shipped app. Merge and run an integrated test before marking any vertical path complete.

## Evaluation harness

The real harness lives in `apps/api/app/evaluation/` and runs separately from product code through the same API and analysis paths:

- `generate.py` deterministically generates seeded synthetic profiles, events and artifact-shaped records for genuine, padded, scripted and copied-work scenarios. It writes ordinary input records plus a separate evaluator-owned label and manifest file. Scenario family, generator metadata, answer key and filename never reach the analyst or UI. Fixture mode labels remain visible without naming ground truth, and ingestion, rules and UI contain no persona-specific branch.
- `metrics.py` computes deterministic metrics and arithmetic: decision coverage, review burden, selective accuracy, final accuracy, false-positive rate, flag precision, escape rate, disclosure audit and verification timing. It publishes counts beside every percentage, null for no denominator, Wilson intervals for small binary samples and separates human verification timing from cryptographic latency. Arithmetic examples are labelled as examples, not measured results.
- `run.py` executes generated profiles through the same replay/ingestion, deterministic validation, scoring, trust and authorization paths against frozen rule versions and the declared elapsed-time baseline, including default-on Jev decisions and the configured OpenRouter reasoning stage for every authorized profile when `OPENROUTER_API_KEY` is configured (and the explicit offline skip when unconfigured), then emits the sanitized evaluation report read by `GET /v1/public/evaluation` and retained for review. It freezes dataset hash, scenario configuration, policy versions, inference settings, release commit and test environment. Re-running from a clean database and different input order compares facts and outcomes, never random opaque IDs. A post-holdout rule change requires a fresh unseen holdout and new results version.

### Dataset design

- Development set: at least one genuine trace with a failure, changed revision and pass; one padded trace claiming overlapping activity; one scripted trace reusing output across separate claimed deliveries; and copied-work cases. Designated demo examples remain outside the holdout. Add partial support, review, denied sources, stale signatures and corrected follow-up cases.
- Holdout: 30 independent profiles, 10 per primary class (genuine, padded, scripted), with copied-work evaluated separately in the challenge suite. Use different seed and template families from development. Split by scenario family before generation. Randomize event counts, exact times, missing streams, projects, naming and source order. Keep the same base trace and its derivatives in the same split. Labels follow known construction and independent reviewer rubric. Cases with genuine uncertainty retain review as an acceptable route and remain separately reported.
- Challenge suite: starter template, copied artifact with contradictory independent-origin claim, legitimate fork, credited reuse, long reading session, assistive tools, CI-driven regular activity, team project, repeated API result, sparse profile, delayed mirror, non-final verdict, ambiguous alias, changed workload, disclosure withdrawal and access removal. Include mirrored English/Hindi narratives with identical structured facts. Use an identity-permutation set and a popularity-only change.
- Score copied-work detection separately from the three main classes. Freeze inputs and hashes before execution; never remove failed runs from headline denominators.

### Metrics

Binary objective is finding manipulated evidence in the stipulated synthetic task. Positive = padded or scripted. Negative = genuine. Predictions are clear, flagged or review. A routing flag plus an open review counts as flagged at first automated output. Record post-review result separately. Unavailable, incomplete and nonterminal cases must remain in the report with a reason; report automated coverage against all submitted profiles.

| Metric | Definition |
| --- | --- |
| Decision coverage | (clear + flagged) / submitted |
| Review burden | Routed to humans / submitted, plus cases and reviewer time |
| Selective accuracy | Correct automatic outcomes / (clear + flagged) |
| Final accuracy | Correct final outcomes / submitted, with unresolved count |
| False positive rate | Genuine flagged / genuine total, before and after review |
| Flag precision | Padded or scripted flagged / all flagged |
| Escape rate | Manipulated cleared / all manipulated |
| Verification time | From unfamiliar reviewer opening link to correctly identifying signing status, evidence limitation and disclosed fields |
| Disclosure | Approved versus actually returned field sets per audience, unauthorized extras and expired accesses |
| Operation | Per-source records, observed gaps, time to first evidence, total elapsed, retry outcomes and model unavailability |

Publish counts beside every percentage. Null for no denominator. Distinguish median and p95 from human verification. Give Wilson intervals for small binary samples and state the sample size. A single first-time reviewer is an individual observation. Never claim population-level accuracy. For example, with 8 legitimate clear, 1 legitimate flagged, 1 legitimate review, 14 manipulated flagged, 2 manipulated clear and 4 manipulated review, coverage is 25/30, selective accuracy 22/25, false positive rate 1/10 and escape rate 2/20. This arithmetic example is not a measured result.

Compare to a declared elapsed-time baseline, e.g. flag above the 95th percentile of genuine development durations. Freeze its threshold before holdout. Treat missing duration as review. Separately evaluate deterministic rules only, deterministic validation plus review, default-on Jev and reasoning stages with `OPENROUTER_API_KEY` configured, and offline mode with `OPENROUTER_API_KEY` unconfigured. The model comparison measures Jev relevance, priority and triage accuracy against frozen labels, reasoning citation validity and missed evidence, abstention, cost and latency. Invariance requires no model-only upgrade or bypass of deterministic scoring and verdict guardrails. Human adjudication tracks analyst disagreements and conflict reasons. Do not fit a probability model on the 30 demo records.

## Acceptance journeys

Use disposable PostgreSQL under non-owner app and worker identities, real HTTP and separate authenticated browser contexts. Preserve traces only with synthetic data. Use the available native browser for orchestrator inspection and repeatable browser automation for regression. No browser route overrides to make a test pass. Inspect response bytes and accessibility tree as well as screenshots. Exercise the [ten audit cases](analysis-audit.md) with the resolution notes below.

| ID | Exercise | Pass condition |
| --- | --- | --- |
| J01 | New user without employer creates private passport, signs out and back | Real history survives, no invented organization or score |
| J02 | Manager pastes JD with duplicate skills, negation and contact information | No raw JD in inference or DB; Jev priority classification uses canonical cues only; locked weights sum to 100; view persists and invite is versioned |
| J03 | Candidate considers invitation, deselects one source and confirms | No reads before approval, deselected source never invoked, purpose and recipient visible |
| J04 | Interrupt paged read after DB commit, concurrent worker restarts | No lost fact or duplicate, other streams finish and a resume cannot replay stale scope |
| J05 | Analyze genuine, padded, scripted and copied-work personas and manually adjudicate a conflict | Explainable paths, scripted delivery flag, copied-work detection, padded ambiguity, genuine recovery, default-on Jev relevance/priority/triage and cited reasoning summaries when configured, no label input |
| J06 | Correct evidence while a reviewer holds old case | Old submission rejected, new case bound to new facts, prior credential status updated |
| J07 | Publish blind English/Hindi card and export both languages | Browser and server agree, QR resolves, no identity in file content, metadata or network |
| J08 | Independently alter a signed byte, import wrong issuer, simulate offline status | Invalid or unknown states cannot render active badge |
| J09 | A and B request disclosure. Grant name and college to A only, then withdraw with worker stopped | B sees no name or college, A loses online access immediately, no stale grant or access after resume |
| J10 | Same applicant and JD with optional weak evidence omitted | Confirmed points and coverage never increase. No ranked 100% from one revealed skill |
| J11 | Ask for SQL and debugging, compare selected results, try protected, PII, private and unsupported filters | Search parity, scope checks, evidence references, refusal for protected/PII/private requests and suppression where required |
| J12 | Manager changes a decision, writes a note and explicitly sends feedback | Correct actor, undo history, candidate sees only previewed feedback, unrelated manager denied |
| J13 | Refresh, history navigation, sign out, account switch and same browser reused | No private response cache, stale disclosure, cross-tenant count or draft leak |
| J14 | Fresh verifier explains a credential without assistance | Record elapsed time and answer. Target below 60 seconds. No synthetic timing claim |
| J15 | Separate live transport for each supported provider | Status matches the live connector table: verified providers map real reads, blocked providers remain unfinished, offline-tested and synthetic-only providers make no live claim |
| J16 | Change issuer keys, restart worker, restore DB to isolated environment | Prior valid signature verifiable, compromised keys denied, revoked data remains inaccessible |
| J17 | Authorize collection with upfront Jev/reasoning disclosure, run default-on decisions and English/Hindi summaries/reviewer notes, share with assigned reviewer | Clear upfront disclosure names both core default-on stages, Jev produces validated relevance/priority/triage decisions, reasoning output has citations and mandatory limitations, reviewer sharing is explicit, no raw evidence or identity crosses inference, offline unconfigured skip is explicit; withdrawal removes access |

### Audit resolution

A1 withdrawal closes active grants synchronously before purge. A2 no runtime provider calls outside the disclosed authorized collection stages or explicit assistant request; shared taxonomy is precomputed independently. A3 claim drafts exist in browser memory only. A4 reject running snapshots before analysis. A5 all policy and model inputs included in the immutable manifest. A6 cutoff changes version; re-sharing is explicit. A7 semantic matches alone give no points. A8 shared taxonomy persists on withdrawal; candidate relationships do not. A9 sort by confirmed lower bound and include unknowns. A10 suppression applies to group search only; manual assigned individual views remain authorized. Findings in research notes describe the prior draft.

## Quality, privacy and launch

- Browser matrix: desktop Chromium, Firefox and WebKit where available, phone width 390, tablet 768 and desktop 1440. Real keyboard navigation, visible focus, labelled forms, accessible chart table, reduced motion, 200% zoom, high contrast, slow network, English and Hindi. Check the candidate print, employer stage controls, loading, empty, unavailable and access-denied states. Record blocked engines rather than substituting another result.
- Synthetic canaries include names, transliterations, Hindi strings, contact data, institutions, tokens and secret URL parameters. Search raw responses, HTML, logs, storage, prompts, Jev request states, reasoning payloads, graph state, browser history and PDFs. Identity vault and expressly approved recipient payloads are separately tested exceptions. Verify credential file and PDF integrity semantics independently.
- Test schema upgrade on empty and prior supported state, rollback on a disposable copy, startup config errors and restore. No issuer secret in DB, images, static bundles or source. Disable debug traces. Check public service TLS, approved origins, delivery and alerting privately before live deployment. Run dependency license and known-vulnerability checks and record unresolved findings.
- Report per journey: test ID, environment, commit, tested_at UTC, actor class, result pass/fail/blocked/untested, expected, observed, sanitized evidence, limitation and next action. Report synthetic and live results separately. For each connector include status, access method, streams, upstream date, requested and observed window, checked fields and unavailable data. Manual import cannot satisfy a live adapter gate.
- Stop a release for any privacy leak, forged acceptance, wrong-tenant read, lost revocation, fabricated result, model-only hiring action, unverified mandatory flow or unreviewed critical dependency. A working demo does not certify production readiness.
