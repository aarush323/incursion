# Collection research and live integrations

Background only. [Module 01](01-collection.md) controls v1 scope and privacy. Provider limits must be rechecked before live release.

## Module 02 reminder — claim-driven investigation

Revisit this résumé claim during validation: “Built a distributed caching system using Redis that reduced API latency by 40%.”

Decompose it into independent questions. What did the candidate contribute? Was Redis used in the actual cache path? What shows the cache was distributed? Do comparable before-and-after benchmarks support a 40% reduction for the same latency metric and workload? Link each answer to observations and preserve uncertainty separately. Jev can help interpret ambiguous architecture evidence. Compute the percentage in code. A merge alone cannot establish the improvement. This investigation never limits baseline collection.

Inspiration: [Sharp or Larp overview and selective inspection](https://github.com/pikstyle/sharp-or-larp/blob/52345fe/worker/github.ts), [Larp Detector question design](https://github.com/sxeptical/larp-detector/blob/356b032/lib/questions.js) and [versioned composition](https://github.com/sxeptical/larp-detector/blob/356b032/lib/verdict.js). No code copied. Profile aesthetics, stars, AI tooling and inaccessible links are excluded as negative signals.

## Module boundaries

1. Collection (this decision) produces scoped observations and explicit gaps.
2. Evidence validation and human review decide which claims have support.
3. Skill interpretation and role views explain supported claims.
4. Issuance, verification and disclosure control what is shared.
5. Candidate and employer interfaces display results. Evaluation tests each boundary.

## Platform coverage and operating limits

Estimates for live integrations. These are documented constraints, not measured uptime. Use runtime headers and provider responses over hardcoded values. Fixture runs have no network dependencies.

| Source | One-action read strategy | Reliability boundary |
| --- | --- | --- |
| Rings | Replay every consented event, task and workflow outcome from the synthetic inbox. | Sponsor export and event identifiers unconfirmed. No assumed access to edits, idle time or terminals. |
| [GitHub](https://docs.github.com/en/rest/using-the-rest-api/rate-limits-for-the-rest-api) | Group repo and PR metadata in GraphQL, page nested lists independently, fetch reviews and checks by revision. | REST typically 60/hour anonymous or 5,000/hour authenticated per user. GraphQL has [separate point limits](https://docs.github.com/en/graphql/overview/rate-limits-and-query-limits-for-the-graphql-api). Private and truncated data remain gaps. |
| [GitLab.com](https://docs.gitlab.com/user/gitlab_com/rate_limits/) | Page scoped projects, merge requests, approvals and pipeline states. | Plan, group and endpoint limits vary. Self-hosted settings differ. |
| [Codeforces](https://codeforces.com/apiHelp) | Page user.status until the window is covered, fetch user.rating separately, derive aggregates locally. | One request per two seconds. Detect FAILED responses even on HTTP success. |
| [AtCoder Problems](https://github.com/kenkoooo/AtCoderProblems/blob/main/doc/api.md) | Page mirror submissions by time and join shared problem metadata. | Wait more than one second between calls. Mirror lag and estimated difficulty. |
| LeetCode and CodeChef | Import candidate-provided material in the same run. | No dependable automated history path selected. See CP section. |
| [Kaggle](https://www.kaggle.com/docs/api) | Enumerate authorized notebooks and selected versions. Fetch competition results separately when accessible. | Dynamic throttling. Private scores and parent versions may be inaccessible. |
| [Hugging Face](https://huggingface.co/docs/hub/en/rate-limits) | List repos by author and type, request expanded metadata and read revision history. | API bucket currently 500 anonymous per IP or 1,000 free per user per five minutes, subject to change. Separate file and page limits. |
| Credentials, hackathons, personal sites | Parse supplied artifacts locally. Group references by issuer and deduplicate IDs. | No universal verification endpoint. Unknown issuers, private records and unsupported pages need review. |

## Source selection

| Source | Collect | Access decision and limits |
| --- | --- | --- |
| [Rings](https://www.thepainsparccompany.com/rings) | Session and task references, event times, workflow outcome, recovery sequence when observable | Required. Synthetic replay first. No confirmed public export contract. Keep simulator fields separate from sponsor fields. |
| [GitHub](https://docs.github.com/en/rest/pulls/pulls) | Selected PR, merge state, review outcome, commit references and timestamps, linked check results where available | First optional project source. A merged change is more useful than a contribution count. A repository-wide test badge cannot establish the candidate's change passed. |
| [Codeforces](https://codeforces.com/apiHelp/methods) | Submission time, problem reference, verdict, available difficulty and tags, contest result | First optional algorithms source. Missing attempts or ratings stay unknown. |
| [PyPI attestations](https://docs.pypi.org/attestations/) | Selected distribution digest, attesting workflow, repository and version if available | Best extra source for a package author. Establishes a publishing link. Individual contribution needs separate evidence. |
| [CLIST](https://github.com/aropan/clist) | Contest standings and rating context | Investigate only when cross-platform contest coverage is needed. No assumption of full attempt history. |
| [Hugging Face Hub](https://huggingface.co/docs/huggingface_hub/main/en/package_reference/hf_api) | Selected model card, revision history, evaluation metadata if published | First ML option. Label self-reported metrics. Skip weights and datasets. |
| [Kaggle CLI](https://github.com/Kaggle/kaggle-cli/blob/main/skills/references/kernels.md) | Selected notebook and metadata, ideally a supplied export | Compare only when a baseline is available. No assumed access to private standings, complete lineage or all versions. Never execute notebooks. |
| [Open Badges 3](https://standards.1edtech.org/open-badges/specifications/standards/v3p0) | Issuer, achievement, proof and status where available | Prefer a candidate-supplied verifiable credential. A PDF or issuer URL alone remains a supporting claim. |
| [LeetCode](https://leetcode.com/terms/) | Profile link for review, optional pasted stats or linked solution repo | Terms forbid scraping. Exclude unofficial scraper wrappers. |

Prefer candidate-selected links and exports. Avoid searching for other accounts by name or correlating handles without permission. Follow [GitHub API terms](https://docs.github.com/en/site-policy/github-terms/github-terms-of-service#h-api-terms) before any future live integration. No bulk candidate discovery.

## Project adapter detail

Apply this mapping to every PR in the confirmed scope. Keep the base and head revisions, [review state and reviewed revision](https://docs.github.com/en/rest/pulls/reviews), [commit references](https://docs.github.com/en/rest/commits/commits), merge outcome and [check conclusions](https://docs.github.com/en/rest/checks/runs) on the corresponding revision. A review of an earlier revision stays attached to that revision. Missing checks are unknown. Mark truncated comparisons partial. Skip emails, review bodies, patches and clones by default.

[GitLab merge requests](https://docs.gitlab.com/api/merge_requests/) can later emit the same observation kinds with separate [approval records](https://docs.gitlab.com/api/merge_request_approvals/). Keep [PyDriller](https://github.com/ishepard/pydriller) optional for a specific consented history question. Avoid public archive backfills.

## Competitive programming adapter

For live integrations, use one submission schema across platforms. Begin with synthetic [Codeforces submissions and rating history](https://codeforces.com/apiHelp/methods). Keep an opaque submission reference, contest and problem references, timestamp, verdict, language, available difficulty and tags. Keep rating changes as separate contest events. Compute solved counts from distinct accepted problems within the collected window. Do not infer solve duration from submission times or treat a skipped verdict as proof of copying.

| Platform | Decision | Limitation |
| --- | --- | --- |
| Codeforces | First CP adapter. Model user.status and user.rating. | Public activity alone does not establish account control. Respect [API limits](https://codeforces.com/apiHelp) for future authorized reads. |
| AtCoder | Optional [AtCoder Problems](https://github.com/kenkoooo/AtCoderProblems/blob/main/doc/api.md) mirror. | Label mirrored data and estimated difficulty. Missing history stays unknown. |
| [LeetCode](https://leetcode.com/terms/) and [CodeChef](https://www.codechef.com/terms) | No scraping or scraper wrappers. Support candidate-provided claims without assuming a bulk export exists. | Self-reported unless independently verified. |
| [StopStalk](https://stopstalk.com/faq) and CLIST | No runtime dependency. | Aggregated copies of the same submission do not count as independent corroboration. |

Keep acquisition method (fixture, export, API) separate from source authority (platform, mirror, self-report) and account ownership (unknown, confirmed). A fixture simulating an official response must always display as synthetic.

## LeetCode without an export dependency

No confirmed official one-click history export. Accept a profile URL as a reference for human review without fetching it. For instant feedback, accept optional pasted counts or a cropped screenshot and ask the candidate to confirm extracted fields before discarding the image. Label values self-reported. Separately, reuse the GitHub adapter on an existing candidate-selected solutions repository, including [LeetHub](https://github.com/khizarrm/LeetHub) layouts. Deduplicate by problem identifier. Count distinct problems represented in the repository, never infer accepted verdicts, solve time or contest rating from commits. [alfa-leetcode-api](https://github.com/alfaarghya/alfa-leetcode-api) is an unofficial wrapper and a reference for synthetic field coverage only. Live automated access needs a permitted integration.

## Résumé and credential intake

1. Accept a synthetic PDF résumé. Extract PDF hyperlink annotations (including icon-only links) and visible URLs with PyMuPDF. Use OCR only for scanned pages. Normalize known provider links, retain meaningful identifiers, deduplicate and flag mismatched visible and embedded destinations. Pre-fill editable source cards. Fetch nothing until the candidate confirms the selected sources.
2. Accept a certificate PDF, image, credential ID, signed badge or verification link. Render PDF pages locally and decode QR codes with zxing-cpp. If unreadable, try embedded links and printed credential IDs. Use an issuer registry and candidate confirmation. Never send raw identity documents to a model.
3. Treat QR contents as untrusted data. Resolve only through a configured issuer route. Validate HTTPS host and destination on every redirect, block private network destinations and require an approved access method. Route proprietary QR payloads to the issuer's verifier. Never assume a working URL proves authenticity.
4. Compare the issuer record with the claimed credential, recipient, dates and status. Keep issuer confirmation, recipient binding and currency separate. A matching name alone is weak. Require stronger recipient evidence for a confirmed holder. Missing fields stay unknown. Keep identity checks private and purge uploads after extraction.
5. Test synthetic issuer responses for a valid match, copied QR belonging to another recipient, unreadable QR with usable ID, lookalike domain, expired credential, revoked credential and unavailable verifier. Failures to fetch go to review. No real personal data or live verification in demo mode.

Issuer routes include [AWS validation number](https://aws.amazon.com/certification/policies/general-information/), [Microsoft Learn share links](https://learn.microsoft.com/en-us/credentials/certifications/cred-share-validate), [DigiLocker secure QR](https://cdn.digilocker.gov.in/assets/img/circulars/Letter-to-All-State-Governments-UTs.pdf), Credly public badge links and signed Open Badges. Treat a hackathon project listing as evidence of submission only. Require organizer confirmation for a win.

## ML source detail

Use [Hugging Face evaluation records](https://huggingface.co/docs/hub/eval-results) and Git revisions for selected projects. For [Kaggle](https://www.kaggle.com/docs/api), collect selected notebook versions and available parent references. Bind a competition score to a notebook version only with explicit linkage. Skip raw datasets, model weights and execution. Defer MLflow, OpenML and Zenodo until a claim needs them.
