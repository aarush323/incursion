# 03 · Role matching, explanation and evaluation

Design defaults for RP-4. They need measurement. The output describes demonstrated work against a role rubric. It is not a probability of competence, a hiring decision or a universal candidate rating.

## Inputs and boundaries

Freeze role_version, analysis_id, scope, snapshot revision, rubric_version, evaluation window and approved disclosure. A role contains unique skill IDs, target levels 1–4, positive integer weights summing to 100 and required flags. A cutoff is a reviewer preference, never an automatic hiring action. Employer edits create a new version. Reweight cached assessments without new source calls. No cross-version leaderboard.

Use a small versioned engineering dictionary. Include debugging, automated testing, backend delivery, caching, SQL, algorithms, ML experimentation, reproducibility, collaboration and release engineering. Map aliases to explicit IDs and optionally crosswalk to [ESCO](https://esco.ec.europa.eu/en/classification) or [O*NET](https://www.onetcenter.org/database.html). A role author confirms extracted requirements. No college, employer prestige, location, popularity, account age or personal identifiers.

Use deterministic tag matching first. Optional pgvector cosine retrieval over approved skill descriptors proposes related evidence for review. Use one versioned embedding space per model, no cross-model comparisons. Embed only allowlisted taxonomy strings and skill descriptors, never candidate text. Similarity never awards points. Keep exact matching available on provider failure. No inference provider selected.

## Skill anchors

Score the highest fully satisfied level per skill using distinct accepted work units. Higher levels require lower levels. Unknown is distinct from zero. Levels are evidence depth, not career seniority.

| Level | Required evidence | Example for automated testing |
| --- | --- | --- |
| Unknown | No attributable, relevant, permitted evidence or material conflict pending | Only a project-wide CI badge |
| 0 | A completed, directly assessed task explicitly fails a predefined rubric for this criterion, with reviewed result | Controlled assessment demonstrates no required test |
| 1 | One attributable action with a relevant artifact | Authored test change |
| 2 | One such unit with a relevant successful outcome | Same-revision check passed for that test |
| 3 | Two distinct successful units on separate tasks | Checked fixes for two different defects |
| 4 | Level 3 plus independently verified acceptance of at least one result | Substantive independent review of a test change or reproduced result |

Use the same ladder with explicit action, result and independent evidence per skill:

| Skill | Action → result → independent confirmation |
| --- | --- |
| Debugging | Attributed edit → same-task failed check fixed → independent reproduction or acceptance of fix |
| Backend delivery | Service implementation → linked integration test or deployment → verified acceptance by another maintainer |
| Caching | Implemented cache path → validated hit/miss behavior → independently reproduced test |
| SQL | Query or schema change → matching integration result → independent review of that change |
| Algorithms | Attributed problem attempt → accepted verdict → independent contest result on linked task |
| ML experimentation | Changed experiment → linked evaluation → independent reproduction |
| Reproducibility | Versioned inputs and method → repeatable matching result → external reproduction |
| Collaboration | Substantive review → resolved finding → author confirmation in linked revision |
| Release engineering | Attributed release change → linked distribution → independent attestation on the same release |

If the collector lacks the evidence needed to resolve a predicate, leave it unproven. No upgrade from commit volume, mere file presence or a second record of the same outcome. An ordinary failed test is not an assessed zero. A credential supports its specific award, never automatic demonstration of work.

## Arithmetic

For each observed skill i, attainment a_i = min(level_i / target_i, 1). Let K be known skills, C the sum of their weights and P the sum of weight × attainment over K. Use decimal arithmetic and round only final display to one decimal, half up.

- Observed alignment = 100 × P / C when C > 0. Otherwise null.
- Evidence coverage = C percent of requested weight. Also show missing requirements by name.
- Whole-role range = [P, P + (100 − C)] percent. This bounds the effect of unknowns. It is not a statistical confidence interval.
- Full role score = P only at C = 100 and no open material conflict. Otherwise show partial with range. Missing required evidence always marks incomplete. Do not rank partial records as if complete.
- Claim support = number supported over all confirmed atomic claims, showing contradicted, insufficient and conflicting counts separately. No claims means null. This does not penalize candidates without a résumé.
- Integrity = supported, review or flagged per evidence item with reasons. Keep it separate from role fit. Retire the provisional 0.30/0.75 risk thresholds and the 1−R trust number until independently calibrated.

Example role: debugging weight 40 target 3, testing 35 target 2, release 25 target 2. Observations 3, 1, unknown yield 40 + 17.5 = 57.5 points from 75 observed weight. Show 76.7% observed alignment, 75% coverage, range 57.5–82.5. No overall score. If release later reaches level 2, publish a new 82.5/100 snapshot. A 50,000-star fork, duplicate review or edited résumé cannot change either result.

## Explanation and sharing

Each score row includes requirement, attained level, target, weight, contribution, evidence refs, unresolved gaps and the next evidence that could change the level. Never expose hidden source names on a blind card. If a skill is withheld, recompute shared coverage and range from the approved subset. Never reveal a private score by subtraction. Bind public outputs to role and rubric versions.

Signature strength is the highest supported level with a successful outcome. Break ties by independent units, then skill ID. Omit if none. Distinctions require an issuer-confirmed result and permission to display. No percentile claims from fame or arbitrary allowlists. English and Hindi templates consume the same numeric values, uncertainty and limitations.

## Test and evaluation

Freeze rules before evaluation. Use a separate development generator and a 30-profile synthetic holdout, 10 each genuine, padded and scripted. Include repetitive genuine work, incomplete evidence, copied starter material, CI bots, merged docs, private repositories and team achievements. Split by template family and seed. Include missingness and mixed cases in a separate challenge suite. Never expose labels to the agent.

Report the complete confusion matrix including review. Map padded and scripted gaming to positive for binary metrics. Automated coverage = decided / all. Selective accuracy = correct automated decisions / decided. False positive rate = genuine auto-flagged / genuine. Review burden = review / all. Report misses, genuine review rate, end-to-end accuracy after independent review and raw counts. A zero denominator yields null. Compare elapsed-time-only and evidence rules on identical profiles. Benchmark optional Jev separately. Do not claim real-world generalization.

Required invariants: adding duplicate evidence, changing identity, shifting social reach or disabling inference cannot improve the score. Missing all evidence gives null alignment and [0,100]. All required evidence present but one optional criterion missing gives a partial range. Redaction can only reduce coverage. Replaying an immutable revision yields identical results.

## Job description to approved weights

1. Employer pastes a JD. Parse locally in the application trust boundary. Detect requirement clauses, negation, aliases and required/preferred language. Show highlighted source clauses only to the role author. Never send raw JD text, company names, recruiter contacts or candidate records to an inference provider.
2. Create a separate role-only inference contract. Send only canonical skill enums, responsibility enums, necessity cues (required, preferred, unspecified, negated), frequency cues (primary, recurring, occasional, unspecified) and proficiency cues (assist, deliver, own, lead, unspecified). Reject unknown fields. A reasoning model can propose groups and resolve ambiguous responsibilities from this representation. When context is insufficient, ask the role author.
3. Jev labels each deduplicated skill core, important, supporting or unclear. Exclude negated items. An unclear item waits for confirmation. No scoring input comes from repetition, candidate availability or an individual profile. Keep required status and target depth separate from importance.
4. Draft weights from priorities 5, 3 and 1. Reserve one percentage point per included skill, distribute the remainder proportionally, floor, then distribute leftover points by descending fractional remainder with canonical ID as tie breaker. Require 1–100 unique included skills. Preserve manually locked weights and apply the same rules to the remainder. Reject impossible totals. These are proposed defaults, not calibrated values.
5. Show source clause, skill, target, required toggle, proposed weight and reason per row. Allow edits, removal, addition, locking, undo and reset. Require employer confirmation of all targets and any ambiguity before issuing invitations. If inference is disabled, offer explicit cue-based suggestions and manual editing. Never auto-publish.
6. Freeze one approved role version per comparison cohort. A JD change creates a preview and a version diff. Recompute only confirmed successor applications together after candidate re-sharing. Keep signed cards immutable. No per-candidate retuning.

Browser checks: blank JD, duplicate clauses, negative requirements, pasted contact details, unknown skills, locked totals, model outage, save/reload, version change and identical weights across candidates.

## Implementation contract · scoring-v1

Use scoring/{taxonomy,role_parser,weights,anchors,score,matching,projection,reports,api}. Separate role extraction, skill validation, role projection and formatting. All functions take typed snapshots and return new values. Use the shared platform error and revision convention. Do not write computed levels back into source facts.

### Role authoring and snapshots

- POST /v1/roles creates {title,locale} draft under an authorized workspace. Title is private workspace metadata. Never send it to inference. POST /v1/roles/{id}/extract accepts {jd,locale}. Parse inside the trusted application without storing raw text. Return relative character offsets into the employer's unsaved text plus clean canonical cues. Offsets address the exact input, not normalized text. Validate spans in the browser. No HTML rendering from the JD. Drop offsets when edited and discard on reload. Persist only approved structured requirements.
- Protect short ambiguous aliases (Go, C, R) with explicit language context. If several skills fit, require manual selection. The allowed skill IDs are debugging, automated_testing, backend_delivery, caching, sql, algorithms, ml_experimentation, reproducibility, collaboration, release_engineering. Map source tags to candidates through a versioned dictionary. Language tags are not direct skill awards. Ignore unknowns in ranking and show unresolved role terms only in editor memory. Do not convert arbitrary text into a dictionary entry.
- Draft default target from explicit proficiency assist=1, deliver=2, own=3, lead=4. Unspecified target requires confirmation. Never infer an applicant's target from a job title. Require the author to resolve contradictory clauses and confirm the full rubric. Deduplicate aliases before weighting. Normalize only unlocked priorities into 100 minus locked sum. All locked requires exactly 100. Sum of locks leaving fewer points than unlocked requirements is invalid. A locked role cannot contain a zero weight. Draft size capped by dictionary cardinality.
- PATCH /v1/roles/{id}/draft with {requirements:[{skill,target,weight,required,locked}],cutoff?,locale} validates types and duplicates. POST /v1/roles/{id}/publish freezes immutable version and canonical hash, returns version ID. POST /v1/role-versions/{id}/invitations binds to exactly that version. Close superseded unredeemed links. Keep old cohort readable while consent is valid. Every published change including cutoff creates a successor. No automatic transfer of candidate data. Show a private preview over existing permitted data only. Candidate confirms sharing under the new version. Added scopes require new consent. Never mix cohorts.
- Standalone passports use no employer weights or totals. Evidence levels remain role-independent. POST /v1/assessments {analysis_id,analysis_revision,application_id?} creates an immutable result for owner and approved application. GET /v1/assessments/{id} returns owner-only projection, never arbitrary employer query access. Same inputs and disclosures produce the same arithmetic.

### Relational contract and disclosures

Store role_requirement keyed by role_version and skill with positive weight, target, required and stable position. Validate total in publication transaction. assessment includes analysis digest, adjudication digest, rubric, role version nullable and approved disclosure digest. skill_result includes level nullable, evidence groups, highest satisfied anchor, reason for next missing anchor and independent confirmation kind. role_projection includes shown requirement rows, confirmed points, coverage, both bounds, complete score nullable, cutoff state and generated language keys. Use numeric arithmetic, immutable revisions and scope-aware deletion. Index approved projections by cohort ID and status. Restrict joins to audience grants.

Rerun anchor evaluation using disclosed evidence before calculating any shared view. A hidden dependency cannot implicitly contribute via the private level. Omitted and unknown signals return identical public values. Retain all role weights in the denominator even when a skill is undisclosed. Preserve unresolved material-conflict status without exposing underlying details. Do not infer approval by absence of objections.

Employer surfaces sort by confirmed points P descending, coverage descending, then stable application alias. This is an evidence-ordering view. Only fully evidenced rows display a single score. Partial rows display range and coverage. Do not sort or filter on observed alignment, upper bound, prestige, inferred integrity, missingness reason or hidden criteria. Do not display observed alignment to employers. Owner-only diagnostic ratio can increase under withholding. Confirmed points and coverage must never increase. Do not compare final full scores and partial lower bounds as one universal ranking.

Cutoff states are unconfigured, meets (complete and score >= cutoff), below (complete and score < cutoff) and incomplete. Incomplete stays visible in either cutoff view in a separate section. Do not automatically move, discard or message applicants. In the worked example, withholding testing changes the shared result to 40–100 with 40% coverage. The employer never sees a claim of 100% fit. Alerts explain an unresolved bound without revealing whether evidence was withheld.

### Embedding registry and match proposals

Precompute exact tag relationships for each immutable taxonomy version. Input strings consist exclusively of curated canonical skill descriptors and approved evidence-tag definitions. No user or employer vector exists. Optional dictionary job uses a configured embedding model with a pinned revision, input templates, locale and dimension. Store descriptor(id,kind,version,label_key,descriptor_digest) and embedding(space_id,descriptor_id,vector) with one dimension per space, and relation(space_id,requirement_tag,evidence_tag,cosine,curator_state). Reject NaN, zero norm, inconsistent dimensions and unpinned aliases. Build in staging, verify row counts and atomically promote. No runtime embedding provider or cross-tenant similarity search.

Use pgvector exact cosine distance for each pair, exclude self and exact aliases, sort descending by cosine with canonical ID tie break. Store top three positive suggestions per skill. Never threshold a pass by cosine. Only curator-approved pairs are shown to users. Join the resulting suggestions to supported, authorized tag IDs. A reviewer may validate only an independently supported typed predicate using an actual source reference. Related tags alone cannot confer a level. No space available means explicit exact-only mode. New model index produces a different version. Replay old results from their saved relation version. No per-candidate vectors to purge. Delete links from a withdrawn projection immediately.

### Read models and explanation

Return a stable requirements array with skill, weight, target, demonstrated_level nullable, contribution, disposition, evidence ordinals, gap_code and optional related tags. Never return internal IDs to employers. Return points_low, points_high, coverage, score nullable, cutoff_state and analysis_status separately. Level 0 gets a reviewed basis and correction link. For strength sort level descending, independent count descending then canonical ID ascending. Show a strength only from actually shared evidence. Achievement distinctions require authoritative credential or organizer evidence, candidate permission and explicit release. Omit percentages unless denominator and population are known.

Gate tests cover empty requirements, duplicate alias, mixed English/Hindi, negation, locked impossible weights, repeated contextual headings, malicious JD, stale role revision, unknowns versus explicit zero, partial comparison, no-claim analysis, withdrawal, identity and popularity invariance, duplicated events and a complete role reweight. Verify the 216 example combinations of unknown and levels 0–4 across three criteria and all subsets of disclosures.
