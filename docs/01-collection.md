# Module 01 · Collection v1 implementation contract

This document supersedes earlier collection sketches. [Source research](01-source-research.md) records integration research and the Redis claim example for Module 02. [RP-4 pages 4 and 8–9](https://www.incursion.tech/ps/Incursion2027_Track1_Rogue_Protocol.pdf#page=8) define the demo boundary.

## 1. Deliverable and boundaries

One authenticated candidate action produces a private, versioned dataset across all selected sources. Collect the authorized window even without a résumé. A claim match never ends paging. Return gaps alongside data. No fraud labels, skill scores, role ranking, endorsements, disclosure or public endpoints here.

Build real read-only platform connectors in v1. Use one adapter per source with two server-selected transports. COLLECTION_MODE=live is the product path for authorized accounts outside the competition. COLLECTION_MODE=fixture is the offline RP-4 demo and CI path with generated data only. Reject missing or unknown mode. Clients cannot switch modes. Separate databases, keys and jobs across modes. Never substitute a fixture when a live call fails. Disable outbound network other than the isolated database in fixture mode.

### Required product integrations

| Adapter | Live acquisition | Completion criteria |
| --- | --- | --- |
| GitHub | GitHub REST for selected repositories, commits, PRs, reviews and check runs by revision. Follow Link pagination. | Keep revision linkage, partial visibility and review state. |
| GitLab | GitLab.com REST for selected projects, commits, merge requests, approvals and pipelines. Follow next-page headers. | Preserve missing approval permissions as gaps. |
| Codeforces | Public API user.status with from/count paging and user.rating. | Handle API-level throttling, paginate through approved window. |
| AtCoder | AtCoder Problems submissions by time cursor. | Label mirror authority. Deduplicate boundary events and report stalled coverage. |
| Hugging Face | huggingface_hub list models, datasets and Spaces by author, selected revision history and published evaluations. | No weights, datasets or arbitrary repository execution. |
| Kaggle | Official API for selected notebooks, versions and accessible competition results. | Preserve unavailable lineage and score linkage as gaps. |
| PyPI | Selected distribution release metadata and available provenance. | Record proof only when validated. Missing proof remains unknown. |
| Documents | Parse actual candidate-provided résumés, certificates and screenshots in live mode. | Support permitted issuer verification or explicit manual review. No implied universal verifier. |
| LeetCode and CodeChef | Candidate-supplied counts or approved imports and optional linked solution repository. | Self-report provenance. No automated history promised. |
| Rings | Import authorized session exports once sponsor format is available. | Until then expose unsupported in live mode. Synthetic events only in demo. |

Implement adapters/live.py with HTTPX for REST and official SDKs where specified. Use fixed provider endpoints and typed route parameters. Reject off-provider next links, disable automatic redirects and never attach credentials across hosts. Use the pacing and access notes in [source research](01-source-research.md). Require verified application authentication in live mode. Resolve candidate-authorized read-only provider credentials via a server secret store. Missing authorization yields a scoped gap. No private data requests without explicit permission.

Live resolution maps approved handles and paths to opaque random target IDs. Keep routing values and sensitive upstream cursors only in a separate encrypted, owner-scoped connector vault. Store references in application rows. Delete unused previews after 15 minutes and scope-bound entries on withdrawal or expiry. Only the matching provider receives the minimum necessary locator. Models, logs and evidence rows never receive these values. Use a keyed scope-specific HMAC of stable provider IDs mapped to UUIDs for live source references. Never hash names or emails as identity keys.

### Implementation sequence

Use Python 3.12 with uv, FastAPI, Pydantic v2 strict models, SQLModel with SQLAlchemy async sessions, psycopg 3, Alembic and PostgreSQL 18. Use LangGraph StateGraph for orchestration and pytest for tests. Pin resolved dependencies in uv.lock. One process running the API and a lifespan worker is enough for the demo. No external job queue, vector service or inference runtime required.

Create files under apps/api/app/collection in order. Each row must pass its gate before the next.

| Files | Deliverable | Gate |
| --- | --- | --- |
| contracts.py, privacy.py | Strict source-specific types, fixed vocabularies, clean outbound projection | Contract examples and forbidden-field tests |
| db.py, Alembic migration | Tables, indexes, RLS, uniqueness and deletion | Real PostgreSQL tests under non-owner role |
| intake.py, registry.py | Document parsing, candidate-only preview, allowed targets | No fetch, raw persistence or unsafe links |
| adapters/base.py, adapters/live.py, adapters/fixture.py, adapters/{rings,forge,cp,ml,credentials}.py | Live clients, generated response replay and shared mappings | Replay all sources and failures without network |
| service.py, graph.py, worker.py | Consent, run state, paging, checkpoint, join, purge | Crash, concurrent start and revocation tests |
| api.py, dependencies.py | Mount /v1/collection, scoped reads and error translation | API tests with two tenants and two candidates |
| decisions.py | Real provider adapter or explicit disabled state | Identical baseline on provider failure or malformed output |

Keep synthetic inputs in apps/api/tests/fixtures/collection. Use separate evaluation labels outside the adapter input. Generate OpenAPI from Pydantic. Never hand-maintain a second UI contract. Test with uv run pytest tests/collection from apps/api against a disposable migrated PostgreSQL database.

## 2. Private intake and consent

Use the [platform identity contract](00-platform.md). Inject the authenticated candidate principal. Production and demo both use real library sessions. Fixture inputs never bypass sign-in or authorization.

All IDs are server-generated UUIDv4 unless explicitly described. All times are offset-aware RFC3339 converted to UTC. Ranges are [from,to). Unknown is null, distinct from zero, empty and false. Reject client extras, invalid enum values, naive timestamps and reversed ranges. Responses use Cache-Control: no-store. Return {code,request_id} on errors. Strip FastAPI validation input, exception strings, URLs, filenames and raw values. Cross-owner or missing IDs return the same 404.

1. POST /intake multipart with kind=resume|certificate|cp_image and one file (synthetic only in fixture mode). 200 returns {suggestions:[{source,target_id,streams,warning}],claim_tags:[],claim_drafts:[],warnings:[]}. No persistent intake record. POST /resolve accepts {source,locator} for manual links or fixture aliases and returns the same structure. Neither endpoint enrolls sources. In fixture mode seed a candidate-scoped registry mapping synthetic handles, artifact paths and credential references to opaque target IDs and fixture sets. Only show aliases such as Project 1 in the UI, never echo the locator. Unknown targets get unsupported_target and no selectable ID.
2. POST /scopes accepts {from,to,expires_at,targets:[{target_id,streams:[...],confirmed_counts?}]}. Validate ownership, nonempty distinct target and stream lists, allowed stream/source combinations, to <= now and expires_at > now. Display the complete field list for each stream before approval. A stream is the smallest consent unit. Optional inference is a separate opt-in, false by default. Accept inference_allowed for evidence relevance and summary_allowed for reports, both optional booleans defaulting false. Also record purpose (personal or specific application), auto_analyze, application_id when applicable and approved reviewer access separately. Search and cohort sharing require later per-application approval. Return 201 {scope_id,version:1,expires_at}. Immutable scope. Changes require a new grant. Optional replaces_scope_id revokes the owned predecessor atomically when creating the replacement.
3. POST /batches with {scope_id} and mandatory Idempotency-Key UUID. Return 202 {batch_id,status,revision}. Same key and scope returns the original batch. Key reused for another scope returns 409. A second active batch for the same scope returns 409 active_batch. Expired or revoked scope returns 410 to owner. No partial start.
4. GET /batches/{id} returns the manifest below. GET /batches/{id}/observations?revision=N&after=UUID returns {items,next_after}. Sort by observation ID ascending, limit 100 per page, exclusive after, null next_after at end. Require a published revision, 409 if absent. Immutable membership per revision. GET does not invoke tools. Clients poll while running, display partial results and stop on terminal states.
5. POST /batches/{id}/resume with empty body wakes eligible retryable work only. 202 when queued, 409 if terminal, running or no retryable work, 429 plus Retry-After if provider reset is pending. DELETE /scopes/{id} is idempotent 204 for the owner. Immediately block all reads and writes on that scope and schedule deletion. Unknown or other owner returns 404.

### Parsing and sanitization

- Accept PDF for résumé, PDF/PNG/JPEG for certificate, PNG/JPEG for CP image. Validate extension, MIME, magic bytes and decoded format. Return 415 on mismatch, 422 for encrypted or malformed files. Proposed parser safety limits are 10 MiB, 20 pages, 20 megapixels per decoded image and 30 seconds per file. Return 413 for size/expansion and 422 for parser timeout. These isolate untrusted files and do not limit collection requests.
- Parse in an unprivileged network-disabled subprocess with no secrets, no shared writable directory and temporary memory-backed storage. Use pypdf for annotations/text, pypdfium2 for rendering, zxing-cpp for QR, Tesseract eng+hin for scanned pages. Missing OCR yields ocr_unavailable. Ignore scripts, macros, attached files and external resources. Clean on success, exception, cancellation and process restart. No document bytes or OCR text enter PostgreSQL, queues, inference or traces.
- Extract URI annotations and visible HTTPS links, including icon links. Normalize Unicode NFKC, remove control and bidi formatting characters from display text, reject them in locators. Parse with a URL library. Accept exact configured ASCII hosts and route patterns only. Reject credentials, IP literals, nonstandard ports, encoded separators, traversal and ambiguous destinations. Ignore fragments and tracking parameters. Reject secret-bearing links. QR payloads are inert. Visible-target mismatch requires manual selection. Deduplicate by registry target ID. Use the fixture registry only in fixture mode. No arbitrary HTTP reader.
- Parse skills with a fixed case-insensitive dictionary of whole tokens (redis, python, sql, testing, caching, graphs, ml). Return only recognized tags. Unknown text remains available only in the candidate's original file. Use Module 02 predicate grammar to return typed drafts in the intake response only. Confirm separately via /v1/claim-sets. For CP screenshots show parsed numeric counts privately for confirmation. For counts targets only, require confirmed_counts with the exact counts facts below and at least one non-null count. Use those numbers as the single self_report snapshot. Reject confirmed_counts for other targets. Include candidate-only proposed_counts in the intake preview for CP images. Never treat a screenshot as account verification.
- Do not try to make free text safe with a regex alone. Rebuild records from typed allowed fields. Discard unexpected source keys, recording only schema_drift. Reject invalid allowed values, including arbitrary strings masquerading as tags. Never store names, handles, exact links, school, email, phone, address, IDs printed on credentials, filenames, geolocation, bios, raw text, code, secrets or EXIF. Never derive identifiers from names or emails.

See [Module 02 signal extensions](02-analysis.md) for additional opt-in streams, GitLab parity and reach snapshots.

## 3. Adapter contract and data dictionary

Each adapter implements async read_page(target_id, stream, window, cursor) returning Page(records, next_cursor, exhausted, expected_count, gaps) or a typed failure. Cursor null means first page. Fixture pages are JSON files addressed by registry key and nonnegative integer page index, never a user path. Use one fixture transport, no separate baseline implementations. Scripts supply sequential page outcomes for replay tests. Every source must supply a success fixture and a restricted or incomplete fixture. Include genuine, padded and scripted synthetic Rings histories with different event patterns. No persona or expected verdict field in input.

Each page file is {records,next_cursor,exhausted,expected_count,gaps}. For failures use {error,retry_after_s} with error in rate_limited, timeout, upstream_error, denied, unavailable. A test-only scripted transport advances failure sequences per cursor. All fixture dates use UTC. Page paths are tests/fixtures/collection/<set UUID>/<stream>/<index>.json. Start at index 0. Reject conflicting exhausted and next_cursor values as truncated. Every target has a server-generated random UUID and maps to exactly one fixture set. Generate a registry at seed time with allowed HTTPS paths and test aliases. Resolve paths by exact registry lookup only. No regular expression fallback.

Fixture records contain event_key, artifact_key, occurred_at, facts and optional revision_key. Keys are fixture UUIDs. Convert all references to scope-specific UUIDs using UUIDv5 with the random scope UUID as namespace and typed fixture UUID as name. Use the same artifact namespace across sources only for explicit registry mappings. Never join on time, title or handle alone. No raw upstream key in stored facts. occurred_at is nullable for snapshot streams only. Attach snapshot data as of collection and label it snapshot, never infer an event inside the window. Ignore out-of-window events. Drop events missing required keys or time with invalid_record and count the loss.

Observation envelope: {id,source,stream,event_ref,artifact_ref,revision,occurred_at,collected_at,time_kind,origin,authority,ownership,schema_version,facts}. time_kind=event|snapshot, origin=fixture|api|import, authority=platform|mirror|self_report|issuer|session, ownership=unknown|confirmed, schema_version=1. Require a matching authenticated provider identity for live ownership or a synthetic assertion in fixture mode. A public URL is insufficient. revision is SHA-256 hex over canonical normalized facts, time, authority, ownership, mapped artifact and mapped upstream revision. Use sorted keys, compact UTF-8 JSON, no NaN or Infinity. Keep collected_at out of the hash. Generate id once per inserted revision.

For GitHub implement the [github-v2 extension](02a-github.md) alongside these base fields, including account discovery and target repository stars. Its version, nullable external flag and event-time rules supersede the v1 defaults for GitHub only. Each stream below is a closed facts object. All keys required. A question mark permits null, recorded as a field gap if requested but unavailable. UUID references are opaque. Counts and durations are nonnegative integers. Ratings are integers. Scores are finite decimals. Outcomes and tags are closed enums. No arbitrary dictionaries or dynamic string labels.

| Sources and authority | Stream | Allowed facts |
| --- | --- | --- |
| rings · session | sessions | session_ref, duration_s, active_s?, idle_s?, completed_tasks |
| rings · session | workflow | session_ref, task_ref, action (edit, run, test, workflow), result (pass, fail, complete, unknown), revision_ref? |
| github, gitlab · platform | projects (snapshot) | fork boolean, parent_ref?, languages[], has_tests?, has_ci? |
| github, gitlab · platform | commits | revision_ref, parent_refs[], committed_at, additions?, deletions?, changed_files?, test_files? |
| github, gitlab · platform | changes | change_ref, base_ref, head_ref, state (open, closed, merged), merge_ref?, external boolean |
| github, gitlab · platform | reviews | change_ref, revision_ref?, state (approved, requested_changes, commented, dismissed, unknown) |
| github, gitlab · platform | checks | revision_ref, result (pass, fail, skipped, cancelled, pending, unknown) |
| codeforces · platform, atcoder · mirror | submissions | problem_ref, contest_ref?, verdict (accepted, wrong, timeout, runtime, skipped, pending, other), language?, difficulty?, tags[], participant_kind?, team? |
| codeforces · platform | ratings | contest_ref, before?, after, rank? |
| leetcode, codechef · self_report | counts (snapshot) | easy?, medium?, hard?, solved?, rating? |
| kaggle, huggingface · platform | versions | revision_ref, parent_ref?, artifact_type (notebook, model, dataset, space), changed_cells?, training_marker?, candidate_author? |
| kaggle, huggingface · platform | metrics | revision_ref?, metric (accuracy, f1, loss, rank, other), value, context (public, private, reported, independent) |
| credential · issuer or self_report | credentials (snapshot) | issuer (aws, microsoft, credly, nptel, digilocker, open_badges, other), record (found, absent, unavailable), holder (bound, mismatch, unknown), validity (current, expired, revoked, unknown), proof (valid, invalid, unchecked) |
| hackathon · issuer or self_report | results | outcome (submitted, finalist, winner, unknown), organizer_confirmed boolean |
| pypi · platform | releases | version_ref, workflow_ref?, attestation (valid, invalid, unavailable) |

Use python, javascript, typescript, java, cpp, go, rust, sql, other for language. Tags use the skill dictionary plus dp, arrays, trees, math, other. Map unknown provider labels to other only where defined. Sort and deduplicate lists. Check active_s + idle_s <= duration_s when both known. Commit occurred_at is author time. Keep review and check revisions distinct across rebases. Missing checks, private scores and absent training markers remain unknown. A QR or matching name alone never sets bound. An unsigned certificate remains unchecked. A hackathon listing alone yields submitted. PyPI release provenance does not establish authorship. Unsupported personal sites, CLIST, StopStalk, MLflow, OpenML and Zenodo remain unsupported_target. Do not implement extra connectors.

## 4. Execution, storage and recovery

Graph: authorize → dispatch selected targets concurrently → read each selected stream sequentially per target → commit page → continue or yield → publish manifest. Order streams lexically. Independent target errors never cancel siblings. LangGraph carries only batch and run IDs. Use application PostgreSQL rows as the sole durable checkpoint. No duplicate graph payload store, prompt memory or tracing. Reconstruct the graph from pending rows at startup. Do not invoke inference from a page transaction.

Use UUID PKs, timestamptz, text with enum CHECKs, integer counters and JSONB only for validated bounded structures. Every candidate table includes non-null tenant_id and subject_id. Add a unique (tenant_id,subject_id,id) and composite owner foreign keys. Enforce same scope on membership joins. Cascade deletion from scope through all dependent data. Index owner + scope and foreign keys.

| Relation | Additional columns and constraints |
| --- | --- |
| consent_scope | version, targets JSONB, window_from, window_to, expires_at, inference_allowed, revoked_at nullable, created_at |
| batch | scope_id, idempotency_key, status, revision default 0, created_at. Unique owner + idempotency_key. Partial unique scope_id for queued, running, deferred |
| collection_run | scope_id, batch_id, target_id, source, stream, adapter_version, status, cursor nullable, seen_cursors JSONB, expected_count nullable, dropped_count, gaps JSONB, retry_at nullable, lease_until nullable, generation, updated_at. Unique batch_id + target_id + stream. Index status + retry_at |
| observation | scope_id, target_id plus envelope above. Unique scope_id + target_id + stream + event_ref + revision. Index scope_id + occurred_at and scope_id + artifact_ref |
| run_observation | scope_id, run_id, observation_id, first_revision. Unique run_id + observation_id |
| manifest | scope_id, batch_id, revision, body JSONB, created_at. Unique batch_id + revision. Append only |
| suggestion | scope_id, batch_id, revision, observation_id, skill, decision, model_config_version. Unique batch_id + revision + observation_id + skill + model_config_version. Optional, never changes observations |

Enable and FORCE [PostgreSQL row security](https://www.postgresql.org/docs/current/ddl-rowsecurity.html) on every table. Both USING and WITH CHECK match tenant and subject against transaction-local settings derived from the authenticated principal, with missing context denying access. Use bound parameters, separate migration role, non-owner app and worker roles without BYPASSRLS. Worker dispatch uses a separate jobs table containing only opaque owner, batch and schedule IDs, inaccessible to clients and the API read role. Enqueue through a scoped insert policy in the start transaction. Worker claims jobs via FOR UPDATE SKIP LOCKED then establishes transaction-local owner context. Expiry schedules a cleanup job even if no batch exists. Keep jobs outside candidate reads and delete completed entries. After purge retain only an owner-scoped revoked-ID tombstone until expiry. Repeated deletion returns 204 while the tombstone exists. Other purged resources return 404.

### Transaction and status rules

- Start inserts batch, revision 0 manifest, one queued run per selected target/stream and job atomically. Claim a run for 60 seconds, increment generation, then read outside the transaction. Renew every 20 seconds. On expired lease reclaim with a new generation. Reject commits with stale generation or cursor.
- Lock scope, batch and run in that order. Check owner, expiration, revocation and generation again. Upsert validated rows, add membership with first_revision = batch.revision + 1, update cursor and counts, increment batch revision and write manifest in one commit. Read membership where first_revision <= requested revision. Multiple changed versions of a logical event remain distinguishable. Count distinct event_ref per stream for coverage. Do not silently substitute previous batches.
- Manifest body: {batch_id,revision,status,synthetic:boolean (true only for fixture mode),from,to,as_of,streams:[{target_id,source,stream,status,observed_count,expected_count,dropped_count,gaps,retry_at}]}. Gaps are distinct sorted enum codes. Never infer a denominator. An old manifest retains its as_of and cannot be served after revocation or expiry.
- Run states: queued, running, deferred, complete, empty, partial, denied, failed. Exhausted and no gaps means complete or empty. Unexpected cursor repetition, missing cursor without exhaustion, schema drift, inaccessible fields or inconsistent expected count means partial. An invalid envelope with no readable page means failed. Permission denial stops the stream. Preserve prior allowed observations only while consent remains valid. No alternate tool can bypass denial.
- Gap codes: missing_field, invalid_record, schema_drift, truncated, cursor_stalled, count_mismatch, private, denied, unavailable, rate_limited, timeout, upstream_error, unsupported. On provider rate errors, including Codeforces FAILED call limit, defer to the later of reset and Retry-After. If neither is known, defer 60 seconds. Timeout and 5xx use exponential backoff starting at 1 second, capped at 60 seconds between attempts with jitter. No attempt quota. Never block sibling streams. Expired scope terminates retries. Use a fake clock in tests.
- Batch precedence: all queued → queued, any queued/running → running, any deferred → deferred, all complete/empty → complete, all denied/failed → failed, otherwise partial. Publish on every externally visible state transition. Completed streams never restart on resume.
- Lock the scope on revocation. Set revoked_at, invalidate leases, block reads including suggestions, cancel pending jobs and enqueue purge atomically. Purge data and derived records on the next worker tick (poll every second). Recheck expiry on every access even if the worker is offline. Remove tombstones at original expiry. Keep no raw uploads, provider caches or external traces. Do not claim deletion from backups without a separate retention policy.

## 5. Inference and data boundaries

Inference is provider-neutral. No mandated model, hosting location, open-weight family, endpoint or SDK. Accept an injected async decide(request) -> response implementation or None. Offline mode disables remote inference. Show disabled capabilities honestly. Never synthesize a model response. In live mode select the adapter and model by server configuration only. No silent provider fallback. No dependency on model-native tool calls. Jev is an optional decision adapter. pgvector belongs to Module 03. Module 01 makes no embedding requests.

Only after baseline publication and explicit opt-in may the decision adapter suggest a relationship between a skill tag and an observation. Use the intersection of candidate-approved skill tags and the fixed dictionary. POST /batches/{id}/suggestions accepts {revision,skills:[...]} as explicit candidate selection for a terminal complete or partial batch. Require inference_allowed and latest revision, otherwise return 403 or 409 respectively. Return 200 {items:[{observation_id,skill,decision}]} for resolved suggestions only, with an empty list when disabled. Build one request per selected skill and eligible observation pair from server-selected enum values. Map workflow test actions to test_run, other workflow actions to workflow, changes to change, reviews to review, checks to check, submissions to submission and notebook/model versions to their artifact type. Skip other streams. Map pass/fail/merged/accepted to passed/failed/merged/accepted, known review states to reviewed, missing results to unknown and remaining observations to observed. See [request schema](contracts/decision-request.schema.json) and [response schema](contracts/decision-response.schema.json). See [valid and invalid examples](contracts/decision-cases.json). If the pair cannot be expressed in that vocabulary, skip it. Keep the mapping to observation IDs in the caller. Never interpolate a document, identifier or raw error into a prompt. Use the fixed instruction “Decide whether this observation is relevant to the skill. Return only the specified JSON. If uncertain choose unknown.” The adapter receives no tools, files, system metadata or candidate identifier. Validate before dispatch and after parsing. Reject duplicate keys, extra fields, coercion, markdown and non-JSON. Missing adapter, failure or invalid output means unresolved. Recheck scope and revision before persisting. No result can trigger a fetch, change facts or count as verification.

| Destination | Allowed | Excluded |
| --- | --- | --- |
| Candidate preview | Confirmed routing choices, typed counts and tags | Raw document, echoed URL, unknown metadata |
| Private database | Typed observations, ownership keys, opaque references, operational state | Raw upstream payloads, profile handles, names, contact data, QR contents, access tokens |
| Any model including decision, vision and embedding providers | Only the decision request contract for this module | Free text, identifiers, URLs, exact timestamps, institution, unique awards, provider usernames, raw images, OCR, filenames, credentials |
| Logs and metrics | Random per-request trace ID, fixed event code, source enum, status, elapsed time and aggregate counts | Paths with IDs, query strings, bodies, cookies, SQL values, upstream errors, prompts, model responses, fixture labels |
| Employer or public | Nothing from this module | Entire private dataset and collection routes |

Use separate strict DTOs for the five destinations. Never serialize ORM rows directly. Disable access logs with raw paths, model tracing, SQL echo, request-body capture and debug exception pages. Environment secrets stay server-side and outside version control. Follow [OWASP logging](https://cheatsheetseries.owasp.org/cheatsheets/Logging_Cheat_Sheet.html) and [file upload guidance](https://cheatsheetseries.owasp.org/cheatsheets/File_Upload_Cheat_Sheet.html). Opaque IDs and activity patterns are still sensitive. Do not describe private records as anonymous.

## 6. Acceptance tests and handoff

Use an injectable test clock and generated UUIDs. Freeze snapshots for assertions. Tests compare normalized facts excluding generated IDs and ingestion timestamps. Offline CI must fail if any outbound network request occurs except the disposable database connection.

| Test | Required assertion |
| --- | --- |
| Happy path | Three persona fixtures, every supported source, manual entry and no-CV run. Identical baseline with claims present or absent. No labels in agent input. |
| Coverage | Empty versus denied versus partial remain distinct. Unknown count stays null. All pages returned despite early claim support. Equal timestamps do not merge unrelated events. |
| One action | Two simultaneous starts with same key resolve to one batch. Different active key conflicts. Duplicate page and crash after commit produce no duplicate revision facts. |
| Resume | Rate limit on page two leaves sibling complete. Resume after reset starts at page two. Stale lease and repeating cursor cannot mutate or loop. Old revision remains readable until withdrawal. |
| Source specifics | Prior-revision review, skipped verdict, private leaderboard, mirrored difficulty, missing training evidence, copied QR, unavailable issuer and revoked credential preserve distinct provenance and uncertainty. |
| Consent | Denied scope makes zero reads. Revoke during fetch, inference and retry. Late commits fail, stale snapshots disappear and purge removes dependent records. |
| Isolation | Cross-tenant, same-tenant different subject, employer, missing context and a reused pooled connection cannot read or insert another subject's data or trigger their jobs. |
| PII canaries | Put synthetic names, Hindi names, handles, phones, school, tokens and email in text, QR, metadata, URL, exception and unknown fields. Inspect database, logs, traces, model spy and response bytes. Zero canary matches. |
| Parser | Reject mismatched MIME, oversized files and malformed documents. Ignore embedded instructions, scripts and deceptive links. Clean temporary files on cancellation. |
| Model | Disabled, malformed, extra key, fabricated ID, prompt text and timeout yield identical collection results. Verify no model call without consent. |

Definition of done for implementation: commit migrations, generated OpenAPI, fixtures, adapter tests, privacy tests, test command output and a synthetic batch walkthrough. Passing schema examples alone does not establish runtime security or live API coverage.

### Live release gate

Fixture replay alone does not complete Module 01. Use generated input documents and records for offline integration tests, including pagination, denial, throttle and malformed data. Fixture replay tests ingestion only. No mocked connections qualify for acceptance. Separately run opt-in smoke tests outside the event with authorized test accounts. Verify real transport use, observed fields, provenance, paging, redaction and deletion. Publish per-connector pass, blocked or untested status. Never claim live support based on fixture success.

## 7. Contract reconciliation for all adapters

These decisions close the platform research questions. Treat updated non-GitHub facts as schema v2, including GitLab equivalent fields from [02A](02a-github.md). Preserve reading older observations with missing fields unknown. Hash schema and adapter versions into analysis inputs. Scope grants must enumerate any new stream explicitly before collection.

- Codeforces participant_kind is contest, practice, virtual, unofficial or unknown. Team is nullable boolean. Team entries stay visible as group outcomes. Do not transfer an individual rating or claim without an individual binding. Pending is a separate nonfinal state excluded from outcome counts until refresh creates a new observation revision.
- AtCoder difficulty is a nullable finite decimal with original sign and provider scale. Display rounding only. Codeforces native rating remains an integer. Missing or mirrored tags never become first-party verification.
- Preserve authorship on each ML revision as true, false or unknown. Account ownership alone is insufficient for organizational or team projects. Unknown actor remains context only. Parent pointers and benchmarks must match the relevant revision.
- No cross-candidate copy search. Optional artifact comparisons require explicit scoped inputs and authorized parent or licensed template. Code stays inside transient parser. Persist only structured deltas and aliases. Unsupported watcher metadata is missing, never inferred.
- Extend workflow facts with optional check_ref and sequence integer. Add optional activity facts with task_ref, session_ref, action_class (edit, terminal, workflow, transition), from_app and to_app (ide, terminal, docs, unknown), count. No raw window or interaction text.
- Scoped revision_membership stores change_ref, revision_ref and relation (included, squash, published); reach holds metric (stars, forks, likes, votes, views, downloads, derivatives, solved_count, participants), interval, measured_at and value; comparisons hold base_ref, head_ref, matched_tokens, eligible_tokens, changed_cells, excluded_count, method_version; benchmarks hold baseline_ref, observed_ref, metric (latency, throughput, accuracy, loss), unit (ms, per_second, fraction), statistic (mean, median, p95, p99), baseline, observed, baseline_workload_ref, observed_workload_ref, baseline_environment_ref and observed_environment_ref. See [analysis](02-analysis.md). Require paired data from the same approved artifact family.
- Skill anchors needing details absent from metadata use an optional typed assessment stream. Fields: task_ref, artifact_ref, revision_ref?, skill enum, action, result, basis (provider_event, controlled_test, adjudicated), independent_ref?, observation_refs[]. Only the server's source-specific rule or reviewer with relevant cited records may construct a basis. No client-authored skill levels, invented tests, simulated live streams or unconditional upgrades. Unsupported predicates remain unknown.
- Fixture replay must exercise the same provider-specific normalizers on source-shaped synthetic fields. The normalized envelope examples are boundary tests, not a shortcut from scenario label to report. Gate readiness separately for each actual live provider.
