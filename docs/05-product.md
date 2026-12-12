# 05 · Product and visual direction for review

## First session

Start employers on Roles with a single Create role action. Paste a JD, confirm the editable skill rubric and preview the candidate invitation. Returning employers land on the last active role. Candidates arrive directly through an invitation and can preview the request before uploading anything. A public verification link opens without a dashboard or signup.

## Screens

- Role editor: JD on the left, linked skill rows on the right. Selecting a row highlights the source clause. Use an editable percentage column, lock controls, total and explicit publish. Collapse to sequential steps on phones.
- Candidate workspace: explain purpose, employer, requested data, retention and visibility. Offer résumé or manual entry. Show detected sources as editable rows, allow deselection, then collect. Report finished, incomplete and retryable sources in plain language. Preserve completed work after refresh.
- Evidence review: each demonstrated skill opens a timeline of claims, observations, counterevidence and limitations. Show a correction or request-review action. Missing work is labelled unknown. Reviewers see a focused queue with the unresolved question, alternatives and a recorded decision. Do not expose reviewer-private notes across employers.
- Sharing: preview exactly what an employer will see. Start blind. Candidate chooses fields, recipient and expiry. Provide a sharing history, revoke control and private improvement report. Explain that recipients can copy already seen data.
- Employer workspace: searchable opt-in list, skill filters, role version, coverage and comparable results. Expand a row into an evidence drawer. Partial evidence stays visible. Shortlisting can request identity, never reveal it. Hiring decisions remain manual.
- Verification: one compact shareable card, visible issuer, date, integrity status, skill evidence, limits, English/Hindi switch and field disclosure list. Invalid or revoked results replace trusted content. Keep the tamper demonstration in the isolated demo only.

## Visual language

Use the supplied Himalayan halftone print as art direction. Light warm paper #FAF8F2, white working surfaces, ink #122733, deep blue #124D70, hairlines #D9DEDA and sparse burnt orange #AC4027. Reserve green, amber and red for semantic state with text. Large landscape crop on the invitation, a narrow print strip on the credential and a small printed mark elsewhere. No texture behind text or tables.

Use a restrained serif for credential titles and a clean sans for controls and data. Support Devanagari and tabular numerals. One consistent outline icon family, clear labels, quiet focus states, modest radii, minimal shadows. Prefer a single structured workspace with generous whitespace over grids of floating panels. No emoji, glass effects, ornamental gradients or chat-first interface.

## Acceptance

Orchestrator inspects real browser flows at 390, 768 and 1440 px plus keyboard-only and 200% zoom. Test English and Hindi line wrapping, visible focus, accessible status announcements, reduced motion, empty/loading/error states and browser back/reload. Exercise separate candidate, reviewer and employer A/B sessions against the API and database. Verify hidden data is absent from browser responses, not merely hidden by styling. Time an unfamiliar verifier against the 60-second goal.

## Required workflows from the Excalidraw sketch

1. Employer table: pseudonymous application ID, overall score or incomplete range, coverage, MVP strength, distinctions, per-skill results and decision status. Filter by skill, required evidence and cutoff. Missing evidence gets its own state. One click opens the report. No name, institution or hidden-source filters.
2. Offer Approve, Waitlist and Reject as manual, reversible actions with actor, timestamp and history. Approve can start an identity request. Candidate consent remains independent.
3. Generate a real downloadable PDF from the authorized report in English or Hindi with embedded Devanagari support, issue date, role version, limitations and a verification QR. Never export hidden sections, private notes, internal IDs, document metadata or identity via the filename. Export is a snapshot. Explain that downloaded copies cannot be remotely withdrawn.
4. Employer previews candidate-visible feedback and deliberately sends it to the candidate's authenticated inbox. Persist delivery and display it in the candidate's private report history. No automatic sharing of internal notes. Candidate may request a correction or review.
5. Use a stable private passport ID and versioned assessment history, including post-interview outcomes, subject to retention and withdrawal. Use unrelated per-application IDs externally. Do not publish a cross-employer identifier.
6. Interview notes are private to authorized members of the hiring workspace. To share feedback across organizations, create a separate endorsement, show its exact content to the candidate and require explicit approval per recipient. Revocation prevents new reads. No searchable cross-employer notes.

### End-to-end release checks

Use separate authenticated candidate, reviewer and employer A/B browser contexts. Create a role from a JD, adjust priorities and cutoff, invite, connect an authorized source, collect, reload, inspect evidence, resolve review, sign, verify, export both languages, change decision, send feedback and revisit history. Assert B cannot read A's notes or disclosure by URL, network response or export. Confirm a changed signed field fails verification. Test withdrawal and persistence after worker restart. Run synthetic and authorized live journeys separately. Report unsupported integrations and never count a manual import as a live connection.

## Implementation contract · experience-v1

Working identity **Fieldmark**. Use the name as a reversible product string, never as a registered issuer or security identifier. Check name availability before public launch. One product, two entry points: “Build my passport” and “Review applicants”. A shared credential opens directly. “Fieldmark” in a demo never implies organizer endorsement. Preserve the supplied Himalayan halftone print as the visual reference. Confirm redistribution rights before shipping artwork. No copied vendor screens.

### Layout and visual acceptance

- Next.js App Router with server-loaded initial data, generated typed HTTP client, Tailwind tokens and Lucide outline icons. Use accessible headless primitives for dialogs and menus where needed. No second global server-data store. Use real URLs for tabs, selected application and version. Never encode candidate identity or arbitrary prompts in URLs. Server is authoritative for permissions and mutations.
- Desktop candidate canvas up to 1120 px, centered with a quiet masthead. Employer shell uses a compact 216 px sidebar, 56 px toolbar, 32 px content gutters and one primary work surface. Above 1280 px use a 440 px evidence drawer that can expand to a full route. 768–1199 px collapse navigation and use an overlay drawer. Below 768 px use full routes and one action bar. Wide tables become labelled rows with preserved order and focus. No clipped columns or horizontal page scrolling.
- Palette per visual direction. Body Geist Sans or a bundled equivalent at 15/22 px, table at 14/20, eyebrow 12/16, title 30/36. Serif reserved for passport masthead and large editorial headings. Use Noto Sans Devanagari with 1.5 line spacing and normal tracking. Bundle licensed fonts with fallbacks. No font-provider requests on verification. Use 4/8/12/16/24/32/48 spacing steps, 1 px dividers, 6 px control radius, 44 px touch targets, 16–20 px icons. Avoid icon-only actions without names or redundant borders. Use restrained focus and hover transitions, respect reduced motion.
- Passport: ink wordmark and short issue ref above a panoramic halftone band. Keep the artwork away from dense proofs and QR quiet zone. Left headline is strongest demonstrated capability or neutral “Work record” for unresolved evidence. Right side shows issuer, active status and two-language switch. Follow with approved work examples, a clearly divided evidence ledger and limitations. Mobile puts verification status before illustration. Avoid private identifiers in filenames, HTML, structured metadata and social previews.
- Employer: white tables and fine rules, dark navy actions. Use dot and target lanes for depth, number-labelled bars for coverage and chronological evidence lists. Keep artwork off analytic pages. A single burnt-orange accent can identify the selected view. Never signal assessment only by color. Use [WCAG 2.2 AA](https://www.w3.org/TR/WCAG22/) contrast and interaction checks, field labels, skip link, keyboard alternatives, no forced animation. Provide accessible labels for chart values, signed facts and QR link.
- Reference patterns: [Linear filters](https://linear.app/docs/filters) for precise lists, [Ashby](https://www.ashbyhq.com/) for recruiting workflows and [Infosys Springboard](https://www.infosys.com/about/springboard.html) for a learning-oriented audience. [Design research notes](ux-research.md) are inspiration only. Preserve a common data vocabulary across mobile, desktop, PDF and Hindi.

### Screen inventory

| Route | Primary task and success state | Non-happy behavior |
| --- | --- | --- |
| / and /sign-in | Choose personal passport or hiring workspace, return to intended trusted path | Reject open redirect, expired invitation explains how to request another |
| /join | Inspect purpose and expiry before login, redeem once | Generic unavailable for revoked, closed and wrong-account links |
| /passport | Own latest assessment, history, shares and pending requests | First use starts with “Add evidence”. No invented metrics |
| /passport/sources | Upload résumé or choose manual source. Review detected profiles and per-stream disclosure, window, retention and separate optional inference | Show unsupported, requires authorization, restricted, manual and connected distinctly |
| /passport/runs/{id} | Show observed records, active sources, provider waiting and real checkpoints | Preserve finished streams, show last update and resume. Never guess percent |
| /passport/assessments/{id} | Review claims, evidence, skill depth, strength and corrections. Switch private and audience previews | Missing evidence explains exactly what could substantiate the claim |
| /passport/share | Pick audience, fields and expiry. Confirm exact redacted view and issue | Disable positive endorsements during unresolved conflicts. Explain wallet loss |
| /passport/access | Review recipient, intent, fields and expiration. Narrow, deny or grant. Revoke | Expired request cannot be reused. Confirm withdrawal consequences |
| /passport/inbox | Candidate-visible feedback and review decisions | No recruiter-private notes, stale links recheck the share |
| /work/roles | Role list with open applications and last update | Empty state leads to New role |
| /work/roles/new | Paste JD or author manually, adjust required skills, level, weight and cutoff, review total and publish | Explain invalid weights inline, preserve locked rows, explicit retry without model |
| /work/roles/{version} | Blind application list, analytics, saved declarative view and assistant | Clear filters, show incomplete evidence, distinguish no authorized rows and suppressed cohort |
| /work/roles/{version}/applications/{alias} | Detail drawer or direct route with evidence, comparison, notes, feedback and history | Back restores filters/scroll. Revoked permissions remove content and caches |
| /work/reviews | Assigned queue ordered by created time then alias, question, competing facts and documented adjudication | Conflict reload preserves draft only while still authorized |
| /work/settings | Workspace membership, assignments, provider processing permissions and audit | Restricted actions absent and server-enforced |
| /verify/{handle} | Immediate issuer, status, limitations and approved proof in English or Hindi | Invalid, expired, replaced, unknown and revoked states from verifier only |
| /verify | Verify signed file in browser or open a known issuer link | No raw file upload, no auto-follow of unknown issuers |

### Journey details

Candidate preview separates what is collected, what stays private and what will be shared. Inference opt-ins are not preselected. Show account-control check separately from connection status. Use actual input source, time window, observed count, last attempt and per-stream gap. Never ask the user to re-enter completed data on an unrelated failure. Show the effect of removal on the proposed public view before signing. A standalone passport never requires a dummy role or organization. Show linked role assessments only to their intended audiences.

A hiring manager opens one role version at a time. First row of content shows role name, rubric version, Invite, Filters and a secondary Ask action. Display application counts and scoped aggregates only where permitted. Saved views persist the validated plan and version, never a snapshot of people. User changes a stage from a detailed application, checks a confirmation containing the alias, role and exact outcome, then receives a receipt with actor and time. Undo appends a compensating decision and never recalls information already sent. No bulk hiring actions.

The comparison view uses the [match map and assistant contract](05b-assistant.md). Explanations should answer “what was observed?”, “how did that change the result?” and “what remains uncertain?”. Start investigations at the requirement, then show the proof path. Offer a graph only when relationships add information beyond a timeline. In the graph distinguish observed edges, reviewed links and suggested associations by labels and line patterns. Never show private graph IDs or let a suggested edge masquerade as proof.

## Workspace API and storage

Use /v1 prefix and [platform conventions](00-platform.md). Browser receives the same business fields irrespective of desktop, mobile, language or export. Require explicit application authorization for each child. One application is scoped to exactly one published role version.

- GET /applications/{alias} returns {alias,role_version,stage,disclosure_revision,projection,allowed_actions,revision}. No direct link to private assessment ID. GET /applications/{alias}/events returns audience-filtered receipts, not private content or administrator-only fields. Separate candidate inbox and employer notes endpoints.
- POST /applications/{alias}/decisions {action,reason_code} accepts approve, waitlist, reject or reopen. Allowed from submitted or any other decided stage except identical action. Reopen moves to submitted. No action on draft, withdrawn or expired. Manager only. One row per decision, revision guard and idempotency. Reasons use a versioned business vocabulary. No generated hiring action or automatic external notification.
- GET and POST /applications/{alias}/notes allow assigned hiring team members only. POST receives {body}, plain text, 1–2,000 characters. Store separately encrypted. Escape for rendering. Never send to model, analytics, reviewer packet, PDF or candidate inbox. Author can delete own note through DELETE /notes/{id}. Other members cannot silently edit it.
- POST /applications/{alias}/feedback/preview {body,skill_ids} creates audience-limited preview. POST /applications/{alias}/feedback {preview_id,digest} after explicit send confirmation publishes once to GET /me/inbox. Preview expires after 10 minutes. No automatic sending from approval. Candidate can mark received messages read. Content is candidate-addressed text only. Feedback and interview notes have independent tables and permissions. No Gmail, Slack or outbound email required.
- POST /applications/{alias}/endorsements creates a separate proposed statement. Candidate sees exact text and intended recipient and can reject. Accepted sharing requires an expiring, revocable recipient-specific grant. No private note migration. Recipient has read-only access to the approved version. On withdrawal clear recipient view.
- POST /applications/{alias}/withdraw blocks the current application without destroying unrelated private passport history. Scope withdrawal is broader and governed by [trust](04-trust.md). Notes, feedback, grants, related search rows and derived caches follow source retirement. GET /me/history uses owner context only. An opaque generic receipt may survive if it cannot reveal identity or revoked evidence.
- Store decision_event, private_note, feedback_preview, inbox_message, endorsement and saved_view with scoped foreign keys, revisions and minimal audit events. Saved view per workspace user stores enum filters only. Disable materialized private response caching. On permission or application revision changes invalidate server query results and browser caches. Revalidate on focus and history restoration. Race with grant loss must clear content before redraw.

### Operational UX

Never present silent fallbacks as success. Show “No evidence received”, “Permission needed”, “Retry scheduled”, “Review needed” or “Service unavailable” according to actual state. Use stable skeleton dimensions only while waiting, polite live regions and clear retry paths. A source failure does not erase earlier successful reads. No long-running spin without text. No private state in browser history, URL fragments other than the short-lived invite exchange, console logs, telemetry or server-rendered shared shell. Hide inaccessible actions. Every visible action must have a tested effect.

### Delivery sequence

1. Typography, icon set, navigation, state primitives, locale and public verification layout.
2. Sign-in, role publication, invitation, private intake and run status.
3. Evidence review, correction, issue preview, wallet, grant and revocation.
4. Employer table, skill lanes, selected comparison, evidence timeline and review cases.
5. Read-only assistant, notes, decisions, feedback, history and exports.
6. Perform [release checks](06-release.md) as real user journeys. Include a cold first visit, slow refresh, clean browser profile, Android-sized layout, Hindi overflow, narrow PDF and keyboard-only pass. Inspect visual hierarchy and proof readability at every step before accepting a coder's handoff.

### Application handoff

POST /v1/applications/{alias}/submit {card_id,expected_projection_digest,search_allowed,cohort_allowed} is candidate-only and requires an active organization-bound credential matching the exact role, share and private owner. Both optional search purposes start false. Create the approved read projection atomically. No automatic transfer from a public credential. Submitted card selection supersedes the previous application projection only after explicit preview. Reject expired, mismatched or revoked versions. GET /v1/role-versions/{id}/applications is the assigned manual roster. It never discovers outside profiles. Show per-application facts only as shared. Analytics and assistant views are separately restricted by [05B](05b-assistant.md). Withdrawal of search consent alone invalidates the grouped result without cancelling the application. Never expose the missing consent reason in group results.
