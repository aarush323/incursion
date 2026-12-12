# Platform research · reliability, attribution and tests

Research input for [Module 01](01-collection.md). The contract wins on conflict. Checked against primary sources on 2026-12-13. Items marked **recheck** could not be confirmed from a primary source and must be verified before live release. GitHub and GitLab detail lives in [source research](01-source-research.md) and [02A](02a-github.md). This file adds only their ownership row.

## Cross-cutting findings

- A public handle never sets `ownership=confirmed`. Only Hugging Face, Kaggle, GitHub and GitLab expose a candidate-authenticated identity. Codeforces needs a signed-key or challenge check. AtCoder, LeetCode and CodeChef stay `unknown`.
- Account ownership, authorship and acceptance are separate claims. A platform can confirm the account without attributing an artifact to the candidate. Examples: a Hugging Face org repo, a Kaggle team, a Codeforces team or a PyPI project with several publishers.
- Codeforces, Hugging Face and the forges publish numeric limits. Everything else needs to be header-driven. Treat any 429 or `Retry-After` as `rate_limited` and follow the contract deferral rule.
- Never let `private` and `missing` collapse into one value when the provider can tell them apart. Hugging Face cannot tell them apart, so record `unavailable`.
- The closed facts lack fields that attribution needs. See [Open contract questions](#open-contract-questions).

| Source | Auth for ownership | Documented limit | Pagination | Live v1 verdict |
| --- | --- | --- | --- | --- |
| Rings | None. Sign-in is Google, GitHub or email code inside the app, with no external API | n/a | n/a | `unsupported`. Fixture only |
| Codeforces | Per-user apiKey and secret with signed calls | 1 call per 2 s. Exceeding it returns `FAILED` with "Call limit exceeded" | `from` (1-based) and `count`, newest first | Build |
| AtCoder Problems | None. Unofficial mirror | Wait more than 1 s between calls | `from_second` cursor, up to 500 rows | Build, as `mirror` |
| Hugging Face | OAuth or user token, then `whoami` | 5-min windows. Anonymous 500 API calls, free 1,000, PRO 2,500 | Iterator from `huggingface_hub` | Build |
| Kaggle | Candidate API token | Undocumented. 429 with Retry-After | `--page-size` and `--page-token` on submissions | Build, narrow |
| PyPI | None needed. Provenance ties to a repository | Undocumented, CDN-cached | n/a | Build |
| Open Badges 3 | Signature, plus recipient identifier match | n/a | n/a | Build the local verifier |
| AWS, Microsoft, Credly, NPTEL, DigiLocker | Issuer page or partner onboarding | n/a | n/a | Manual review |
| LeetCode, CodeChef | None | Scraping forbidden by LeetCode terms | n/a | `self_report` only |

## Rings (required, synthetic in demo)

**Primary sources:**
- [Product page](https://www.thepainsparccompany.com/rings) and its privacy notes.
- RP-4 pages 7–8: Rings is "a Windows desktop application", with "documentation shared before the hackathon".
- RP-4 requires synthetic logs for "at least three personas: a genuine worker, a padded profile and a scripted fake" and "No real personal data".

**Findings:**
- Rings is a Windows 11 shell in invite-only beta. Data stays local and it sends no telemetry. It has no public API, export schema, session or task ID, idle or active time, or test outcome.
- The optional local `study_log.jsonl` records:
  - foreground programs and times
  - file extensions opened
  - moves and renames in user folders
  - workspace switches

  It does not record the screen, keystrokes, typed text, clipboard or window titles. Entries auto-delete after 30 days. It is unsigned and user-editable, so it is at most `self_report`.
- None of `study_log` maps to `completed_tasks`, `action` or `result`. Do not build an importer from it.
- An opt-in `beta_packet.json` of aggregate counts exists from day 14. It is too coarse for the `workflow` facts.
- **Recheck:** the sponsor documentation promised in RP-4. Until a signed export exists, keep live mode at `unsupported`.

**Attribution:** in fixture mode use a synthetic ownership assertion. A future live import needs a sponsor-signed export bound to the authenticated Rings identity. An unsigned file stays `self_report`, and its `session_ref` must never be treated as tamper-evident.

**Persona fixtures:** no persona label goes in the input. Every signal must be derivable from the contract facts.

| Pattern | Genuine worker | Padded profile | Scripted fake |
| --- | --- | --- | --- |
| `active_s / duration_s` | 0.5–0.85, varying by session | Under 0.3. Long sessions with high `idle_s` | Above 0.95 |
| `completed_tasks` per active hour | Moderate, varying | Low despite long duration | High and constant |
| Workflow sequence | edit → run → test fail → edit → test pass, with recoveries | Sparse, repeated `complete` with no test | Identical action order every session |
| Inter-event gaps | Irregular, heavy-tailed | Large idle blocks | Near-constant cadence, low variance |
| `revision_ref` | Changes between test attempts | Rare | Repeated, or present with no prior edit |

**Edge fixtures:**
- `active_s + idle_s > duration_s` gives `invalid_record`.
- A null `active_s` stays unknown.
- A session spanning the window boundary is excluded by `occurred_at`.
- A duplicated `event_key` with changed facts yields two revisions.
- A clock-skewed event in the future is dropped.

## Codeforces (platform)

**Primary sources:** [apiHelp](https://codeforces.com/apiHelp) and [methods](https://codeforces.com/apiHelp/methods). Field names below come from live sample responses.

**Access:**
- Every response is `{status: "OK"|"FAILED", comment?, result?}`. A `FAILED` can arrive with HTTP 200, so check `status`, not the HTTP code.
- The limit is "at most 1 time per two seconds". Exceeding it returns `FAILED` with "Call limit exceeded".
- Authorized calls add `apiKey` and `time` (within 5 minutes). They also add `apiSig` = 6 random characters + `sha512Hex("<rand>/<method>?<sorted params>#<secret>")`. Without a key you get public data only.

**Streams:**
- `user.status(handle, from, count)` returns Submissions in decreasing `id` order. Page until `creationTimeSeconds < window.from`. New submissions shift offsets mid-paging, so overlap pages by a few rows and dedupe by `id`.
- `user.rating(handle)` returns all RatingChanges in one response.
- `user.info(handles, checkHistoricHandles=true)` resolves renamed handles. Store the resolved handle only in the vault.

**Mapping:**

| Contract fact | Upstream field |
| --- | --- |
| `problem_ref` | HMAC of (`problem.contestId`, `problem.index`) |
| `contest_ref` | `contestId`. Null for problemset-only |
| `difficulty` | `problem.rating`. Often absent |
| `tags` | `problem.tags` through the dictionary: `dp`, `math`, `trees`, `graphs`; anything else becomes `other` |
| `language` | `programmingLanguage` by prefix: GNU C++ or Clang → `cpp`, Python or PyPy → `python`, Java → `java`, Go → `go`, Rust → `rust`, JavaScript or Node.js → `javascript`; anything else becomes `other` |
| `occurred_at` | `creationTimeSeconds` |
| ratings | `contestId`, `oldRating` → `before`, `newRating` → `after`, `rank`, and `ratingUpdateTimeSeconds` as event time |

**Verdict mapping (recheck the enum):** the objects page returned a Cloudflare 403 during research.

| Upstream verdict | Contract verdict |
| --- | --- |
| `OK` | accepted |
| `WRONG_ANSWER`, `PRESENTATION_ERROR`, `PARTIAL`, `CHALLENGED` | wrong |
| `TIME_LIMIT_EXCEEDED`, `IDLENESS_LIMIT_EXCEEDED` | timeout |
| `RUNTIME_ERROR`, `MEMORY_LIMIT_EXCEEDED` | runtime |
| `SKIPPED` | skipped |
| `COMPILATION_ERROR`, `FAILED`, `CRASHED`, `SECURITY_VIOLATED`, `INPUT_PREPARATION_CRASHED`, `REJECTED` | other |
| `TESTING` or absent | Not final. Skip, mark the stream `partial`, and re-read on resume |

**Attribution:**
- Codeforces has no OAuth. Option A: the candidate places a key in the vault, and a signed authorized call identifies the key owner. `user.status` with `includeSources=true` is "only for own account". Request `count=1` and discard the source immediately, because code must never be stored. **Recheck** the response when the key owner differs from the handle.
- Option B is a challenge: within a server-chosen 15-minute window, submit to a server-chosen problem in a server-chosen language, then observe that submission. It is weaker and visible on the profile.
- `author.members` can hold several handles for team submissions. `author.participantType` is one of `CONTESTANT`, `PRACTICE`, `VIRTUAL`, `MANAGER` or `OUT_OF_COMPETITION`. The contract carries neither field.

**Tests:**
- `FAILED` with HTTP 200 and "Call limit exceeded" defers 60 s.
- A stale `time` produces `FAILED`, which maps to `denied`.
- An offset shift across pages yields no duplicate rows.
- A `TESTING` verdict.
- A missing `problem.rating` leaves `difficulty` null.
- A renamed handle.
- An empty rating history means `empty`, not `failed`.
- An unknown verdict string maps to `other` and records `schema_drift`.

## AtCoder via AtCoder Problems (mirror)

**Primary source:** the unofficial [AtCoder Problems API doc](https://github.com/kenkoooo/AtCoderProblems/blob/master/doc/api.md). It says "Please sleep for more than 1 second between accesses" and warns that APIs may be deprecated.

**Stream:** `/atcoder-api/v3/user/submissions?user=<id>&from_second=<epoch>` returns up to 500 rows. Fields: `id`, `epoch_second`, `problem_id`, `contest_id`, `user_id`, `language`, `point`, `length`, `result`, `execution_time`. The next cursor is the last `epoch_second`, which is inclusive, so dedupe by `id`. If 500 rows share one second, the cursor cannot advance, which is `cursor_stalled`.

**Mapping:**

| Contract fact | Upstream source |
| --- | --- |
| verdict | `result`: `AC` → accepted, `WA` → wrong, `TLE` → timeout, `RE`/`MLE`/`OLE` → runtime, `CE`/`IE` → other. `WJ`, `WR` and judging states are not final |
| `difficulty` | `problem-models.json[problem_id].difficulty`. This is a raw IRT value that can be negative and is missing for some problems. Use null when `is_experimental` is true |
| `tags` | `[]`. AtCoder has none |
| `point` | Do not map. AHC heuristic scores are huge floats, not correctness |

**Attribution:** AtCoder has no API or OAuth, so ownership is always `unknown` and authority is `mirror`. Mirror lag makes the window tail `partial` when the newest row is older than `window.to`.

**Tests:**
- 500 rows in a single second.
- A `WJ` row that later becomes `AC` in a second batch, giving two revisions.
- A problem with no model.
- A negative difficulty.
- A 404 for an unknown user, which is `unavailable`.
- A removed endpoint (HTTP 404 on the path), which is `upstream_error` plus `schema_drift`.

## LeetCode and CodeChef (self_report)

[LeetCode terms](https://leetcode.com/terms/) forbid scraping. No official history API was found for either platform. **Recheck** CodeChef's developer API status before claiming otherwise.

Use confirmed `counts` from the candidate: `easy`, `medium`, `hard`, `solved`, `rating`. Optionally add a consented solutions repository through the GitHub adapter. Count distinct problem IDs from paths and never infer a verdict.

**Tests:**
- The screenshot OCR count differs from the confirmed count. The confirmed value wins and the source is labelled `self_report`.
- All counts null is rejected.
- A negative count gives 422.

## Hugging Face (platform)

**Primary sources:** [rate limits](https://huggingface.co/docs/hub/en/rate-limits), [HfApi reference](https://huggingface.co/docs/huggingface_hub/main/en/package_reference/hf_api), [eval results](https://huggingface.co/docs/hub/eval-results) and [OAuth](https://huggingface.co/docs/hub/en/oauth).

**Limits:** three buckets per 5-minute fixed window.

| Tier | API | Resolvers | Pages |
| --- | --- | --- | --- |
| Anonymous (per IP) | 500 | 3,000 | 100 |
| Free | 1,000 | 5,000 | 200 |
| PRO | 2,500 | 12,000 | 400 |

- Read the `RateLimit: "api";r=<remaining>;t=<seconds>` and `RateLimit-Policy` headers.
- `huggingface_hub` 1.2.0+ retries 429s on paginated lists. Disable that, or count those retries, so deferral stays in the run state.
- `whoami` is "heavily rate-limited". Call it once per grant and cache the result.

**Streams:**
- `list_models` / `list_datasets` / `list_spaces(author=…, expand=[…])`. `expand` cannot be combined with `full`, `cardData` or `fetch_config`.
- `list_repo_commits(repo_id, repo_type)` returns newest first with `commit_id`, `authors` (a list of usernames), `created_at` and `title`. The initial commit is authored by `"system"`.
- `ModelInfo` metadata used: `sha`, `private`, `gated`, `disabled`, `last_modified`, `created_at` (floored at 2022-03-02 for older repos), `eval_results` and `model_index`.

**Mapping:**
- versions:
  - `revision_ref` comes from `commit_id`.
  - `parent_ref` is the next-older commit in the list. **Recheck** merges, because parents are not exposed.
  - `artifact_type` comes from the repo type.
  - `changed_cells` and `training_marker` are null.
- metrics come from `.eval_results/*.yaml`, with these fields:
  - `dataset.id`, `dataset.task_id`, `dataset.revision?`
  - `value`, `verifyToken?`, `date?`
  - `source{url,name?,user?}`, `notes?`
- Metric names map to `accuracy` or `f1`; anything else becomes `other`.
- `context` is `independent` only for a valid `verifyToken` (the "verified" badge, which means it ran in HF Jobs with inspect-ai). Otherwise it is `reported`.
- Exclude "community" results, which are open, unmerged PRs. `model_index` in the README is always `reported`.

**Attribution:**
- OAuth or token plus `whoami` confirms the account and its orgs.
- An org repo confirms membership, not authorship. Attribute versions only where `authors` contains the confirmed username.
- `RepositoryNotFoundError` covers private, missing and unauthorized alike, so record `unavailable`. `GatedRepoError` maps to `denied`.

**Tests:**
- A `RateLimit` header with `r=0;t=137` defers 137 s.
- A 429 inside the iterator.
- A system-authored first commit gets no attribution.
- An org repo where the candidate authored no commits.
- A gated repo.
- A deleted repo after scope approval.
- An eval YAML with an invalid `verifyToken` gives `reported`.
- An open community PR result is excluded.
- An `expand` combined with `cardData` is rejected client-side.

## Kaggle (platform, narrow)

**Primary sources:** [kaggle-cli repo and docs](https://github.com/Kaggle/kaggle-cli) and the [kernels reference](https://github.com/Kaggle/kaggle-cli/blob/main/skills/references/kernels.md). The kaggle.com/docs/api page renders only a JavaScript shell.

**Access:**
- Credentials come from `KAGGLE_API_TOKEN`, `~/.kaggle/access_token`, or the legacy `kaggle.json`, which holds a username and key. The CLI needs Python 3.11+.
- No read-only token scope is documented. Keep the token in the vault and call only list and status endpoints. **Recheck** scopes, and prefer a candidate export if none exist.
- No numeric limits are published. A 429 says "You have been rate limited. Wait a little while before retrying." and the client honours `Retry-After`.

**Fields:**
- competitions: `ref`, `deadline`, `category`, `reward`, `teamCount`, `userHasEntered`, `userRank`.
- submissions (own token only): `ref`, `fileName`, `date`, `description`, `status`, `publicScore`, `privateScore`, paged with `--page-size` and `--page-token`.
- leaderboard: `teamId`, `teamName`, `submissionDate`, `score`.
- kernels list: `ref`, `title`, `author`, `lastRunTime`, `totalVotes`.

**Gaps:**
- No call lists kernel versions. Status and logs cover only the latest run. Lineage is visible only via `--parent` children.
- So `versions` is a snapshot of the current version, and history is `partial`.
- `parent_ref` is null with `missing_field`.

**Mapping:**
- metrics: `publicScore` maps to `context=public` and `privateScore` to `private`, both with `metric=other`. The evaluation metric name is not in the listed fields.
- `userRank` maps to `metric=rank`.
- Never set `revision_ref` on a score. No field binds a submission to a notebook version.
- Team results remain team-level.

**Attribution:** use the authenticated token identity. `author` must equal it for kernels. A team rank does not establish individual contribution.

**Tests:**
- A submissions page token loops, giving `cursor_stalled`.
- A private score that is blank before the deadline stays null.
- A 429 with Retry-After.
- A kernel owned by another user is excluded.
- A token revoked mid-run gives `denied`.
- An unknown CSV column gives `schema_drift`.
- A team submission.

## PyPI (platform)

**Primary sources:** the [Integrity API](https://docs.pypi.org/api/integrity/), [attestations](https://docs.pypi.org/attestations/) and the [JSON API](https://docs.pypi.org/api/json/).

**Access:**
- `GET /integrity/<project>/<version>/<filename>/provenance` with `Accept: application/vnd.pypi.integrity.v1+json`.
- The response is `{version:1, attestation_bundles:[{publisher:{kind,repository,workflow,environment}, attestations:[…]}]}`.

| Status | Meaning | Gap |
| --- | --- | --- |
| 404 | No provenance | `unavailable` |
| 403 | Temporarily disabled | `unavailable` + `upstream_error` |
| 406 | Bad Accept header | Coding bug |

**Mapping:**
- `attestation=valid` only after verifying with `pypi-attestations` or Sigstore against the file's `sha256` from the JSON API. A failed verification is `invalid`.
- `workflow_ref` is an HMAC of `publisher.workflow`.
- Ignore the JSON `author` and `maintainer` fields: they are free text and PII.

**Attribution:**
- Provenance proves a file was built by a repository and workflow (Trusted Publishing). It does not prove who wrote it.
- Link the release to a candidate only when `publisher.repository` matches a consented, candidate-confirmed GitHub target.

**Tests:**
- A tampered digest gives `invalid`.
- No provenance.
- A 403.
- A publisher repository that is not in scope means no linkage.
- Several bundles, one valid and one not. **Recheck** how this should resolve.

## Credentials and documents (issuer or self_report)

| Issuer | Verification route | Mapping |
| --- | --- | --- |
| Open Badges 3 ([spec](https://www.imsglobal.org/spec/ob/v3p0/), §9.1 and §9.3) | Local, in order: (1) schema check, and `credentialSubject` has `id` or `identifier`; (2) verify the VC-JWT or Data Integrity proof (one valid proof suffices); (3) refresh once and only after the proof; (4) apply `BitstringStatusListEntry` revocation, `validFrom` and `validUntil` (`issuanceDate`/`expirationDate` in VC 1.1-style credentials); (5) recipient check | `proof` from step 2. `validity` from step 4. `holder=bound` only when a known identifier supplied out of band matches: hashed identifiers via `IdentityHash` with `identifier.salt`, plaintext by equality. Compute transiently and never store the identifier |
| Open Badges 2 / Credly export (**recheck**) | Hosted assertion fetched only through the configured route. `revoked`, `expires`, and `recipient{hashed,salt,identity}` | Same mapping. No live fetch outside the issuer registry |
| AWS ([policy](https://aws.amazon.com/certification/policies/general-information/)) | A "16-digit alphanumeric" validation number checked at the public verification page, or a digital badge. No API | Manual review. `holder` stays `unknown` because only a name is shown |
| Microsoft ([share and validate](https://learn.microsoft.com/en-us/credentials/certifications/cred-share-validate)) | Transcript share link. The profile must be public, and Private Mode hides all credentials. Retired credentials still show. Exams are not credentials | Manual review. A share link alone is a weak `holder` |
| NPTEL (**recheck**) | Printed URL or QR to an issuer-hosted e-certificate, through a configured route only | Manual review |
| DigiLocker (**recheck**) | Verification needs requester or partner onboarding. Secure QR signatures need issuer keys | v1 is `unsupported` outside manual review |
| Hackathon | Organizer confirmation only | A listing alone yields `submitted` |

**Tests:**
- An OB3 credential edited after signing gives `proof=invalid`. This doubles as RP-4's "edited card fails verification" demo.
- A valid signature with a revoked status bit.
- `validUntil` in the past.
- A hashed identity that does not match.
- A refresh service returning a different subject. Keep the original and record the mismatch.
- A VC 1.1 date field name.
- A QR copied from another recipient gives `holder=mismatch`.
- An unreadable QR with a usable printed ID.
- A lookalike issuer host is rejected.
- The verifier is unavailable, so the credential goes to review.

## GitHub and GitLab ownership row

Use GitHub OAuth or App user tokens and the stable numeric user ID. Use GitLab OAuth with `read_user` / `read_api` scopes. Limits, pagination and the PR rules are in [source research](01-source-research.md) and [02A](02a-github.md).

## Open contract questions

Historical questions. Resolved in [Module 01 section 7](01-collection.md#7-contract-reconciliation-for-all-adapters).

1. **Codeforces team and participation context:**
   - Option (a): add `participant_kind` and `team` to `submissions`.
   - Option (b): drop team rows with a counted `invalid_record`.
2. **Hugging Face commit authorship:** `versions` has no author field. Either filter to commits by the confirmed candidate, or add `candidate_author?`.
3. **Non-final verdicts:** there is no `pending` enum value. The proposed rule here is to skip the row and mark the stream `partial`.
4. **AtCoder difficulty:** raw values can be negative and fractional. Decide between rounding to an integer and nullable.
5. **Rings:** RP-4 implies a `copied work` signal, but Module 01 refs are scope-specific UUIDs. Cross-candidate copy detection therefore needs a separate consented artifact contract, as in [02A](02a-github.md).

## Release gate additions per connector

- **Mocked:** for each source, cover page drift, the throttle path, denial, malformed records and an unknown enum.
- **Opt-in smoke tests:**
  - Use a team-owned synthetic test account.
  - Do one read per stream.
  - Assert the field names in this file, so drift becomes a failed test rather than silent nulls.
- **Report:** `pass`, `blocked` or `untested` per connector.
  - Rings is `blocked` until sponsor docs arrive.
  - AWS, Microsoft, NPTEL and DigiLocker are `manual`.
