# 02A · GitHub projects and open-source contributions

Design for implementation. [Module 01](01-collection.md) owns all network access. This module reads one consented batch revision. Produce a private report of project reach, attributable work and evidence gaps. Never assign a candidate a repository's popularity.

## Reference decisions

[Sharp or Larp discovery](https://github.com/pikstyle/sharp-or-larp/blob/52345fe4d1b88b2b0f0599bb23bff1d09774042e/worker/github.ts#L311-L317) requests 20 merged PR examples. Its [dossier](https://github.com/pikstyle/sharp-or-larp/blob/52345fe4d1b88b2b0f0599bb23bff1d09774042e/worker/dossier.ts#L203-L213) retains five by target stars and its [score](https://github.com/pikstyle/sharp-or-larp/blob/52345fe4d1b88b2b0f0599bb23bff1d09774042e/worker/score.ts#L129) uses 1,000 stars as a notable contribution signal. Keep target popularity and examples. Replace sampling with windowed discovery and avoid popularity thresholds in validation. Borrow the independent observable questions from [Larp Detector](https://github.com/sxeptical/larp-detector/blob/356b032cda4ef15a50e32c5e873777cbfa6a6172/lib/questions.js). No code copied.

## Collection extension · github-v2

Add optional GitHub account discovery to the consent UI with separate switches for owned public projects, authored public PRs, submitted public reviews and linked project details. Explicitly selected repositories still work alone. Discovery covers public metadata and the selected streams only. No implicit organization-wide or private access. Request separate approval for additional detail. Model no candidate input as a search query directly. Resolve the account to a stable provider ID and construct filters server-side.

1. Page public owned repos using the [repositories API](https://docs.github.com/en/rest/repos/repos). Include pinned and résumé-linked projects in their actual ownership category. Portfolio inventory is a snapshot. Do not exclude projects with no recent commits. Account control, repository ownership and contribution are separate assertions.
2. For external contributions discover merged PRs using [GitHub search](https://docs.github.com/en/rest/search/search) with is:pr, author and merged range. Separately discover authored PRs created during the window, and reviewed-by PRs updated since window start if reviews enabled. Hydrate [PR detail and files](https://docs.github.com/en/rest/pulls/pulls) and [reviews](https://docs.github.com/en/rest/pulls/reviews). Filter on actual event timestamps and stable actor IDs. A PR opened before the interval and merged inside it counts. Never infer merge from closed status. Review-only work remains separate.
3. Follow pagination for every stream. Split search intervals recursively at UTC midpoint before exceeding 1,000 results or on incomplete_results. Use overlapping inclusive provider boundaries, deduplicate stable IDs and enforce the exact half-open interval locally. If splitting down to a second cannot resolve gaps, return partial with truncated. Preserve missing data on inaccessible or deleted forks. Never assert exhaustive public history.
4. For a PR read base.repo.id as the receiving repository and head.repo.id as the source if available. Fetch repository detail once per distinct allowed ID per batch. Keep parent.id for immediate fork origin and source.id for network root. A merge into an intermediate fork earns credit there only. A separate root PR is required to claim root acceptance.
5. For each project read stargazers_count, forks_count, is_template, archived, pushed_at and license.spdx_id. Record collection time. Treat NOASSERTION or absent license as unknown. External public contributions with unknown license stay labelled public collaboration. Label OSS only when an OSI-approved license identifier is confirmed against a versioned allowlist. Do not fetch stargazer identities. Never substitute watchers or historical estimates. Keep private repository reach null.

### Closed facts extension

Apply only to GitHub with schema_version=2. GitLab adapts equivalent fields through [Module 02](02-analysis.md) with provider-specific availability. Load v1 with absent extension fields unknown. Every reference is mapped by Module 01. Map GitHub repository IDs within the same scope consistently across targets. All additions are subject to consent, including aggregate counts.

| Existing stream | Additional facts |
| --- | --- |
| projects | owner_kind (candidate, organization, other, unknown), root_ref?, stars?, forks?, template?, archived?, pushed_at?, license_class (osi, other, unknown) |
| commits | candidate_role (author, coauthor, other, unknown), bot?, merge_commit? |
| changes | destination_ref, source_ref?, candidate_author?, created_at, merged_at?, self_merged?, changed_files?, additions?, deletions?, areas[], files_complete boolean |
| reviews | candidate_reviewer?, reviewer_is_author?, bot?, submitted_at |
| checks | no additional fields. Join by repository and tested revision only |

Times are UTC, counts nonnegative integers. Use candidate IDs transiently inside the adapter. For GitHub changes the existing external flag means destination outside the candidate's personal namespace. Make it nullable when ownership is unknown. The change event time is merged_at for merged PRs, otherwise created_at. Keep parent_ref from v1. A non-fork has its own root_ref. Never expose names, URLs, file paths, PR titles, patch text, exact commit IDs or repo identifiers to models.

Classify changed paths transiently, case-insensitive, first match per file: generated or vendor directory and lockfiles → generated, tests directory or test file convention → tests, docs directory or markdown → docs, .github/workflows or build configuration → automation, recognized source extension → implementation, remaining → other. Store unique area enums only. Partial file lists must set files_complete=false. Code presence does not establish complexity. Do not execute or clone projects. Deeper originality comparisons need a separate consented artifact contract.

## Validation and aggregation

Implement pure functions in apps/api/app/validation/github/{normalize,attribute,aggregate,report}.py. Input is a frozen batch with source coverage. Reject expired scopes. Output is a derived, candidate-private view keyed by scope, batch revision and rule version github-v2. Recompute on demand. Never sum snapshots from separate runs.

- Group by stable repository ID across discovery and explicit targets. Select latest observation per logical event by collected_at, tie-break by observation ID. Keep references to underlying observations. Same event IDs with conflicting destination or author require review. Deduplicate PRs by destination and change_ref. Never count commit, PR, merge SHA and Rings event as four contributions.
- Owned originals: candidate-owned, explicitly non-fork projects. Show stars per project, observed star sum over distinct known originals, known/total coverage, forks, activity, archive/template flags, attributable non-merge commits and test/CI presence. Label the sum repository stars, never unique users. Zero is valid. All unknown yields null. Forks have their own section with their own counts. Pinned or organization projects do not establish ownership.
- External work: group authored merged changes by actual destination. Show destination stars once, merged PR count, distinct active months, area breakdown, non-author human reviews on the relevant revision and check outcomes. Separate self-merges, automated reviews, submitted reviews on others' PRs and unmerged proposals. Organization work can overlap employment. Do not infer independent community acceptance from owner mismatch alone.
- Account linkage unknown means display account-level observations only. Confirmed account control still cannot establish sole authorship. No evidence of copied work from fork status alone. A documentation fix receives documentation credit. A low-star original with sustained work remains eligible for display.
- Independent questions per change: Is the account linked? Did this account open the PR? Did the destination accept it? What changed? Was it reviewed independently? Did checks cover this revision? Answer yes, no or unknown with observation IDs. Missing review data is unknown. No need for Jev to calculate counts or attribute merges. Uncertain semantic claims go to Module 02 claim investigation.
- Default private list order: merged count descending for destinations, attributable commits descending for originals, then most recent activity, then opaque ID. Provide explicit most-starred sort, nulls last. Show the most-starred destination and most sustained contribution separately. Never multiply merged count by stars or apply a popularity bonus to skill, integrity or gaming risk.
- Blind employer cards omit exact counts, rare identifiers, URLs and names by default. With candidate approval share only a generalized reach band (0, 1–99, 100–999, 1k–9,999, 10k+, unknown) and work categories. Exact project links and counts require separate candidate disclosure. Exclude stars from model requests and semantic retrieval.

## Acceptance cases

| Synthetic input | Required result |
| --- | --- |
| Two merged PRs to a 42,000-star project from a 2-star fork | One destination at 42,000, two merges, personal fork at 2. No inherited stars |
| PR merged into a 12-star fork of a 90,000-star root | Accepted by the 12-star target only. Root shown as lineage only |
| Same owned 80-star repo pinned, linked and discovered, plus a zero-star repo | Two originals, sum 80, coverage 2/2 |
| 21st PR has highest-star target and two discovery ranges overlap | Include it once. A truncated range prevents a complete report |
| PR closed without merge, stale review, check on earlier SHA | No merge credit or current-revision check claim |
| Missing stars, private repo, unconfirmed account | Unknown counts remain null. No identity assertion |
| Documentation fix to famous project versus tested code in a new project | Different work categories. No automatic ranking by popularity |
| Replayed batch, changed stars on later refresh, revoked consent | Old view remains stable until withdrawal. New view shows new timestamp. Both inaccessible after withdrawal |
