"""GitLab.com REST adapter for forge collection (schema v2 facts)."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal
from urllib.parse import quote

from .forge import (
    MAX_DIFF_BYTES,
    SOURCE_GITLAB,
    Budget,
    Gaps,
    StreamError,
    build_observation,
    classify_license,
    classify_paths,
    derive_ref,
    fetch_json,
    has_ci_paths,
    in_window,
    map_language,
    paginate,
    parse_upstream_time,
)

_API = "https://gitlab.com/api/v4"

_ROOT_CHAIN_CAP = 10
_MAX_TREE_PAGES = 50

# GitLab license keys mapped to SPDX identifiers for the known set only.
_LICENSE_KEY_SPDX = {
    "mit": "MIT",
    "mit-0": "MIT-0",
    "apache-2.0": "Apache-2.0",
    "gpl-2.0": "GPL-2.0-only",
    "gpl-3.0": "GPL-3.0-only",
    "agpl-3.0": "AGPL-3.0-only",
    "lgpl-2.1": "LGPL-2.1-only",
    "lgpl-3.0": "LGPL-3.0-only",
    "bsd-2-clause": "BSD-2-Clause",
    "bsd-3-clause": "BSD-3-Clause",
    "mpl-2.0": "MPL-2.0",
    "isc": "ISC",
    "unlicense": "Unlicense",
}

_PIPELINE_STATUS_MAP = {
    "success": "pass",
    "failed": "fail",
    "canceled": "cancelled",
    "skipped": "skipped",
    "manual": "pending",
    "pending": "pending",
    "running": "pending",
    "created": "pending",
    "waiting_for_resource": "pending",
    "preparing": "pending",
    "scheduled": "pending",
}


class GitLabAdapter:
    def __init__(
        self,
        *,
        locator_segments: list[str],
        kind: Literal["profile", "repo"],
        start: datetime | None,
        end: datetime | None,
    ) -> None:
        self.segments = locator_segments
        self.kind = kind
        self.start = start
        self.end = end
        self.candidate_id: int | None = None
        self.authed_id: int | None = None
        self.ownership = "unknown"
        self.budget = Budget()
        self.project: dict[str, Any] | None = None
        self.project_id: int | None = None
        self.project_ref: str | None = None
        self.mr_author_ids: dict[int, int | None] = {}

    # -- entry -------------------------------------------------------------

    async def run(
        self,
        fc: Any,
        token: str | None,
        observations: list[dict[str, Any]],
        gaps: Gaps,
        collected_at: str,
    ) -> None:
        try:
            if self.kind == "repo":
                await self._resolve_project(fc)
            else:
                await self._resolve_profile(fc)
        except StreamError as exc:
            gaps.add(exc.code)
            return
        except (KeyError, TypeError, ValueError):
            gaps.add("schema_drift")
            return

        if token:
            try:
                me = await fetch_json(fc, f"{_API}/user", budget=self.budget)
                if isinstance(me, dict):
                    self.authed_id = _int_or_none(me.get("id"))
            except StreamError as exc:
                gaps.add(exc.code)
            except (KeyError, TypeError, ValueError):
                gaps.add("schema_drift")
        if (
            self.authed_id is not None
            and self.candidate_id is not None
            and self.authed_id == self.candidate_id
        ):
            self.ownership = "confirmed"

        if self.kind == "repo":
            await self._stream(
                "projects", self._collect_projects, fc, observations, gaps, collected_at
            )
            await self._stream(
                "commits", self._collect_commits, fc, observations, gaps, collected_at
            )
            await self._stream(
                "changes", self._collect_changes, fc, observations, gaps, collected_at
            )
        else:
            await self._stream(
                "projects", self._collect_profile_projects, fc, observations, gaps, collected_at
            )
            # Profile discovery for merge requests and approvals relies on
            # project-scoped endpoints; global MR search is not dependable
            # anonymously, so these streams stay unavailable for profiles.
            for stream in ("commits", "changes", "reviews", "checks"):
                gaps.add("unavailable")

    async def _stream(
        self,
        name: str,
        coro: Any,
        fc: Any,
        observations: list[dict[str, Any]],
        gaps: Gaps,
        collected_at: str,
    ) -> None:
        try:
            await coro(fc, observations, gaps, collected_at)
        except StreamError as exc:
            gaps.add(exc.code)

    # -- resolution --------------------------------------------------------

    async def _resolve_project(self, fc: Any) -> None:
        encoded = "%2F".join(quote(seg, safe="") for seg in self.segments)
        payload = await fetch_json(fc, f"{_API}/projects/{encoded}", budget=self.budget)
        if not isinstance(payload, dict) or not isinstance(payload.get("id"), int):
            raise StreamError("schema_drift")
        self.project = payload
        self.project_id = payload["id"]
        self.project_ref = derive_ref("project", self.project_id)
        owner = payload.get("owner") if isinstance(payload.get("owner"), dict) else None
        self.candidate_id = _int_or_none(owner.get("id")) if owner else None

    async def _resolve_profile(self, fc: Any) -> None:
        (user,) = self.segments
        payload = await fetch_json(
            fc, f"{_API}/users", params={"username": user}, budget=self.budget
        )
        if not isinstance(payload, list) or not payload:
            raise StreamError("unavailable")
        first = payload[0]
        if not isinstance(first, dict) or not isinstance(first.get("id"), int):
            raise StreamError("schema_drift")
        self.candidate_id = _int_or_none(first.get("id"))

    # -- projects ----------------------------------------------------------

    async def _emit_project(
        self,
        fc: Any,
        project: dict[str, Any],
        observations: list[dict[str, Any]],
        gaps: Gaps,
        collected_at: str,
    ) -> None:
        project_id = project.get("id")
        if not isinstance(project_id, int):
            raise StreamError("schema_drift")
        project_ref = derive_ref("project", project_id)

        languages: list[str] = []
        langs = await fetch_json(
            fc, f"{_API}/projects/{project_id}/languages", budget=self.budget
        )
        if not isinstance(langs, dict):
            raise StreamError("schema_drift")
        languages = sorted(
            {m for m in (map_language(name) for name in langs) if m is not None}
        )

        has_tests: bool | None = None
        has_ci: bool | None = None
        paths: list[str] = []
        tree_truncated = False
        tree_items, _complete, page_gaps = await paginate(
            fc,
            f"{_API}/projects/{project_id}/repository/tree",
            params={"recursive": "true", "per_page": "100"},
            budget=self.budget,
            max_pages=_MAX_TREE_PAGES,
        )
        for code in page_gaps:
            gaps.add(code)
        if "truncated" in page_gaps or len(tree_items) >= _MAX_TREE_PAGES * 100:
            tree_truncated = True
        for item in tree_items:
            if isinstance(item, dict) and isinstance(item.get("path"), str):
                paths.append(item["path"])
        has_tests = any(_is_test_path(p) for p in paths)
        has_ci = has_ci_paths(paths, SOURCE_GITLAB)
        if tree_truncated:
            gaps.add("truncated")
            has_tests = has_tests or None
            has_ci = has_ci or None

        forked_from = project.get("forked_from_project")
        fork = isinstance(forked_from, dict) and isinstance(forked_from.get("id"), int)
        parent_ref = derive_ref("project", forked_from["id"]) if fork else None
        root_ref: str | None = None
        if fork:
            root_ref = await self._walk_fork_chain(fc, forked_from["id"], gaps)
        else:
            root_ref = project_ref

        namespace = project.get("namespace") if isinstance(project.get("namespace"), dict) else {}
        spdx = _license_spdx(project.get("license"))

        observations.append(
            build_observation(
                source=SOURCE_GITLAB,
                stream="projects",
                event_ref=project_ref,
                artifact_ref=project_ref,
                occurred_at=None,
                time_kind="snapshot",
                authority="platform",
                ownership=self.ownership,
                facts={
                    "fork": fork,
                    "parent_ref": parent_ref,
                    "languages": languages,
                    "has_tests": has_tests,
                    "has_ci": has_ci,
                    "owner_kind": _owner_kind(namespace.get("kind")),
                    "root_ref": root_ref,
                    "stars": _int_or_none(project.get("star_count")),
                    "forks": _int_or_none(project.get("forks_count")),
                    "template": None,
                    "archived": _bool_or_none(project.get("archived")),
                    "pushed_at": None,
                    "license_class": classify_license(spdx),
                },
                collected_at=collected_at,
            )
        )

    async def _walk_fork_chain(
        self, fc: Any, forked_from_id: int, gaps: Gaps
    ) -> str | None:
        current = forked_from_id
        for _ in range(_ROOT_CHAIN_CAP):
            payload = await fetch_json(
                fc, f"{_API}/projects/{current}", budget=self.budget
            )
            if not isinstance(payload, dict) or not isinstance(payload.get("id"), int):
                raise StreamError("schema_drift")
            forked = payload.get("forked_from_project")
            if not isinstance(forked, dict) or not isinstance(forked.get("id"), int):
                return derive_ref("project", payload["id"])
            current = forked["id"]
        gaps.add("truncated")
        return None

    async def _collect_projects(
        self,
        fc: Any,
        observations: list[dict[str, Any]],
        gaps: Gaps,
        collected_at: str,
    ) -> None:
        await self._emit_project(fc, self.project, observations, gaps, collected_at)

    async def _collect_profile_projects(
        self,
        fc: Any,
        observations: list[dict[str, Any]],
        gaps: Gaps,
        collected_at: str,
    ) -> None:
        (user,) = self.segments
        projects, _complete, page_gaps = await paginate(
            fc,
            f"{_API}/users/{user}/projects",
            params={"per_page": "100"},
            budget=self.budget,
        )
        for code in page_gaps:
            gaps.add(code)
        gaps.add("missing_field")
        for project in projects:
            if not isinstance(project, dict) or not isinstance(project.get("id"), int):
                gaps.add("invalid_record")
                continue
            # The listing omits forked_from_project and license; hydrate once.
            try:
                detail = await fetch_json(
                    fc, f"{_API}/projects/{project['id']}", budget=self.budget
                )
            except StreamError as exc:
                if exc.code == "truncated":
                    gaps.add("truncated")
                    break
                raise
            if not isinstance(detail, dict):
                gaps.add("invalid_record")
                continue
            await self._emit_project(fc, detail, observations, gaps, collected_at)

    # -- commits -----------------------------------------------------------

    async def _collect_commits(
        self,
        fc: Any,
        observations: list[dict[str, Any]],
        gaps: Gaps,
        collected_at: str,
    ) -> None:
        params: dict[str, Any] = {
            "per_page": "100",
            "pagination": "keyset",
            "with_stats": "true",
        }
        if self.start is not None:
            params["since"] = _iso(self.start)
        if self.end is not None:
            params["until"] = _iso(self.end)
        commits, _complete, page_gaps = await paginate(
            fc,
            f"{_API}/projects/{self.project_id}/repository/commits",
            params=params,
            budget=self.budget,
        )
        for code in page_gaps:
            gaps.add(code)
        gaps.add("missing_field")  # changed_files/test_files not exposed

        for commit in commits:
            if not isinstance(commit, dict):
                gaps.add("invalid_record")
                continue
            sha = commit.get("id")
            if not isinstance(sha, str) or not sha:
                gaps.add("invalid_record")
                continue
            try:
                occurred_at = parse_upstream_time(commit.get("authored_date"))
            except ValueError:
                gaps.add("invalid_record")
                continue
            if not in_window(occurred_at, self.start, self.end):
                continue
            parent_ids = commit.get("parent_ids")
            parent_refs = (
                sorted({derive_ref("commit", p) for p in parent_ids if isinstance(p, str)})
                if isinstance(parent_ids, list)
                else []
            )
            stats = commit.get("stats") if isinstance(commit.get("stats"), dict) else {}
            observations.append(
                build_observation(
                    source=SOURCE_GITLAB,
                    stream="commits",
                    event_ref=derive_ref("commit", sha),
                    artifact_ref=self.project_ref,
                    occurred_at=occurred_at,
                    time_kind="event",
                    authority="platform",
                    ownership=self.ownership,
                    facts={
                        "revision_ref": derive_ref("commit", sha),
                        "parent_refs": parent_refs,
                        "committed_at": occurred_at,
                        "additions": _nonneg(stats.get("additions")),
                        "deletions": _nonneg(stats.get("deletions")),
                        "changed_files": None,
                        "test_files": None,
                        "candidate_role": "unknown",
                        "bot": None,
                        "merge_commit": len(parent_ids) >= 2 if isinstance(parent_ids, list) else None,
                    },
                    collected_at=collected_at,
                    upstream_revision=derive_ref("commit", sha),
                )
            )

    # -- changes -----------------------------------------------------------

    async def _collect_changes(
        self,
        fc: Any,
        observations: list[dict[str, Any]],
        gaps: Gaps,
        collected_at: str,
    ) -> None:
        params: dict[str, Any] = {
            "state": "all",
            "order_by": "updated_at",
            "sort": "desc",
            "per_page": "100",
        }
        if self.start is not None:
            params["updated_after"] = _iso(self.start)
        if self.end is not None:
            params["updated_before"] = _iso(self.end)
        mrs, _complete, page_gaps = await paginate(
            fc,
            f"{_API}/projects/{self.project_id}/merge_requests",
            params=params,
            budget=self.budget,
        )
        for code in page_gaps:
            gaps.add(code)

        for mr in mrs:
            if not isinstance(mr, dict):
                gaps.add("invalid_record")
                continue
            if self.start is not None:
                updated = _safe_time(mr.get("updated_at"))
                if updated is not None and updated < _iso(self.start):
                    break
            iid = mr.get("iid")
            if not isinstance(iid, int):
                gaps.add("invalid_record")
                continue
            outcome, detail = await self._emit_change(
                fc, mr, observations, gaps, collected_at
            )
            if outcome == "invalid":
                gaps.add("invalid_record")
                continue
            if outcome == "emitted":
                await self._collect_mr_approvals(
                    fc, mr, observations, gaps, collected_at
                )
                await self._collect_mr_pipeline(
                    fc, detail, observations, gaps, collected_at
                )

    async def _emit_change(
        self,
        fc: Any,
        mr: dict[str, Any],
        observations: list[dict[str, Any]],
        gaps: Gaps,
        collected_at: str,
    ) -> tuple[str, dict[str, Any] | None]:
        iid = mr.get("iid")
        created = _safe_time(mr.get("created_at"))
        merged = _safe_time(mr.get("merged_at"))
        if not isinstance(iid, int) or created is None:
            return "invalid", None
        occurred_at = merged if merged is not None else created
        if not in_window(occurred_at, self.start, self.end):
            return "skipped", None

        # The MR list lacks diff_refs; hydrate the detail once per MR.
        try:
            detail = await fetch_json(
                fc, f"{_API}/projects/{self.project_id}/merge_requests/{iid}",
                budget=self.budget,
            )
        except StreamError as exc:
            if exc.code == "unavailable":
                return "invalid", None
            raise
        if not isinstance(detail, dict):
            raise StreamError("schema_drift")
        diff_refs = detail.get("diff_refs") if isinstance(detail.get("diff_refs"), dict) else {}
        base_sha = diff_refs.get("base_sha")
        head_sha = diff_refs.get("head_sha")
        if not isinstance(base_sha, str) or not isinstance(head_sha, str):
            return "invalid", None

        change_ref = derive_ref("mr", f"{self.project_id}:{iid}")
        destination_ref = self.project_ref
        source_id = _int_or_none(detail.get("source_project_id"))
        source_ref = derive_ref("project", source_id) if source_id is not None else None
        merge_commit_sha = detail.get("merge_commit_sha")
        merge_ref = (
            derive_ref("commit", merge_commit_sha)
            if isinstance(merge_commit_sha, str) and merge_commit_sha
            else None
        )

        author = detail.get("author") if isinstance(detail.get("author"), dict) else {}
        merged_by = detail.get("merged_by") if isinstance(detail.get("merged_by"), dict) else {}
        author_id = _int_or_none(author.get("id"))
        self.mr_author_ids[iid] = author_id
        candidate_author = _bool_match(author_id, self.candidate_id)
        self_merged = _bool_match(_int_or_none(merged_by.get("id")), author_id)
        external = False if self.ownership == "confirmed" else None

        # Diff paths → areas; additions/deletions from diff line counts
        # (bounded; the diff text itself is never stored).
        areas: list[str] = []
        files_complete = False
        additions = deletions = None
        try:
            changes_payload = await fetch_json(
                fc,
                f"{_API}/projects/{self.project_id}/merge_requests/{iid}/changes",
                budget=self.budget,
            )
            if not isinstance(changes_payload, dict) or not isinstance(
                changes_payload.get("changes"), list
            ):
                raise StreamError("schema_drift")
            diffs = changes_payload["changes"]
            total_bytes = 0
            paths: list[str] = []
            added = removed = 0
            for change in diffs:
                if not isinstance(change, dict):
                    continue
                new_path = change.get("new_path")
                if isinstance(new_path, str) and new_path and new_path != "/dev/null":
                    paths.append(new_path)
                diff = change.get("diff")
                if isinstance(diff, str):
                    total_bytes += len(diff.encode("utf-8", "ignore"))
                    if total_bytes <= MAX_DIFF_BYTES:
                        for line in diff.splitlines():
                            if line.startswith("+") and not line.startswith("+++"):
                                added += 1
                            elif line.startswith("-") and not line.startswith("---"):
                                removed += 1
            areas = classify_paths(paths)
            files_complete = total_bytes <= MAX_DIFF_BYTES
            if files_complete:
                additions = added
                deletions = removed
            else:
                gaps.add("truncated")
        except StreamError as exc:
            if exc.code == "truncated":
                gaps.add("truncated")
            else:
                raise

        state_raw = mr.get("state")
        if state_raw == "merged":
            state = "merged"
        elif state_raw == "closed":
            state = "closed"
        else:
            state = "open"

        observations.append(
            build_observation(
                source=SOURCE_GITLAB,
                stream="changes",
                event_ref=change_ref,
                artifact_ref=destination_ref,
                occurred_at=occurred_at,
                time_kind="event",
                authority="platform",
                ownership=self.ownership,
                facts={
                    "change_ref": change_ref,
                    "base_ref": derive_ref("commit", base_sha),
                    "head_ref": derive_ref("commit", head_sha),
                    "state": state,
                    "merge_ref": merge_ref,
                    "external": external,
                    "destination_ref": destination_ref,
                    "source_ref": source_ref,
                    "candidate_author": candidate_author,
                    "created_at": created,
                    "merged_at": merged,
                    "self_merged": self_merged,
                    "changed_files": _nonneg(detail.get("changes_count")),
                    "additions": additions,
                    "deletions": deletions,
                    "areas": areas,
                    "files_complete": files_complete,
                },
                collected_at=collected_at,
                upstream_revision=derive_ref("commit", head_sha),
            )
        )
        return "emitted", detail

    # -- reviews (approvals) ----------------------------------------------

    async def _collect_mr_approvals(
        self,
        fc: Any,
        mr: dict[str, Any],
        observations: list[dict[str, Any]],
        gaps: Gaps,
        collected_at: str,
    ) -> None:
        iid = mr.get("iid")
        if not isinstance(iid, int):
            return
        try:
            payload = await fetch_json(
                fc,
                f"{_API}/projects/{self.project_id}/merge_requests/{iid}/approvals",
                budget=self.budget,
            )
        except StreamError as exc:
            if exc.code == "denied":
                # Approval state requires project membership; unavailable
                # approval permissions are preserved as a gap.
                gaps.add("denied")
                return
            if exc.code == "unavailable":
                gaps.add("invalid_record")
                return
            raise
        if not isinstance(payload, dict):
            raise StreamError("schema_drift")
        gaps.add("missing_field")  # approval version and timestamp not exposed
        change_ref = derive_ref("mr", f"{self.project_id}:{iid}")
        approved_by = payload.get("approved_by")
        if not isinstance(approved_by, list):
            return
        for entry in approved_by:
            if not isinstance(entry, dict):
                continue
            user = entry.get("user") if isinstance(entry.get("user"), dict) else {}
            user_id = _int_or_none(user.get("id"))
            if user_id is None:
                gaps.add("invalid_record")
                continue
            observations.append(
                build_observation(
                    source=SOURCE_GITLAB,
                    stream="reviews",
                    event_ref=derive_ref("approval", f"{self.project_id}:{iid}:{user_id}"),
                    artifact_ref=change_ref,
                    occurred_at=None,
                    # The approvals API exposes no timestamp; per docs/01 the
                    # record is a snapshot as of collection, never an event.
                    time_kind="snapshot",
                    authority="platform",
                    ownership=self.ownership,
                    facts={
                        "change_ref": change_ref,
                        "revision_ref": None,
                        "state": "approved",
                        "candidate_reviewer": _bool_match(user_id, self.candidate_id),
                        "reviewer_is_author": _bool_match(
                            user_id, self.mr_author_ids.get(iid)
                        ),
                        "bot": None,
                        "submitted_at": None,
                    },
                    collected_at=collected_at,
                )
            )

    # -- checks (pipelines) ------------------------------------------------

    async def _collect_mr_pipeline(
        self,
        fc: Any,
        detail: dict[str, Any] | None,
        observations: list[dict[str, Any]],
        gaps: Gaps,
        collected_at: str,
    ) -> None:
        if not isinstance(detail, dict):
            return
        pipeline = detail.get("head_pipeline")
        if not isinstance(pipeline, dict):
            return  # absent pipeline stays unknown, not a gap
        pipeline_id = pipeline.get("id")
        sha = pipeline.get("sha")
        if not isinstance(pipeline_id, int) or not isinstance(sha, str):
            gaps.add("invalid_record")
            return
        updated = _safe_time(pipeline.get("updated_at"))
        if updated is None:
            gaps.add("invalid_record")
            return
        if not in_window(updated, self.start, self.end):
            return
        status = pipeline.get("status")
        result = _PIPELINE_STATUS_MAP.get(status if isinstance(status, str) else "", "unknown")
        revision_ref = derive_ref("commit", sha)
        observations.append(
            build_observation(
                source=SOURCE_GITLAB,
                stream="checks",
                event_ref=derive_ref("pipeline", pipeline_id),
                artifact_ref=revision_ref,
                occurred_at=updated,
                time_kind="event",
                authority="platform",
                ownership=self.ownership,
                facts={
                    "revision_ref": revision_ref,
                    "result": result,
                },
                collected_at=collected_at,
                upstream_revision=revision_ref,
            )
        )


# ---------------------------------------------------------------------------
# Module helpers
# ---------------------------------------------------------------------------


def _int_or_none(value: Any) -> int | None:
    return value if isinstance(value, int) and not isinstance(value, bool) else None


def _bool_or_none(value: Any) -> bool | None:
    return value if isinstance(value, bool) else None


def _nonneg(value: Any) -> int | None:
    return (
        value
        if isinstance(value, int) and not isinstance(value, bool) and value >= 0
        else None
    )


def _safe_time(value: Any) -> str | None:
    if value is None or value == "":
        return None
    try:
        return parse_upstream_time(value)
    except ValueError:
        return None


def _iso(dt: datetime) -> str:
    return dt.isoformat().replace("+00:00", "Z")


def _owner_kind(namespace_kind: Any) -> str:
    if namespace_kind == "user":
        return "candidate"
    if namespace_kind == "group":
        return "organization"
    if isinstance(namespace_kind, str):
        return "other"
    return "unknown"


def _bool_match(left: int | None, right: int | None) -> bool | None:
    if left is None or right is None:
        return None
    return left == right


def _is_test_path(path: str) -> bool:
    p = path.strip().lower().replace("\\", "/")
    if not p:
        return False
    name = p.rsplit("/", 1)[-1]
    return (
        "test" in p.split("/")
        or name.startswith("test_")
        or name.endswith("_test")
        or "_test." in name
        or name.endswith(".test")
        or name.endswith(".spec")
    )


def _license_spdx(license_obj: Any) -> str | None:
    if not isinstance(license_obj, dict):
        return None
    spdx = license_obj.get("spdx_identifier")
    if isinstance(spdx, str) and spdx:
        return spdx
    key = license_obj.get("key")
    if isinstance(key, str):
        return _LICENSE_KEY_SPDX.get(key.lower())
    return None
