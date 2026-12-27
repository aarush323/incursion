"""Forge (GitHub / GitLab) live collection adapters.

Exposes async collect(source, locator, token=None, *, since=None, until=None)
returning {"observations": [...], "gaps": [...]} per the Module 01 envelope.

Privacy rules enforced here:
- Facts are closed typed objects only. No names, handles, URLs, titles,
  paths, raw text or upstream keys are ever stored.
- All revision references are opaque stable UUIDv5 IDs derived from upstream
  numeric IDs or SHAs. Raw SHAs never leave the adapter.
- Tokens are used only in Authorization headers, never logged or echoed.
- Ownership is confirmed only by an authenticated identity match against the
  target owner. A public URL is never sufficient.
"""

from __future__ import annotations

import hashlib
import json
import re
import uuid
from datetime import datetime, timezone
from typing import Any, Iterable, Literal

import httpx

__all__ = [
    "collect",
    "GapError",
    "StreamError",
    "forge_client",
    "fetch_json",
    "paginate",
    "build_observation",
    "parse_window",
    "parse_locator",
    "normalize_iso",
    "classify_paths",
    "derive_ref",
    "has_ci_paths",
    "classify_license",
    "map_language",
    "GAP_CODES",
]

# ---------------------------------------------------------------------------
# Fixed vocabularies
# ---------------------------------------------------------------------------

SOURCE_GITHUB = "github"
SOURCE_GITLAB = "gitlab"
SOURCES = (SOURCE_GITHUB, SOURCE_GITLAB)

GAP_CODES = (
    "missing_field",
    "invalid_record",
    "schema_drift",
    "truncated",
    "cursor_stalled",
    "count_mismatch",
    "private",
    "denied",
    "unavailable",
    "rate_limited",
    "timeout",
    "upstream_error",
    "unsupported",
)

LANGUAGES = ("python", "javascript", "typescript", "java", "cpp", "go", "rust", "sql", "other")
AREAS = ("generated", "tests", "docs", "automation", "implementation", "other")
OWNER_KINDS = ("candidate", "organization", "other", "unknown")
CHANGE_STATES = ("open", "closed", "merged")
REVIEW_STATES = ("approved", "requested_changes", "commented", "dismissed", "unknown")
CHECK_RESULTS = ("pass", "fail", "skipped", "cancelled", "pending", "unknown")
CANDIDATE_ROLES = ("author", "coauthor", "other", "unknown")
LICENSE_CLASSES = ("osi", "other", "unknown")

SCHEMA_VERSION = 2

# OSI-approved SPDX identifiers, snapshot list for license_class=osi checks.
# Versioned allowlist: updated only by explicit review, never inferred.
OSI_SPDX_ALLOWLIST_V1 = frozenset(
    {
        "0BSD", "AFL-3.0", "AGPL-3.0", "AGPL-3.0-only", "AGPL-3.0-or-later",
        "Apache-1.1", "Apache-2.0", "APSL-2.0", "Artistic-1.0", "Artistic-2.0",
        "BSD-2-Clause", "BSD-3-Clause", "BSD-3-Clause-Clear", "BSL-1.0",
        "BlueOak-1.0.0", "CECILL-2.1", "CDDL-1.0", "CPL-1.0", "EPL-1.0",
        "EPL-2.0", "EUPL-1.1", "EUPL-1.2", "GPL-2.0", "GPL-2.0-only",
        "GPL-2.0-or-later", "GPL-3.0", "GPL-3.0-only", "GPL-3.0-or-later",
        "ISC", "LGPL-2.1", "LGPL-2.1-only", "LGPL-2.1-or-later", "LGPL-3.0",
        "LGPL-3.0-only", "LGPL-3.0-or-later", "MIT", "MIT-0", "MPL-1.1",
        "MPL-2.0", "MS-PL", "MS-RL", "NCSA", "ODbL-1.0", "OFL-1.1",
        "OLDAP-2.8", "OSL-3.0", "PostgreSQL", "Python-2.0", "UPL-1.0",
        "Unlicense", "VSL-1.0", "W3C", "Zlib",
    }
)

_LANGUAGE_ALIASES = {
    "python": "python",
    "javascript": "javascript",
    "js": "javascript",
    "typescript": "typescript",
    "ts": "typescript",
    "java": "java",
    "c++": "cpp",
    "cpp": "cpp",
    "c": "cpp",
    "go": "go",
    "golang": "go",
    "rust": "rust",
    "sql": "sql",
    "plsql": "sql",
    "tsql": "sql",
}

_SOURCE_EXTENSIONS = frozenset(
    {
        ".py", ".js", ".jsx", ".ts", ".tsx", ".mjs", ".cjs", ".java", ".c",
        ".h", ".cc", ".cpp", ".cxx", ".hpp", ".go", ".rs", ".sql", ".rb",
        ".php", ".cs", ".swift", ".kt", ".kts", ".scala", ".dart", ".ex",
        ".exs", ".lua", ".r", ".pl", ".clj", ".fs", ".fsx", ".zig", ".nim",
    }
)
_DOC_EXTENSIONS = frozenset({".md", ".rst", ".adoc", ".txt", ".org"})
_LOCKFILES = frozenset(
    {
        "package-lock.json", "yarn.lock", "pnpm-lock.yaml", "go.sum",
        "poetry.lock", "pipfile.lock", "cargo.lock", "gemfile.lock",
        "composer.lock", "uv.lock", "bun.lockb", "deno.lock",
    }
)
_CI_ROOT_FILES = frozenset(
    {".travis.yml", "jenkinsfile", "appveyor.yml", "buildkite.yml", ".gitlab-ci.yml", "bitbucket-pipelines.yml"}
)
_GENERATED_DIRS = ("vendor", "node_modules", "dist", "build", ".next", "target", "__pycache__")

# Namespace for adapter-level opaque stable IDs. Fixed so references remain
# stable across runs; the service layer re-maps them per scope.
STABLE_NAMESPACE = uuid.UUID("7f3e2c4a-9b1d-4e6f-8c5a-1d2b3e4f5a6b")

# Safety bound: maximum upstream API calls per collect() run. Prevents
# runaway fan-out on huge histories; exceeding it records a truncated gap.
MAX_CALLS_PER_RUN = 500
MAX_PAGES_PER_STREAM = 50
MAX_DIFF_BYTES = 2 * 1024 * 1024

API_HOSTS = {
    SOURCE_GITHUB: "api.github.com",
    SOURCE_GITLAB: "gitlab.com",
}

_ISO_RE = re.compile(
    r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(\.\d+)?(Z|[+-]\d{2}:\d{2})$"
)
_SEGMENT_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")


# ---------------------------------------------------------------------------
# Errors and gaps
# ---------------------------------------------------------------------------


class GapError(Exception):
    """A provider-level failure mapped to a gap code. Never carries raw text."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


class StreamError(GapError):
    """Fatal per-stream failure; the stream stops and the code is recorded."""


class Gaps:
    def __init__(self) -> None:
        self._codes: set[str] = set()

    def add(self, code: str) -> None:
        if code not in GAP_CODES:
            raise ValueError(f"unknown gap code {code!r}")
        self._codes.add(code)

    def as_list(self) -> list[str]:
        return sorted(self._codes)


# ---------------------------------------------------------------------------
# Call budget
# ---------------------------------------------------------------------------


class Budget:
    def __init__(self, limit: int = MAX_CALLS_PER_RUN) -> None:
        self.limit = limit
        self.used = 0

    def take(self) -> None:
        if self.used >= self.limit:
            raise StreamError("truncated")
        self.used += 1


# ---------------------------------------------------------------------------
# Time helpers
# ---------------------------------------------------------------------------


def normalize_iso(value: str) -> str:
    """Convert an RFC3339 string to UTC, rendered as 'YYYY-MM-DDTHH:MM:SSZ'."""
    if not isinstance(value, str) or not _ISO_RE.match(value):
        raise ValueError("invalid timestamp")
    dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if dt.tzinfo is None:
        raise ValueError("invalid timestamp")
    return dt.astimezone(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def parse_window(since: str | None, until: str | None) -> tuple[datetime | None, datetime | None]:
    """Validate the half-open [since, until) window; reject naive or reversed."""
    if since is None and until is None:
        return None, None
    start = None if since is None else datetime.fromisoformat(
        normalize_iso(since).replace("Z", "+00:00")
    )
    end = None if until is None else datetime.fromisoformat(
        normalize_iso(until).replace("Z", "+00:00")
    )
    if start is not None and end is not None and start >= end:
        raise ValueError("invalid window")
    return start, end


def in_window(occurred_iso: str | None, start: datetime | None, end: datetime | None) -> bool:
    if occurred_iso is None:
        return True
    try:
        dt = datetime.fromisoformat(occurred_iso.replace("Z", "+00:00"))
    except ValueError:
        return False
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    else:
        dt = dt.astimezone(timezone.utc)
    if start is not None and dt < start:
        return False
    if end is not None and dt >= end:
        return False
    return True


def parse_upstream_time(value: Any) -> str | None:
    """Parse a provider timestamp; return UTC ISO string or None when absent."""
    if value is None or value == "":
        return None
    if not isinstance(value, str) or not _ISO_RE.match(value):
        raise ValueError("invalid timestamp")
    return normalize_iso(value)


# ---------------------------------------------------------------------------
# Locator handling
# ---------------------------------------------------------------------------

_HOSTS = {
    SOURCE_GITHUB: ("github.com", "www.github.com"),
    SOURCE_GITLAB: ("gitlab.com", "www.gitlab.com"),
}

_BIDI = set()
for _cp in range(0x0590, 0x08FF):
    _BIDI.add(chr(_cp))
_BIDI |= {chr(c) for c in (0x200E, 0x200F, 0x202A, 0x202B, 0x202C, 0x202D, 0x202E, 0x2066, 0x2067, 0x2068, 0x2069)}


_IPV4_SEGMENT_RE = re.compile(r"^\d{1,3}(\.\d{1,3}){3}$")


def _check_segment(segment: str) -> None:
    if not segment or not _SEGMENT_RE.match(segment):
        raise ValueError("unsupported locator")
    if segment in (".", "..") or "%" in segment:
        raise ValueError("unsupported locator")
    if _IPV4_SEGMENT_RE.match(segment):
        raise ValueError("unsupported locator")


def parse_locator(source: str, locator: str) -> tuple[Literal["profile", "repo"], list[str]]:
    """Resolve a handle or an approved profile/repo URL to (kind, segments).

    Rejects credentials, ports, queries, fragments, IP literals, encoded
    separators, control and bidi characters. Only the configured ASCII hosts
    are accepted; everything else fails closed.
    """
    if source not in SOURCES:
        raise ValueError("unsupported source")
    if not isinstance(locator, str) or not locator.strip():
        raise ValueError("unsupported locator")
    raw = locator.strip()
    for ch in raw:
        cp = ord(ch)
        if cp < 0x20 or cp == 0x7F or ch in _BIDI:
            raise ValueError("unsupported locator")
    allowed_hosts = _HOSTS[source]

    if "://" in raw:
        scheme, _, rest = raw.partition("://")
        if scheme.lower() != "https":
            raise ValueError("unsupported locator")
        if any(c in rest for c in ("@", "?", "#")):
            raise ValueError("unsupported locator")
        host, _, path = rest.partition("/")
        if ":" in host or not host or host.lower() not in allowed_hosts:
            raise ValueError("unsupported locator")
        segments = [s for s in path.split("/") if s]
        for s in segments:
            _check_segment(s)
    else:
        if any(c in raw for c in ("?", "#", "\\", ":")):
            raise ValueError("unsupported locator")
        segments = [s for s in raw.split("/") if s]
        for s in segments:
            _check_segment(s)

    if source == SOURCE_GITHUB:
        if len(segments) == 1:
            return "profile", segments
        if len(segments) == 2:
            return "repo", segments
        raise ValueError("unsupported locator")
    if len(segments) == 1:
        return "profile", segments
    if len(segments) >= 2:
        return "repo", segments
    raise ValueError("unsupported locator")


# ---------------------------------------------------------------------------
# Opaque stable reference IDs
# ---------------------------------------------------------------------------


def derive_ref(kind: str, value: Any) -> str:
    """Map an upstream identifier to an opaque stable UUIDv5 reference."""
    if value is None:
        raise ValueError("cannot derive ref from None")
    return str(uuid.uuid5(STABLE_NAMESPACE, f"{kind}:{value}"))


# ---------------------------------------------------------------------------
# HTTP transport
# ---------------------------------------------------------------------------

_ACCEPT = {
    SOURCE_GITHUB: "application/vnd.github+json",
    SOURCE_GITLAB: "application/json",
}


class forge_client:
    """HTTPX client factory with provider-fixed defaults.

    Redirects are disabled; off-provider next links are rejected by paginate().
    ``transport`` is a test-only seam (httpx.MockTransport); production always
    uses the default real transport.
    """

    def __init__(
        self,
        source: str,
        token: str | None,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        headers = {
            "Accept": _ACCEPT[source],
            "User-Agent": "incursion-collector/1.0",
        }
        if token:
            headers["Authorization"] = f"Bearer {token}"
        self._client = httpx.AsyncClient(
            headers=headers,
            follow_redirects=False,
            timeout=httpx.Timeout(30.0, connect=10.0),
            limits=httpx.Limits(max_connections=10, max_keepalive_connections=5),
            # Pin IPv4 (hosts with broken IPv6 routes stall ~30s on DNS
            # fallback) unless a caller supplied its own transport.
            transport=transport
            if transport is not None
            else httpx.AsyncHTTPTransport(local_address="0.0.0.0"),
        )
        self.source = source

    async def __aenter__(self) -> "forge_client":
        await self._client.__aenter__()
        return self

    async def __aexit__(self, *exc: Any) -> None:
        await self._client.__aexit__(*exc)

    async def get(self, url: str, *, params: dict[str, Any] | None = None) -> httpx.Response:
        try:
            return await self._client.get(url, params=params)
        except httpx.TimeoutException:
            raise StreamError("timeout") from None
        except (httpx.ConnectError, httpx.NetworkError, httpx.ProtocolError):
            raise StreamError("unavailable") from None
        except httpx.HTTPError:
            raise StreamError("upstream_error") from None


def _gap_for_status(status: int) -> str:
    if status == 429:
        return "rate_limited"
    if status in (401, 403):
        return "denied"
    if status == 404:
        return "unavailable"
    if 300 <= status < 400:
        return "unavailable"
    if 500 <= status < 600:
        return "upstream_error"
    return "upstream_error"


async def _get_page(
    fc: forge_client,
    url: str,
    *,
    params: dict[str, Any] | None = None,
    budget: Budget | None = None,
    allowed_statuses: Iterable[int] = (200,),
) -> tuple[Any, httpx.Headers]:
    """GET one URL; returns (parsed JSON, response headers)."""
    if budget is not None:
        budget.take()
    resp = await fc.get(url, params=params)
    if resp.status_code not in allowed_statuses:
        raise StreamError(_gap_for_status(resp.status_code))
    try:
        return resp.json(), resp.headers
    except (json.JSONDecodeError, ValueError):
        raise StreamError("schema_drift") from None


async def fetch_json(
    fc: forge_client,
    url: str,
    *,
    params: dict[str, Any] | None = None,
    budget: Budget | None = None,
    allowed_statuses: Iterable[int] = (200,),
) -> Any:
    payload, _ = await _get_page(
        fc, url, params=params, budget=budget, allowed_statuses=allowed_statuses
    )
    return payload


async def paginate(
    fc: forge_client,
    url: str,
    *,
    params: dict[str, Any] | None = None,
    budget: Budget | None = None,
    max_pages: int = MAX_PAGES_PER_STREAM,
    item_key: str | None = None,
    updated_since_desc: str | None = None,
    allowed_statuses: Iterable[int] = (200,),
) -> tuple[list[Any], bool, list[str]]:
    """Follow Link rel=next pagination on a fixed provider host.

    Returns (items, complete, gaps). Stops on: page cap (truncated),
    off-provider or malformed next link (schema_drift), or retryable
    provider failure mid-stream (recorded gap, partial items kept).
    """
    items: list[Any] = []
    gaps: list[str] = []
    host = API_HOSTS[fc.source]
    current: str | None = url
    page_count = 0
    while current is not None:
        page_count += 1
        if page_count > max_pages:
            gaps.append("truncated")
            break
        try:
            payload, headers = await _get_page(
                fc, current, params=params, budget=budget,
                allowed_statuses=allowed_statuses,
            )
        except StreamError as exc:
            if exc.code in ("timeout", "upstream_error", "rate_limited"):
                gaps.append(exc.code)
                break
            raise
        params = None  # next links carry their own query
        if item_key is not None:
            if not isinstance(payload, dict) or not isinstance(payload.get(item_key), list):
                raise StreamError("schema_drift")
            items.extend(payload[item_key])
        else:
            if not isinstance(payload, list):
                raise StreamError("schema_drift")
            items.extend(payload)
            # Only for streams requested in descending update order.
            if updated_since_desc and payload and isinstance(payload[-1], dict):
                try:
                    last = parse_upstream_time(payload[-1].get("updated_at"))
                except ValueError:
                    last = None
                if last and last < updated_since_desc:
                    return items, True, gaps
        current = _next_link(headers, host)
        if current is not None:
            try:
                parsed = httpx.URL(current)
            except ValueError:
                gaps.append("schema_drift")
                break
            if parsed.host != host or parsed.scheme != "https":
                gaps.append("schema_drift")
                break
    return items, current is None and not gaps, gaps


def _next_link(headers: httpx.Headers, host: str) -> str | None:
    link = headers.get("link")
    if not link:
        return None
    for part in link.split(","):
        pieces = [p.strip() for p in part.split(";")]
        if not pieces:
            continue
        target = pieces[0].strip("<>")
        if any("rel" in p and "next" in p for p in pieces[1:]):
            return target
    return None


# ---------------------------------------------------------------------------
# Path classification (transient; paths never stored)
# ---------------------------------------------------------------------------


def classify_paths(paths: Iterable[str]) -> list[str]:
    """First-match classification, case-insensitive. Returns unique area enums."""
    areas: set[str] = set()
    for raw in paths:
        p = raw.strip().lower().replace("\\", "/")
        if not p:
            continue
        name = p.rsplit("/", 1)[-1]
        parts = p.split("/")
        if any(seg in _GENERATED_DIRS for seg in parts) or name in _LOCKFILES:
            areas.add("generated")
            continue
        if (
            "test" in parts
            or name.startswith("test_")
            or name.endswith("_test")
            or "_test." in name
            or name.endswith(".test")
            or name.endswith(".spec")
        ):
            areas.add("tests")
            continue
        if "docs" in parts or any(name.endswith(ext) for ext in _DOC_EXTENSIONS):
            areas.add("docs")
            continue
        if (
            ".github" in parts
            or name in _CI_ROOT_FILES
            or name.startswith("dockerfile")
            or name == "makefile"
        ):
            areas.add("automation")
            continue
        if any(name.endswith(ext) for ext in _SOURCE_EXTENSIONS):
            areas.add("implementation")
            continue
        areas.add("other")
    return sorted(areas)


def has_ci_paths(paths: Iterable[str], source: str) -> bool:
    for raw in paths:
        p = raw.strip().lower().replace("\\", "/")
        name = p.rsplit("/", 1)[-1]
        if source == SOURCE_GITHUB:
            if p.startswith(".github/workflows/") or name in _CI_ROOT_FILES:
                return True
        else:
            if name == ".gitlab-ci.yml":
                return True
    return False


# ---------------------------------------------------------------------------
# License and language mapping
# ---------------------------------------------------------------------------


def classify_license(spdx: str | None) -> str:
    if not spdx or spdx in ("NOASSERTION", "NONE", "LicenseRef-"):
        return "unknown"
    if spdx in OSI_SPDX_ALLOWLIST_V1:
        return "osi"
    return "other"


def map_language(name: str) -> str | None:
    key = name.strip().lower()
    if key in _LANGUAGE_ALIASES:
        return _LANGUAGE_ALIASES[key]
    for alias, target in _LANGUAGE_ALIASES.items():
        if key == alias:
            return target
    return "other" if name.strip() else None


# ---------------------------------------------------------------------------
# Envelope construction
# ---------------------------------------------------------------------------


def _canonical_json(payload: dict[str, Any]) -> str:
    return json.dumps(
        payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False
    )


def revision_hash(
    facts: dict[str, Any],
    occurred_at: str | None,
    authority: str,
    ownership: str,
    artifact_ref: str,
    upstream_revision: str | None,
) -> str:
    payload: dict[str, Any] = {
        "facts": facts,
        "occurred_at": occurred_at,
        "authority": authority,
        "ownership": ownership,
        "artifact_ref": artifact_ref,
        "upstream_revision": upstream_revision,
    }
    return hashlib.sha256(_canonical_json(payload).encode("utf-8")).hexdigest()


def _sorted_unique(values: Iterable[str], allowed: Iterable[str]) -> list[str]:
    allowed_set = set(allowed)
    out = sorted({v for v in values if v in allowed_set})
    for v in values:
        if v not in allowed_set:
            raise ValueError(f"invalid enum value {v!r}")
    return out


def build_observation(
    *,
    source: str,
    stream: str,
    event_ref: str,
    artifact_ref: str,
    occurred_at: str | None,
    time_kind: str,
    authority: str,
    ownership: str,
    facts: dict[str, Any],
    collected_at: str,
    upstream_revision: str | None = None,
) -> dict[str, Any]:
    """Assemble and validate a Module 01 observation envelope."""
    payload = _canonical_json({"facts": facts})
    if "NaN" in payload or "Infinity" in payload:
        raise ValueError("non-finite number in facts")
    revision = revision_hash(
        facts, occurred_at, authority, ownership, artifact_ref, upstream_revision
    )
    obs_id = uuid.uuid5(
        STABLE_NAMESPACE,
        f"{source}|{stream}|{event_ref}",
    )
    return {
        "id": str(obs_id),
        "source": source,
        "stream": stream,
        "event_ref": event_ref,
        "artifact_ref": artifact_ref,
        "revision": revision,
        "occurred_at": occurred_at,
        "collected_at": collected_at,
        "time_kind": time_kind,
        "origin": "api",
        "authority": authority,
        "ownership": ownership,
        "schema_version": SCHEMA_VERSION,
        "facts": facts,
    }


# ---------------------------------------------------------------------------
# Public entry point
# ---------------------------------------------------------------------------


async def collect(
    source: str,
    locator: str,
    token: str | None = None,
    *,
    since: str | None = None,
    until: str | None = None,
) -> dict[str, Any]:
    """Collect forge observations for a handle or approved profile/repo URL.

    Returns {"observations": [...], "gaps": [...]}. Gaps are distinct sorted
    enum codes. Provider failures are reported as gaps and never raise.
    """
    return await _collect(
        source, locator, token, since=since, until=until, transport=None
    )


async def _collect(
    source: str,
    locator: str,
    token: str | None,
    *,
    since: str | None,
    until: str | None,
    transport: httpx.AsyncBaseTransport | None,
) -> dict[str, Any]:
    start, end = parse_window(since, until)
    kind, segments = parse_locator(source, locator)
    collected_at = normalize_iso(datetime.now(timezone.utc).isoformat())

    gaps = Gaps()
    observations: list[dict[str, Any]] = []

    if source == SOURCE_GITHUB:
        from .forge_github import GitHubAdapter

        adapter = GitHubAdapter(locator_segments=segments, kind=kind, start=start, end=end)
    else:
        from .forge_gitlab import GitLabAdapter

        adapter = GitLabAdapter(locator_segments=segments, kind=kind, start=start, end=end)

    async with forge_client(source, token, transport=transport) as fc:
        await adapter.run(fc, token, observations, gaps, collected_at)

    # Deduplicate by (stream, event_ref); order streams lexically.
    seen: set[tuple[str, str]] = set()
    unique: list[dict[str, Any]] = []
    for obs in observations:
        key = (obs["stream"], obs["event_ref"])
        if key in seen:
            continue
        seen.add(key)
        unique.append(obs)
    unique.sort(key=lambda o: (o["stream"], o["occurred_at"] or "", o["event_ref"]))

    return {"observations": unique, "gaps": gaps.as_list()}
