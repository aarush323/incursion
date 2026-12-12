# 00 · Platform, identity and data ownership

Implementation contract. This plan authorizes no infrastructure changes. Read [HLD](rp4-architecture.md), [release plan](06-release.md) and [trust](04-trust.md). A candidate can create a standalone passport. An employer invitation adds a purpose and destination. It never transfers ownership of the candidate's account.

## Boundaries and layout

- apps/web: Next.js App Router, TypeScript strict, same-origin /api proxy to FastAPI, generated OpenAPI client. No second auth stack in Next. One HTTP client for credentials, CSRF, expected revision, request cancellation, typed errors and idempotency. No direct DB access or client-side privilege decisions.
- apps/api/app: main.py and settings.py, platform/{db,identity,permissions,events,errors}, collection, validation, scoring, trust, workspace, assistant, evaluation. Each domain owns its tables, migrations, router, service and DTOs. Only need separate files when responsibilities differ. Single worker command with persistent jobs, no in-memory queue as the system of record.
- infra: isolated PostgreSQL 18, AGE 1.7 and pgvector image, one migration role, separate app/worker roles. Verify compatibility before pinning image digest. SQL fallback cannot bypass RLS. API and worker use the same dependency lock and config version. Single proxy origin. Preserve the user's installed PostgreSQL. Dev binds loopback. Release requires HTTPS.
- Services communicate via direct typed functions inside transactions or committed outbox jobs. No public access between internal modules. Only the provider transport can access provider endpoints. Document extraction, inference, signing and UI have distinct privileges. Private keys never enter frontend builds. No Redis, hosted auth dependency, extra graph service or external analytics required.

## Authentication

Use [FastAPI Users](https://fastapi-users.github.io/fastapi-users/latest/configuration/authentication/strategies/database/) with SQLAlchemy adapter, cookie transport, DB access tokens and library password hashing. Use the maintained compatible dependency versions selected by a future dependency smoke test. Document the library's maintenance-mode risk in the lock review. No custom password cryptography. Email/password first, OAuth account linking is a separate connector flow. No implicit matching by email across providers.

- Authentication endpoints under /v1/auth. POST /register {email,password} creates an unprivileged account only. POST /login accepts OAuth2 password form with email as username. POST /logout revokes session. GET /me returns {account_alias,verified,active_workspace,capabilities,session_expires_at,locale}. Use library verification and recovery token flows with explicitly configured delivery. Uniform recovery responses. If delivery unavailable disable public registration/recovery in live deployments, report setup required. No plaintext test passwords in the repo. Offline synthetic demo uses an operator-created account per actor with real sign-in and independently revocable sessions. No role-switch query parameter.
- Require verified account before issue, disclosure, invitation acceptance or workspace creation. Require a fresh sign-in within 10 minutes for holder reset, identity disclosure, role assignment or account deletion. Session expires after 8 hours absolute with 30 minute idle timeout. Rotate at login and privilege change. Invalidate sessions at reset, membership removal from active org and deactivation. Validate membership on every request, including long-lived work.
- Host-only HttpOnly Secure SameSite=Lax production cookie, path /, no browser token storage. Loopback HTTP only in explicit development. Verify trusted origin and session-bound CSRF header for mutations, including logout. For pre-auth browser forms issue anonymous CSRF session first. Never put authentication tokens into logs. Use generic error messages and progressive server throttling on login/recovery. This is distinct from budget-free evidence collection.
- Use authenticated DB principal resolved from the session. Server selects membership on /v1/workspaces/{id}/activate after validation. Route IDs and client-supplied workspace choices never confer access. Missing session 401, unsupported capability 403, wrong owner or tenant 404. Enforce on downloads, search, list counts and nested paths too. See [OWASP authorization](https://cheatsheetseries.owasp.org/cheatsheets/Authorization_Cheat_Sheet.html).

## RBAC and object access

| Principal | May | Cannot |
| --- | --- | --- |
| Visitor | Read a valid published blind card with opaque link, status and public key | Enumerate cards or applications |
| Candidate | Own private profile, scopes, evidence, passports, grants, received feedback and corrections | See recruiter notes, other candidates or tenant analytics |
| Organization owner | Manage membership and policy, create roles and assign reviewers | Read any candidate vault, sign on a candidate's behalf or self-review |
| Hiring manager | Manage assigned roles, see opted-in applications, make manual decisions, send feedback, request identity | See other roles, unpublished evidence or unapproved identity |
| Recruiter | Read assigned disclosed rows and evidence, filter, create scoped notes and request review | Change role weights, final decision or access private evidence |
| Evidence reviewer | Read assigned minimized case packet, make reasoned finding | Access employer decisions, identity, other cases or own submission |
| Worker | Process authorized jobs with DB-scoped owner context and expiring lease | Interactive login or unscoped candidate queries |

No implicit owner bypass. Assign creator as manager for created roles. Multi-role users select context explicitly. Reject self-review and self-decision by stable account ID. Employer reviewer accounts cannot read a candidate's underlying raw scope. Candidate can withhold supporting facts and accept unknown status. Additional review detail needs purpose-specific consent. Revoking membership closes open presentation access immediately. No public employer directory of candidates.

## Data model

All business tables have id UUID, owner context, created_at, updated_at, revision integer. Opaque public aliases use independent cryptographic randomness. Use composite tenant/subject FKs, CHECK constraints and row security per [collection](01-collection.md). No raw personal information in evidence tables. Login identifiers exist only in identity. Human notes and feedback are isolated from evidence, scoring, models, analytics, exports and public links.

| Entity | Required keys and lifecycle |
| --- | --- |
| account, auth_session | Library-managed email, password digest, verified and active flags, creation and last-use times. Remove expired tokens |
| personal_space | One unique space per account. Owns candidate data across employers. Private passport ID never crosses into hiring tables |
| organization, membership | Membership unique by org and account, permission enum, active state and revision. Last owner cannot leave without replacement |
| role_assignment | Unique role, member, permission. Membership and role must belong to same org |
| role, role_version | Logical role plus immutable versions as in [scoring](03-scoring.md). Active version pointer updated with compare-and-swap |
| invitation | Random token digest, org, role version, purpose, expiration, status, redeemed_at. No email in URL |
| application | Role version, independent blind alias, disclosed projection ref, decision, updated_at. Private mapping to owner is held by sharing service. One per account and role version |
| application_share | Private bridge to immutable approved projection, audience, scope and expiration. Employer access through explicitly authorized read service only |
| audit_event | Event code, actor ref, object ref, tenant, timestamp, outcome, random request ID. Never store prompts, evidence, raw payloads, identity or note text |
| outbox | Tenant, job type, opaque object ID, immutable version, generation, eligible time and outcome. Unique job type/object/version per tenant |

Cross-tenant read follows membership → role assignment → application → active share → approved projection. Never change candidate RLS context based on an employer-supplied ID. Use a narrowly scoped read function that returns a projected DTO only, with explicit authorization and a fixed search path. Public verify uses a different read function with no employer context. Index assignment, role-version/status, due jobs and grant expiry. Tests use non-owner roles with FORCE RLS and exercise pooled connections.

## API conventions and lifecycle

All application paths in module specs start with /v1 on FastAPI. Browser calls /api/v1. Use RFC3339 UTC in APIs, Asia/Kolkata initial display zone and date plus timezone for events. Unknown is null. Accept-Language en or hi with en default. Return application/problem+json with code and request_id, optional typed field codes. Never echo submitted values. Strict request fields. Pagination uses signed opaque, filter-bound cursors and stable ID tie break except Module 01 observation paging. Reject altered cursors with 422. Changing filter resets paging.

Create 201, queued 202, read/update 200, delete 204. State changes use Idempotency-Key scoped by principal and operation. Same key and digest returns original resource after rechecking access. A different digest returns 409. Never cache disclosure bytes. Updates require If-Match revision, missing 428, stale 412 and UI reload/diff. Expired own resource 410. State conflict 409. Temporary unavailability 503 with retry info. Retryable reads never cause decisions. Lock scope before dependent objects. Recheck database wall clock before committing and before returning private results, including after model calls. No external request while holding a DB lock.

POST /workspaces {display_name} creates an org and owner membership. GET /workspaces lists own memberships. POST /workspaces/{id}/memberships creates a single-use membership invitation with permission; do not confuse with candidate invitations. POST /membership-invitations/redeem {token} needs fresh verified login and intended recipient binding. DELETE /workspaces/{id}/memberships/{member} cancels assignments and grants immediately. Audit all changes and keep identity and business invitation tokens separate.

Candidate application invitations are generated as copyable links. Use a random 256-bit token, digest persisted, fragment handed to client, remove fragment before network navigation, no referrer. GET landing never consumes the token. POST /invitations/inspect {token} returns authorized employer display name, role version, requested fields, purpose and expiry only. POST /invitations/redeem {token} atomically binds after preview to a verified candidate, never auto-consents or shares. Seven-day default validity. Already redeemed by same subject returns their application, by someone else returns generic unavailable. A closed role or superseded invitation cannot be redeemed. No automated outbound invitations.

## Retention and operational tests

Planning defaults pending deployment policy: scopes expire per grant, invitations seven days, unaccepted reveal requests seven days, application share no longer than scope, minimal non-content audit events 90 days. On withdrawal delete linked private and employer-derived data including notes and assistant results. Keep unlinkable revocation status only per Module 04. Backups encrypted with a documented purge horizon and deletion replay before restoring service. Account deletion revokes sessions and grants synchronously. No promise to retract downloaded documents.

Gate: exercise guest, candidate A/B, organization A/B, assigned and removed recruiter, reviewer of own submission, expired cookie, CSRF failure, duplicate invite, concurrent redemption, stale edit, logout, no-provider offline startup, cross-context browser navigation and restart. Validate one genuine library sign-in with cookie revocation and no queryable token, email or role in application logs.
