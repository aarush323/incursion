# 02 · Evidence graph and validation

This is the analysis contract for [RP-4](rp4-architecture.md). The input is one frozen, consented Module 01 batch revision and optional candidate-confirmed claims. Never combine different candidates' data to discover identities. Produce versioned work units, evidence paths, atomic verdicts, findings and review cases. Send accepted units to [role matching](03-scoring.md). Evaluate evidence including work absent from the résumé.

## Graph decision

Target a separate PostgreSQL 18 instance with [Apache AGE 1.7.0](https://age.apache.org/download/) and pgvector. AGE provides Cypher and [added RLS support](https://age.apache.org/release-notes/). Existing PG16 installation stays untouched. PostgreSQL 19's SQL/PGQ was [reverted](https://www.postgresql.org/message-id/E1x3f62-00000003sxD-0vdk%40gemulon.postgresql.org). Do not depend on GRAPH_TABLE.

- Ordinary tables are authoritative. Use AGE as a rebuildable projection of opaque topology for explanation queries. Keep SQL traversal as the parity test and fallback. Keep pgvector for semantic retrieval. No generated SQL or Cypher. LangGraph controls the workflow, independent of data storage.
- [pgGraph](https://github.com/Evokoa/pgGraph) offers traversal on a derived index over ordinary tables. Reconsider if measured traversal cost dominates and per-scope invalidation is proven. [pgRouting](https://access.crunchydata.com/documentation/pgrouting/latest/pgr_dijkstra.html) optimizes path cost. Our task is tracing provenance and conflicting paths. [HydraDB](https://github.com/hydra-db/hydradb) is a candidate if a separate distributed graph service becomes justified. Compare result equality, p95, resource use, deletion and recovery on the same synthetic graph before switching.
- Install gate: test AGE and pgvector together in a disposable image. Confirm extension versions, non-owner permissions, read isolation on intermediate vertices AND edges, mutation denial, cascade deletion and recovery. If any graph test fails disable AGE, use scoped recursive SQL with CYCLE and report degraded mode. No public Cypher endpoint.

### Records and operations

Key every analysis by tenant, subject, scope, batch, snapshot revision and rules version. Reuse Module 01 composite foreign keys, forced RLS and expiry checks. Nodes (id, kind, ref) point to typed relational rows. Edges (src,dst,kind,basis,observation_ref,observed_at) require both endpoints in the same analysis. Unique by endpoints, kind and basis observation. Index both directions by analysis key and kind. Never put real names, handles, raw source or credential values on graph labels or properties.

| From | Edge | To | Permitted basis |
| --- | --- | --- | --- |
| Session | CONTAINS | Task | Same explicit session reference |
| Task | PRODUCED | Revision | Explicit revision mapping in authorized event |
| Revision | INCLUDED_IN | Change | Provider lists revision, including recorded squash mapping |
| Check | TESTED | Revision | Exact tested revision |
| Change | ACCEPTED_BY | Artifact | Verified merge into destination |
| Release | PUBLISHED_FROM | Revision | Attested workflow mapping |
| Artifact | DERIVED_FROM | Artifact | Provider parent or attributed derivation |
| Observation | DESCRIBES | Work unit | Same scoped source reference |
| Work unit | SUPPORTS or CONTRADICTS | Claim | Typed rule and source references |
| Work unit | DEMONSTRATES | Skill | Approved rubric anchor |
| Requirement | REQUIRES | Skill | Versioned employer definition |

Ingestion transaction commits versioned records and an outbox event. Worker rebuilds one snapshot idempotently and marks projection ready only after edge counts and references match. Block traversal on withdrawal immediately, purge incident edges, nodes, candidate suggestion links and derived rows. Check consent before returning results. A late event cannot resurrect a retired snapshot. Until projection is current use SQL. Scope constraints apply during traversal, not just to final results.

Expose internal read functions explain_claim, trace_release, find_conflicts, list_skill_evidence and count_independent_tasks. Use fixed directional templates and cycle detection. A similar title or adjacent timestamp is only a candidate link. Require exact join or reviewer-confirmed evidence for an accepted link. Never use shortest path length as credibility.

### Unit of work

A change with its commits, CI, reviews, release and session is one work unit per skill. Use stable change ID, platform problem ID, notebook experiment revision family, credential ID or task ID as appropriate. An explicit common origin merges duplicates across sources. Uncertain duplicates stay grouped for review before counting repetition. A single change can support different skills only with different skill-specific evidence. A second copy or a second observation of the same action never increases depth. Conflicting revisions remain visible.

## Source parity and signal coverage

Module 01 extension: add an optional consented reach snapshot per artifact with metric enum, nonnegative count, measured_at, window (snapshot, rolling_30d, all_time, contest), authority and availability. Store no user lists. Missing is null. Preserve distinct parent and submitted artifact. Never aggregate different metrics, time windows or platforms into a popularity total. Reach is private context and excluded from skill and risk calculations.

| Source | Context and reach | Evidence eligible for analysis | Limit |
| --- | --- | --- | --- |
| [GitHub](02a-github.md) | Project and actual receiving repo stars, forks, template and parent | Attributed changes, test revisions, human reviews, recurring merges | Fork inherits no stars. Resolve upstream separately |
| [GitLab](https://docs.gitlab.com/api/projects/) | star_count and forks_count on project and MR target | Apply github-v2 semantics to MR author, source and target projects, approvals, discussions and pipelines | Approval and review semantics differ. Unavailable fields stay unknown |
| Rings | Completed workflows, distinct tasks, provenance and continuity | Same-task failure → edit → rerun → pass and revision-linked delivery | No social metric. Missing telemetry is a gap |
| [Codeforces](https://codeforces.com/apiHelp/objects) | Native rating, rank and contest size if known, problem solvedCount | Distinct accepted problems by tag, native difficulty and official contest mode | No solve-time inference. Repeated AC counts once |
| [AtCoder](https://github.com/kenkoooo/AtCoderProblems/blob/main/doc/api.md) | Mirrored accepted counts, estimated difficulty | Distinct problem results and contest context when present | Label estimates. Do not transfer Codeforces scales |
| LeetCode and CodeChef | Candidate-confirmed counts and rating | Context only until independent proof. Repo work supports implementation separately | No inferred verdict from solution file |
| [Kaggle](https://github.com/Kaggle/kaggle-cli/blob/main/docs/kernels.md) | Returned votes, views and placement with denominator if available | Pin notebook version, compare with parent, link exact submission and evaluation | Sort keys alone prove no count. Team results stay team-level |
| [Hugging Face](https://huggingface.co/docs/huggingface_hub/main/package_reference/cli) | Likes, model downloads with window, declared derivatives | Version changes, base model, dataset, benchmark and [evaluation source](https://huggingface.co/docs/hub/en/eval-results) | Downloads are requests. Author-reported results remain reported |
| [PyPI](https://packaging.python.org/en/latest/guides/analyzing-pypi-package-downloads/) | Dated releases. Download statistics optional via separate authorized dataset | Verified distribution → workflow → exact revision → attributed change | Attestation confirms publishing chain only |
| Certificates and Open Badges | Issuer, assessment type, currency and scope | Check issuer proof, recipient binding, expiry and revocation separately | Course attendance alone establishes no applied skill |
| Hackathons | Verified placement, division, team size and event cohort where documented | Organizer outcome plus attributable project evidence | A team win does not establish individual ownership |
| Résumé and personal site | Candidate-confirmed claims and approved targets | Leads for investigation only | No standalone proof or new crawling permissions |

Required collection delta beyond existing schemas: opt-in streams for revision membership, contest participation mode, reach, artifact comparisons and benchmark pairs. Use versioned closed DTOs. Comparisons carry opaque base and head IDs, normalized matched and eligible token counts, changed cells, excluded boilerplate count and method version. Benchmarks carry metric enum, unit, percentile, baseline and observed values, workload and environment refs and revision pair. Derive in an isolated transient parser only from authorized inputs. No code retention or execution. Absent streams yield unknown. See [collection](01-collection.md).

## Detection rules v1

1. Normalize by UTC event order within task. A tied timestamp without sequence information gives unknown order. Remove duplicate imports. Detect recovery only for the same task and test reference when known. Separate background automation from interactive events. Never collect raw titles, keystrokes or URLs for behavioral scoring.
2. Prototype review signals on synthetic data: at least 20 positive intervals with 90% in the same one-second bucket, identical ordered action/result sequence of length at least four over three distinct tasks, or reported idle fraction above 80% in a session of at least 30 minutes claiming active work. A single pattern only adds context. Two independent signal families plus a concrete inconsistency trigger review. Imported duplicates, scheduled jobs, accessibility macros, reading and background training are explicit negative controls. These thresholds are provisional, not learned probabilities.
3. Padding: compare claimed active duration against deduplicated observed active spans within known coverage. Contradiction requires matching window, complete timing and a defined active-time claim. Low activity alone is inconclusive. Scripted fixture: require repeated traces plus incompatible evidence such as the same completed output counted as several distinct deliveries. Flag the duplicated delivery claim, route interpretation of intent to humans.
4. Originality: compare only approved references. Use [nbdime](https://github.com/jupyter/nbdime) for notebook structure and [JPlag](https://github.com/jplag/JPlag) base-code exclusion as a design reference. Remove generated files, templates, imports and attributed starter cells. Report matched/eligible containment and independent changes. Zero eligible tokens means unknown. Exact post-exclusion duplicate plus conflicting sole-originality claim requires review. A fork, shared boilerplate, edited metadata or AI tool alone cannot establish deception.
5. Attribution conflicts, copied credentials and authoritative refutations flag the affected evidence. Keep supported unrelated skills. Uncertain consequential claims always enter human review. Persist decision, reason code, alternative explanation, evidence references, reviewer and rule version. No automatic rejection or global cheating label.

## Atomic investigation

Use [FActScore](https://arxiv.org/abs/2305.14251) decomposition and [FEVER](https://arxiv.org/abs/1803.05355) evidence labels. Private intake extracts structured proposals, discards raw text immediately and returns only the drafts for later candidate confirmation. Allow skill, predicate, unit, comparison, value and opaque artifact references only. Validate numeric values with deterministic code. Preserve supported, contradicted, insufficient or conflicting per claim. A missing source never refutes. Optional Jev can suggest relevance through the existing strict contract. It cannot confirm authorship or issue a verdict.

For “built a distributed Redis cache reducing p95 latency 40%” independently check contribution, actual Redis cache path, multiple cooperating nodes and comparable p95 measurements. A Redis dependency alone cannot establish runtime use. With a positive baseline, compute 100 × (before − after) / before only for equal units, workloads and environments. 200 ms to 120 ms supports 40%. A changed dataset, missing baseline or incomparable percentile leaves it unresolved. Show unsupported parts alongside verified ones.

Research patterns: [GrimoireLab](https://github.com/chaoss/grimoirelab) for source normalization, [ActivityWatch](https://github.com/ActivityWatch/activitywatch) for event separation, [PM4Py](https://github.com/process-intelligence-research/pm4py) for trace alignment, [Project CodeNet](https://github.com/IBM/Project_CodeNet) for problem duplicates and [PROV-O](https://www.w3.org/TR/prov-o/) for provenance. These are references, not mandatory runtime dependencies.

## Excalidraw signal details

These are source-dependent measurements. Unsupported fields must show unavailable. Extend Module 01 with opt-in typed features. Separate measurements from interpretations.

- GitHub and GitLab: compare author and committer times and explain rebase/import alternatives. Compare approved revisions to the actual fork baseline. Derive changed function counts and before/after complexity for supported languages (Python AST and Radon first), excluding generated code. Keep review participation and resolution counts without review text. No LOC-based skill score. Track stars on original and receiving projects only as separate reach context.
- CP: retain submitted verdicts in order, timing distributions and same-task Rings overlap when explicitly linked. Contrast rated live contests with practice within each platform, displaying sample sizes. Unknown participation stays unknown. Missing history, regular intervals and skipped verdicts do not prove copying.
- ML: compare approved code cells and AST against confirmed parents. Record observed version count, execution-count availability, training-call or blend indicators and comparable public/private leaderboard results only for the same entry. A training call is not proof of a completed run. A rank gap alone cannot diagnose overfitting.
- Rings: where available capture start/end, active/idle intervals, task-linked edit, terminal and workflow counts, recovery loops and transitions among IDE, terminal and docs. No commands, clipboard, screenshots, paths, chat, titles or non-work applications.
- Credentials: match issuer, credential ID, QR destination, signed proof, validity and recipient binding. Compare normalized names transiently within the authorized boundary only. Do not store name hashes. Name similarity or PDF editing metadata alone cannot establish ownership or fraud. A person may legitimately edit a PDF for accessibility. Record discrepancies for review. Distinguish attendance from a verified award.

## Implementation contract · analysis-v1

Use apps/api/app/validation/{contracts,snapshot,signals,units,claims,graph,triage,review,service,api}. Keep the GitHub-specific functions under validation/github. Tie-break on canonical ID, never fetch order. Use Pydantic closed DTOs and typed reason codes. Store UTC and compare at unrounded precision. Calculate on an immutable snapshot with no network requests. The only consumer of provider credentials is collection.

### Eligibility, identity and data contract

POST /v1/analyses {batch_id,revision,claim_set_id?} is candidate-only. Also enqueue automatically when the candidate has enabled analysis at consent and the selected Rings stream finishes. A running, deferred or failed batch gives 409. Accept complete and terminal partial with explicit gaps. A terminal partial can support only directly observed facts. Missing required streams leave the relevant statements unknown. If no useful evidence exists return insufficient, no skill endorsement. A role is optional. Duplicate keys return the same analysis. Return 202 {analysis_id,state,revision,source_revision}.

One key is the digest of an ordered manifest: tenant, subject, scope version, batch revision, ordered observation revision hashes, source/adapter/schema versions, claim-set digest, normalized clock and timezone policy, feature flags, rules, skill dictionary, aliases, OSI license list, optional embedding-space version or disabled, model configuration version or disabled and rubric version. Store the manifest and its digest. Model suggestions remain independent of the rule result. Ability to reproduce facts does not imply a generative model will return identical text. Preserve the accepted validated output and compare deterministic projections excluding timestamps, random handles and presentation metadata.

| Relation | Immutable content or operation |
| --- | --- |
| claim_set, atomic_claim | Scope and approved target refs, canonical skill, predicate, optional metric tuple and artifact. No résumé text. Withdraw and replace through new set |
| analysis | Manifest, immutable input digest, state, failure reason code and active revision pointer |
| analysis_unit | Stable logical family, root refs, artifact references, normalized outcome, attributed actor relation, source count and independence basis |
| finding | Unit, rule ID and version, reason, disposition, supporting refs, opposing refs, alternatives, missing fields |
| claim_result | Atomic claim, label, reason and evidence paths. At least one positive or opposing typed ref for supported or contradicted |
| case, adjudication | Assignment, analysis digest, evidence subset digest, revision, reason, decision, actor, time and supersedes ref |
| analysis_projection | Immutable adjudication revision, supported units, open conflicts, gaps and disposition. Unique analysis plus ordered decision-set digest |

Keep ownership and scope keys on every row. The graph is a projection. A superseded analysis stays private historical data until grant expiry. Retired means revoked, expired, scope-replaced or deleted. A retired snapshot cannot serve data or accept a late write. Losing an old model version never changes saved results.

### Candidate claims and investigation loop

Return typed draft claims in the same intake response while discarding raw input immediately. The candidate may also author structured claims from a blank form. Browser memory only until confirmation. POST /v1/claim-sets {scope_id,items} persists approved objects, rejects unowned references and treats every assertion as untrusted. No raw résumé snippets, filenames or arbitrary predicates. After 15 minutes discard unconfirmed drafts and resolver targets. If confirmation is late require re-resolution. Never depend on retaining the file across requests.

Allowed predicates: authored_change, reviewed_change, merged_change, published_release, recovered_failure, solved_problem, implemented_cache, distributed_operation, improved_metric, trained_model, achieved_result, holds_credential. For numeric claims require metric, before/after unit, statistic and direction, and permit an asserted relative value with missing measurements recorded as a gap. Context is confirmed target, task and time range. Exact percentages use half the last displayed digit as rounding tolerance. Never round before comparison. A latency average cannot verify p95.

Generate independent findings from events even if no claim set exists. Match explicit scoped IDs first, then derive candidate paths from typed relationships. If no eligible evidence exists, list the exact missing observation type. If consent already allows it, offer one idempotent refresh action per source and new evidence revision. Adding sources requires candidate approval. No self-repeating analysis jobs. Explanations cite facts and alternative interpretations only.

### Predicate resolution and triage

| Evidence for predicate | Result | Review |
| --- | --- | --- |
| Positive typed basis, same identity and scope, no counterevidence | supported | No |
| Direct incompatible authoritative result on same scope and revision | contradicted | Required if materially adverse |
| Comparable positive and contrary evidence | conflicting | Required |
| Incomplete, inaccessible, only semantic matches or ambiguous identity | insufficient | Review consequential ambiguity, otherwise offer missing-evidence action |

A negative observation about one task cannot refute an unrestricted lifetime claim. Absence never means denied ability. A benchmark pair must pass comparability first. Duplicate-output claims require different asserted deliveries and a single proven artifact lineage. Proving machine automation alone is insufficient to assert gaming. Genuinely conflicting authorship or originality claims remain under review until evidence resolves them.

Compute disposition in this order. Confirmed claim contradiction by a reviewer or a directly verifiable invalid proof flags the affected record. For the synthetic scripted case, flag a demonstrable duplicate-delivery inconsistency when identical output is counted as separate independent deliveries with authoritative source records proving the same underlying task. Open a review simultaneously. Otherwise send materially uncertain, sparse required or unresolved conflicting cases to review. Remaining supported evidence is clear. A flag is an evidence state, never a finding of intent. Preserve unaffected units privately. Positive public cards require clear status. No model, low activity threshold or popularity metric may set a final disposition.

### Review workflow

GET /v1/analyses/{id} returns own state, manifest version, findings, units, claims and gaps. GET /v1/analyses/{id}/trace/{finding_id} returns ordered approved node and edge DTOs plus a table alternative. Only authorized owner or assigned reviewer receives appropriate projections. Reviewer access requires case-specific grant. GET /v1/reviews?state=open lists assigned cases only. POST /v1/reviews/{id}/claim atomically reserves the current case to avoid simultaneous adjudications. Keep a 15-minute lease. POST /v1/reviews/{id}/decision {expected_analysis_digest,evidence_digest,outcome,basis_refs,reason_code} requires current assignee, role, non-self, current version and a typed evidence basis. Approve evidence, confirm discrepancy, request additional evidence or leave unresolved. Requesting more evidence never changes consent. No decision may manufacture an absent observation.

State transitions: queued → analyzing → ready or awaiting_review or failed. Cases open → assigned → resolved or awaiting_candidate. A correction creates a linked successor case. When all material cases are resolved, derive a new immutable analysis projection. Changed inputs reopen affected cases. Reject stale decisions and show the changed evidence. Superseded adjudications remain historical only. Invalidate downstream assessments and affected disclosures transactionally. Concurrent decisions yield exactly one accepted revision. Candidate may contest via POST /v1/analyses/{id}/corrections {finding_id,reason_code,new_batch_id?} and see progress without internal notes.

### Integration scenarios

Require the same event across two sources to count once. Verify a wrong revision, ambiguous problem alias, partial collection, crossing clock ordering, class template copy, acknowledged fork and attributed team project. Include a correct benchmark, a matched baseline with wrong units and an unsupported global conclusion. Assert case reassignment after expiry, stale evidence after correction and delayed graph writes after deletion. Simulate projection lag by withholding a real worker lease. Fixed inputs and disabled inference yield the same accepted evidence set.
