"""GitHub REST adapter for forge collection (github-v2 extension facts)."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from .forge import (
    SOURCE_GITHUB,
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

_API = "https://api.github.com"

_CONCLUSION_MAP = {
    "success": "pass",
    "failure": "fail",
    "cancelled": "cancelled",
    "skipped": "skipped",
    "neutral": "unknown",
    "timed_out": "unknown",
    "stale": "unknown",
    "action_required": "pending",
    "startup_failure": "fail",
}

_REVIEW_STATE_MAP = {
    "APPROVED": "approved",
    "CHANGES_REQUESTED": "requested_changes",
    "COMMENTED": "commented",
    "DISMISSED": "dismissed",
}

_ROOT_CHAIN_CAP = 10
_PR_FILES_MAX_PAGES = 30
_SEARCH_MAX_PAGES = 10


class GitHubAdapter:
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
        self.repo: dict[str, Any] | None = None
        self.repo_id: int | None = None
        self.repo_ref: str | None = None
        self.repo_path: str | None = None
        self._owner_by_repo_id: dict[int, int | None] = {}
        self._missing_field_projects = False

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
                await self._resolve_repo(fc)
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
                "projects", self._collect_projects_repo, fc, observations, gaps, collected_at
            )
            await self._stream(
                "commits", self._collect_commits, fc, observations, gaps, collected_at
            )
            await self._stream(
                "changes", self._collect_repo_changes, fc, observations, gaps, collected_at
            )
        else:
            await self._stream(
                "projects", self._collect_projects_profile, fc, observations, gaps, collected_at
            )
            await self._stream(
                "changes", self._collect_profile_changes, fc, observations, gaps, collected_at
            )
            await self._stream(
                "reviews", self._collect_profile_reviews, fc, observations, gaps, collected_at
            )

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

    async def _resolve_repo(self, fc: Any) -> None:
        owner, repo = self.segments
        self.repo_path = f"{owner}/{repo}"
        payload = await fetch_json(fc, f"{_API}/repos/{self.repo_path}", budget=self.budget)
        if not isinstance(payload, dict) or not isinstance(payload.get("id"), int):
            raise StreamError("schema_drift")
        self.repo = payload
        self.repo_id = payload["id"]
        self.repo_ref = derive_ref("repo", self.repo_id)
        owner_obj = payload.get("owner") or {}
        self.candidate_id = _int_or_none(owner_obj.get("id"))
        self._owner_kind = _owner_kind(owner_obj.get("type"))

    async def _resolve_profile(self, fc: Any) -> None:
        (user,) = self.segments
        payload = await fetch_json(fc, f"{_API}/users/{user}", budget=self.budget)
        if not isinstance(payload, dict) or not isinstance(payload.get("id"), int):
            raise StreamError("schema_drift")
        self.profile = payload
        self.candidate_id = _int_or_none(payload.get("id"))
        self._owner_kind = "candidate" if payload.get("type") == "User" else "organization"

    # -- projects ----------------------------------------------------------

    async def _emit_project(
        self,
        fc: Any,
        repo: dict[str, Any],
        observations: list[dict[str, Any]],
        gaps: Gaps,
        collected_at: str,
        *,
        with_lineage: bool,
    ) -> None:
        repo_id = repo.get("id")
        if not isinstance(repo_id, int):
            raise StreamError("schema_drift")
        repo_ref = derive_ref("repo", repo_id)

        languages: list[str] = []
        languages_url = repo.get("languages_url")
        if isinstance(languages_url, str):
            langs = await fetch_json(fc, languages_url, budget=self.budget)
            if not isinstance(langs, dict):
                raise StreamError("schema_drift")
            languages = sorted(
                {m for m in (map_language(name) for name in langs) if m is not None}
            )

        has_tests: bool | None = None
        has_ci: bool | None = None
        default_branch = repo.get("default_branch")
        if isinstance(default_branch, str) and default_branch:
            tree = await fetch_json(
                fc,
                f"{_API}/repos/{_repo_full_name(repo)}/git/trees/{default_branch}",
                params={"recursive": "1"},
                budget=self.budget,
            )
            if not isinstance(tree, dict) or not isinstance(tree.get("tree"), list):
                raise StreamError("schema_drift")
            paths = [str(e.get("path") or "") for e in tree["tree"]]
            has_tests = any(_is_test_path(p) for p in paths)
            has_ci = has_ci_paths(paths, SOURCE_GITHUB)
            if tree.get("truncated"):
                gaps.add("truncated")
                has_tests = has_tests or None
                has_ci = has_ci or None

        parent_ref: str | None = None
        root_ref: str | None = None
        if with_lineage:
            parent = repo.get("parent") if isinstance(repo.get("parent"), dict) else None
            if parent and isinstance(parent.get("id"), int):
                parent_ref = derive_ref("repo", parent["id"])
            source = repo.get("source") if isinstance(repo.get("source"), dict) else None
            if source and isinstance(source.get("id"), int):
                root_ref = derive_ref("repo", source["id"])
            elif not repo.get("fork"):
                root_ref = repo_ref
            elif parent and isinstance(parent.get("full_name"), str):
                root_ref = await self._walk_parents(fc, parent, gaps)
        else:
            self._missing_field_projects = True

        spdx = None
        license_obj = repo.get("license")
        if isinstance(license_obj, dict) and isinstance(license_obj.get("spdx_id"), str):
            spdx = license_obj["spdx_id"]

        observations.append(
            build_observation(
                source=SOURCE_GITHUB,
                stream="projects",
                event_ref=repo_ref,
                artifact_ref=repo_ref,
                occurred_at=None,
                time_kind="snapshot",
                authority="platform",
                ownership=self.ownership,
                facts={
                    "fork": bool(repo.get("fork")),
                    "parent_ref": parent_ref,
                    "languages": languages,
                    "has_tests": has_tests,
                    "has_ci": has_ci,
                    "owner_kind": _owner_kind((repo.get("owner") or {}).get("type")),
                    "root_ref": root_ref,
                    "stars": _int_or_none(repo.get("stargazers_count")),
                    "forks": _int_or_none(repo.get("forks_count")),
                    "template": _bool_or_none(repo.get("is_template")),
                    "archived": _bool_or_none(repo.get("archived")),
                    "pushed_at": _safe_time(repo.get("pushed_at")),
                    "license_class": classify_license(spdx),
                },
                collected_at=collected_at,
            )
        )

    async def _walk_parents(self, fc: Any, parent: dict[str, Any], gaps: Gaps) -> str | None:
        current = parent
        for _ in range(_ROOT_CHAIN_CAP):
            full_name = current.get("full_name")
            if not isinstance(full_name, str):
                gaps.add("truncated")
                return None
            payload = await fetch_json(fc, f"{_API}/repos/{full_name}", budget=self.budget)
            if not isinstance(payload, dict) or not isinstance(payload.get("id"), int):
                raise StreamError("schema_drift")
            if not payload.get("fork"):
                return derive_ref("repo", payload["id"])
            parent_obj = payload.get("parent")
            if not isinstance(parent_obj, dict) or not isinstance(parent_obj.get("id"), int):
                gaps.add("truncated")
                return None
            current = parent_obj
        gaps.add("truncated")
        return None

    async def _collect_projects_repo(
        self,
        fc: Any,
        observations: list[dict[str, Any]],
        gaps: Gaps,
        collected_at: str,
    ) -> None:
        await self._emit_project(
            fc, self.repo, observations, gaps, collected_at, with_lineage=True
        )

    async def _collect_projects_profile(
        self,
        fc: Any,
        observations: list[dict[str, Any]],
        gaps: Gaps,
        collected_at: str,
    ) -> None:
        (user,) = self.segments
        repos, _complete, page_gaps = await paginate(
            fc,
            f"{_API}/users/{user}/repos",
            params={"per_page": "100"},
            budget=self.budget,
        )
        for code in page_gaps:
            gaps.add(code)
        for repo in repos:
            if not isinstance(repo, dict) or not isinstance(repo.get("id"), int):
                gaps.add("invalid_record")
                continue
            await self._emit_project(
                fc, repo, observations, gaps, collected_at, with_lineage=False
            )
        if self._missing_field_projects:
            gaps.add("missing_field")

    # -- commits (repo target) ---------------------------------------------

    async def _collect_commits(
        self,
        fc: Any,
        observations: list[dict[str, Any]],
        gaps: Gaps,
        collected_at: str,
    ) -> None:
        params: dict[str, Any] = {"per_page": "100"}
        if self.start is not None:
            params["since"] = _iso(self.start)
        if self.end is not None:
            params["until"] = _iso(self.end)
        commits, _complete, page_gaps = await paginate(
            fc,
            f"{_API}/repos/{self.repo_path}/commits",
            params=params,
            budget=self.budget,
        )
        for code in page_gaps:
            gaps.add(code)

        details_blocked = False
        for commit in commits:
            if not isinstance(commit, dict):
                gaps.add("invalid_record")
                continue
            sha = commit.get("sha")
            commit_obj = commit.get("commit")
            author_date = (
                (commit_obj or {}).get("author") or {}
            ).get("date") if isinstance(commit_obj, dict) else None
            if not isinstance(sha, str) or not sha:
                gaps.add("invalid_record")
                continue
            try:
                occurred_at = parse_upstream_time(author_date)
            except ValueError:
                gaps.add("invalid_record")
                continue
            if not in_window(occurred_at, self.start, self.end):
                continue

            parents = commit.get("parents")
            parent_refs = (
                sorted(
                    {
                        derive_ref("commit", p["sha"])
                        for p in parents
                        if isinstance(p, dict) and isinstance(p.get("sha"), str)
                    }
                )
                if isinstance(parents, list)
                else []
            )

            additions = deletions = changed_files = test_files = None
            detail = None
            if not details_blocked:
                try:
                    detail = await fetch_json(
                        fc, f"{_API}/repos/{self.repo_path}/commits/{sha}", budget=self.budget
                    )
                except StreamError as exc:
                    if exc.code == "truncated":
                        details_blocked = True
                    else:
                        raise
                if isinstance(detail, dict):
                    stats = detail.get("stats") if isinstance(detail.get("stats"), dict) else {}
                    additions = _nonneg(stats.get("additions"))
                    deletions = _nonneg(stats.get("deletions"))
                    files = detail.get("files")
                    if isinstance(files, list):
                        paths = [str(f.get("filename") or "") for f in files if isinstance(f, dict)]
                        changed_files = len(files)
                        test_files = sum(1 for p in paths if _is_test_path(p))
                    else:
                        changed_files = 0
                        test_files = 0

            author = commit.get("author")
            committer = commit.get("committer")
            candidate_role = _role_for(
                self.candidate_id,
                _int_or_none(author.get("id")) if isinstance(author, dict) else None,
                _int_or_none(committer.get("id")) if isinstance(committer, dict) else None,
            )
            bot = (
                author.get("type") == "Bot"
                if isinstance(author, dict) and author.get("type")
                else None
            )
            merge_commit = len(parents) >= 2 if isinstance(parents, list) else None

            observations.append(
                build_observation(
                    source=SOURCE_GITHUB,
                    stream="commits",
                    event_ref=derive_ref("commit", sha),
                    artifact_ref=self.repo_ref,
                    occurred_at=occurred_at,
                    time_kind="event",
                    authority="platform",
                    ownership=self.ownership,
                    facts={
                        "revision_ref": derive_ref("commit", sha),
                        "parent_refs": parent_refs,
                        "committed_at": occurred_at,
                        "additions": additions,
                        "deletions": deletions,
                        "changed_files": changed_files,
                        "test_files": test_files,
                        "candidate_role": candidate_role,
                        "bot": bot,
                        "merge_commit": merge_commit,
                    },
                    collected_at=collected_at,
                    upstream_revision=derive_ref("commit", sha),
                )
            )
        if details_blocked:
            gaps.add("truncated")

    # -- changes (repo target) ---------------------------------------------

    async def _collect_repo_changes(
        self,
        fc: Any,
        observations: list[dict[str, Any]],
        gaps: Gaps,
        collected_at: str,
    ) -> None:
        prs, _complete, page_gaps = await paginate(
            fc,
            f"{_API}/repos/{self.repo_path}/pulls",
            updated_since_desc=_iso(self.start) if self.start else None,
            params={
                "state": "all",
                "sort": "updated",
                "direction": "desc",
                "per_page": "100",
            },
            budget=self.budget,
        )
        for code in page_gaps:
            gaps.add(code)
        for pr in prs:
            if not isinstance(pr, dict):
                gaps.add("invalid_record")
                continue
            if self.start is not None:
                updated = _safe_time(pr.get("updated_at"))
                if updated is not None and updated < _iso(self.start):
                    break
            outcome = await self._emit_change(
                fc, pr, observations, gaps, collected_at, repo_path=self.repo_path
            )
            if outcome == "invalid":
                gaps.add("invalid_record")
                continue
            if outcome == "emitted":
                await self._collect_pr_details(
                    fc, self.repo_path, pr, observations, gaps, collected_at
                )

    # -- changes (profile target) ------------------------------------------

    async def _collect_profile_changes(
        self,
        fc: Any,
        observations: list[dict[str, Any]],
        gaps: Gaps,
        collected_at: str,
    ) -> None:
        (user,) = self.segments
        pr_refs = await self._search_prs(fc, user, "author", gaps)
        for owner, repo, number in pr_refs:
            repo_path = f"{owner}/{repo}"
            try:
                pr = await fetch_json(
                    fc, f"{_API}/repos/{repo_path}/pulls/{number}", budget=self.budget
                )
            except StreamError as exc:
                if exc.code == "unavailable":
                    gaps.add("invalid_record")
                    continue
                raise
            if not isinstance(pr, dict):
                gaps.add("invalid_record")
                continue
            outcome = await self._emit_change(
                fc, pr, observations, gaps, collected_at, repo_path=repo_path
            )
            if outcome == "invalid":
                gaps.add("invalid_record")
                continue
            if outcome == "emitted":
                await self._collect_pr_details(
                    fc, repo_path, pr, observations, gaps, collected_at
                )

    async def _search_prs(
        self, fc: Any, user: str, role: str, gaps: Gaps
    ) -> list[tuple[str, str, int]]:
        """Search authored or reviewed-by PRs; dedupe by (owner, repo, number)."""
        qualifier = "author" if role == "author" else "reviewed-by"
        queries: list[str]
        if self.start is None and self.end is None:
            queries = [f"is:pr {qualifier}:{user}"]
        else:
            start_day, end_day = _day(self.start), _day(self.end)
            queries = [f"is:pr {qualifier}:{user} updated:{start_day}..{end_day}"]
            if role == "author":
                queries = [
                    f"is:pr author:{user} created:{start_day}..{end_day}",
                    f"is:pr author:{user} merged:{start_day}..{end_day}",
                ]

        seen: set[tuple[str, str, int]] = set()
        out: list[tuple[str, str, int]] = []
        for q in queries:
            items, _complete, page_gaps = await paginate(
                fc,
                f"{_API}/search/issues",
                params={"q": q, "per_page": "100"},
                budget=self.budget,
                item_key="items",
                max_pages=_SEARCH_MAX_PAGES,
            )
            for code in page_gaps:
                gaps.add(code)
            for item in items:
                if not isinstance(item, dict):
                    continue
                number = item.get("number")
                repo_url = item.get("repository_url")
                if not isinstance(number, int) or not isinstance(repo_url, str):
                    continue
                owner, repo = _repo_from_url(repo_url)
                if owner is None:
                    continue
                key = (owner, repo, number)
                if key not in seen:
                    seen.add(key)
                    out.append(key)
        return out

    # -- change emission ---------------------------------------------------

    async def _emit_change(
        self,
        fc: Any,
        pr: dict[str, Any],
        observations: list[dict[str, Any]],
        gaps: Gaps,
        collected_at: str,
        *,
        repo_path: str,
    ) -> str:
        """Returns 'emitted', 'skipped' (out of window) or 'invalid'."""
        number = pr.get("number")
        base = pr.get("base") if isinstance(pr.get("base"), dict) else {}
        head = pr.get("head") if isinstance(pr.get("head"), dict) else {}
        base_repo = base.get("repo") if isinstance(base.get("repo"), dict) else {}
        base_repo_id = base_repo.get("id")
        base_sha = base.get("sha")
        head_sha = head.get("sha")
        created = _safe_time(pr.get("created_at"))
        merged = _safe_time(pr.get("merged_at"))
        if (
            not isinstance(number, int)
            or not isinstance(base_sha, str)
            or not isinstance(head_sha, str)
            or created is None
        ):
            return "invalid"
        if not isinstance(base_repo_id, int) and self.kind == "profile":
            return "invalid"
        occurred_at = merged if merged is not None else created
        if not in_window(occurred_at, self.start, self.end):
            return "skipped"

        change_ref = derive_ref("pr", f"{base_repo_id if isinstance(base_repo_id, int) else self.repo_id}:{number}")
        destination_ref = (
            derive_ref("repo", base_repo_id)
            if isinstance(base_repo_id, int)
            else self.repo_ref
        )

        head_repo = head.get("repo") if isinstance(head.get("repo"), dict) else {}
        source_ref = (
            derive_ref("repo", head_repo["id"])
            if isinstance(head_repo.get("id"), int)
            else None
        )
        merge_ref = (
            derive_ref("commit", pr["merge_commit_sha"])
            if isinstance(pr.get("merge_commit_sha"), str) and pr.get("merge_commit_sha")
            else None
        )

        author = pr.get("user") if isinstance(pr.get("user"), dict) else {}
        merged_by = pr.get("merged_by") if isinstance(pr.get("merged_by"), dict) else {}
        candidate_author = _bool_match(_int_or_none(author.get("id")), self.candidate_id)
        self_merged = _bool_match(
            _int_or_none(merged_by.get("id")), _int_or_none(author.get("id"))
        )
        if self.kind == "repo":
            external = False if self.ownership == "confirmed" else None
        else:
            external = None
            dest_owner = await self._repo_owner(fc, pr)
            if dest_owner is not None and self.candidate_id is not None:
                external = dest_owner != self.candidate_id

        # Files → areas (transient classification, paths never stored).
        areas: list[str] = []
        files_complete = False
        try:
            files, files_complete, page_gaps = await paginate(
                fc,
                f"{_API}/repos/{repo_path}/pulls/{number}/files",
                params={"per_page": "100"},
                budget=self.budget,
                max_pages=_PR_FILES_MAX_PAGES,
            )
            for code in page_gaps:
                gaps.add(code)
            paths = [
                str(f.get("filename") or "")
                for f in files
                if isinstance(f, dict) and isinstance(f.get("filename"), str)
            ]
            areas = classify_paths(paths)
        except StreamError as exc:
            if exc.code == "truncated":
                gaps.add("truncated")
            else:
                raise

        state_raw = pr.get("state")
        if state_raw == "open":
            state = "open"
        elif merged is not None:
            state = "merged"
        elif state_raw == "closed":
            state = "closed"
        else:
            state = "open"

        observations.append(
            build_observation(
                source=SOURCE_GITHUB,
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
                    "changed_files": _nonneg(pr.get("changed_files")),
                    "additions": _nonneg(pr.get("additions")),
                    "deletions": _nonneg(pr.get("deletions")),
                    "areas": areas,
                    "files_complete": files_complete,
                },
                collected_at=collected_at,
                upstream_revision=derive_ref("commit", head_sha),
            )
        )
        return "emitted"

    async def _collect_pr_details(
        self,
        fc: Any,
        repo_path: str,
        pr: dict[str, Any],
        observations: list[dict[str, Any]],
        gaps: Gaps,
        collected_at: str,
    ) -> None:
        number = pr.get("number")
        if not isinstance(number, int):
            return
        head = pr.get("head") if isinstance(pr.get("head"), dict) else {}
        head_sha = head.get("sha")
        if isinstance(head_sha, str) and head_sha:
            await self._collect_checks(
                fc, repo_path, head_sha, observations, gaps, collected_at
            )
        await self._collect_pr_reviews(
            fc, repo_path, number, pr, observations, gaps, collected_at
        )

    async def _repo_owner(self, fc: Any, pr: dict[str, Any]) -> int | None:
        base = pr.get("base") or {}
        base_repo = base.get("repo") if isinstance(base.get("repo"), dict) else {}
        repo_id = base_repo.get("id")
        if not isinstance(repo_id, int):
            return None
        owner_obj = base_repo.get("owner") if isinstance(base_repo.get("owner"), dict) else {}
        owner_id = _int_or_none(owner_obj.get("id"))
        if owner_id is not None:
            return owner_id
        if repo_id in self._owner_by_repo_id:
            return self._owner_by_repo_id[repo_id]
        full_name = base_repo.get("full_name")
        if not isinstance(full_name, str):
            return None
        detail = await fetch_json(fc, f"{_API}/repos/{full_name}", budget=self.budget)
        owner_id = (
            _int_or_none((detail.get("owner") or {}).get("id"))
            if isinstance(detail, dict)
            else None
        )
        self._owner_by_repo_id[repo_id] = owner_id
        return owner_id

    # -- reviews -----------------------------------------------------------

    async def _collect_pr_reviews(
        self,
        fc: Any,
        repo_path: str,
        number: int,
        pr: dict[str, Any],
        observations: list[dict[str, Any]],
        gaps: Gaps,
        collected_at: str,
        *,
        only_reviewer_id: int | None = None,
    ) -> None:
        reviews, _complete, page_gaps = await paginate(
            fc,
            f"{_API}/repos/{repo_path}/pulls/{number}/reviews",
            params={"per_page": "100"},
            budget=self.budget,
        )
        for code in page_gaps:
            gaps.add(code)
        change_ref = _change_ref_for_pr(pr, self.repo_id)
        author = pr.get("user") if isinstance(pr.get("user"), dict) else {}
        author_id = _int_or_none(author.get("id"))
        for review in reviews:
            if not isinstance(review, dict):
                gaps.add("invalid_record")
                continue
            review_id = review.get("id")
            submitted = _safe_time(review.get("submitted_at"))
            if not isinstance(review_id, int) or submitted is None:
                gaps.add("invalid_record")
                continue
            if not in_window(submitted, self.start, self.end):
                continue
            user = review.get("user") if isinstance(review.get("user"), dict) else {}
            reviewer_id = _int_or_none(user.get("id"))
            if only_reviewer_id is not None and reviewer_id != only_reviewer_id:
                continue
            commit_id = review.get("commit_id")
            observations.append(
                build_observation(
                    source=SOURCE_GITHUB,
                    stream="reviews",
                    event_ref=derive_ref("review", review_id),
                    artifact_ref=change_ref,
                    occurred_at=submitted,
                    time_kind="event",
                    authority="platform",
                    ownership=self.ownership,
                    facts={
                        "change_ref": change_ref,
                        "revision_ref": (
                            derive_ref("commit", commit_id)
                            if isinstance(commit_id, str) and commit_id
                            else None
                        ),
                        "state": _REVIEW_STATE_MAP.get(review.get("state") or "", "unknown"),
                        "candidate_reviewer": _bool_match(reviewer_id, self.candidate_id),
                        "reviewer_is_author": _bool_match(reviewer_id, author_id),
                        "bot": user.get("type") == "Bot" if user.get("type") else None,
                        "submitted_at": submitted,
                    },
                    collected_at=collected_at,
                    upstream_revision=(
                        derive_ref("commit", commit_id)
                        if isinstance(commit_id, str) and commit_id
                        else None
                    ),
                )
            )

    async def _collect_profile_reviews(
        self,
        fc: Any,
        observations: list[dict[str, Any]],
        gaps: Gaps,
        collected_at: str,
    ) -> None:
        (user,) = self.segments
        pr_refs = await self._search_prs(fc, user, "reviewed-by", gaps)
        for owner, repo, number in pr_refs:
            repo_path = f"{owner}/{repo}"
            try:
                pr = await fetch_json(
                    fc, f"{_API}/repos/{repo_path}/pulls/{number}", budget=self.budget
                )
            except StreamError as exc:
                if exc.code == "unavailable":
                    gaps.add("invalid_record")
                    continue
                raise
            if not isinstance(pr, dict):
                gaps.add("invalid_record")
                continue
            await self._collect_pr_reviews(
                fc,
                repo_path,
                number,
                pr,
                observations,
                gaps,
                collected_at,
                only_reviewer_id=self.candidate_id,
            )

    # -- checks ------------------------------------------------------------

    async def _collect_checks(
        self,
        fc: Any,
        repo_path: str,
        head_sha: str,
        observations: list[dict[str, Any]],
        gaps: Gaps,
        collected_at: str,
    ) -> None:
        try:
            runs, _complete, page_gaps = await paginate(
                fc,
                f"{_API}/repos/{repo_path}/commits/{head_sha}/check-runs",
                params={"per_page": "100"},
                budget=self.budget,
                item_key="check_runs",
            )
        except StreamError as exc:
            if exc.code == "unavailable":
                return
            raise
        for code in page_gaps:
            gaps.add(code)
        revision_ref = derive_ref("commit", head_sha)
        for run in runs:
            if not isinstance(run, dict) or not isinstance(run.get("id"), int):
                gaps.add("invalid_record")
                continue
            conclusion = run.get("conclusion")
            status = run.get("status")
            if conclusion in _CONCLUSION_MAP:
                result = _CONCLUSION_MAP[conclusion]
            elif status == "completed":
                result = "unknown"
            elif status in ("in_progress", "queued", "requested", "waiting", "pending"):
                result = "pending"
            else:
                result = "unknown"
            try:
                occurred_at = (
                    parse_upstream_time(run.get("completed_at"))
                    if run.get("completed_at")
                    else parse_upstream_time(run.get("started_at"))
                )
            except ValueError:
                occurred_at = None
                gaps.add("missing_field")
            if not in_window(occurred_at, self.start, self.end):
                continue
            observations.append(
                build_observation(
                    source=SOURCE_GITHUB,
                    stream="checks",
                    event_ref=derive_ref("check", run["id"]),
                    artifact_ref=revision_ref,
                    occurred_at=occurred_at,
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


def _day(dt: datetime | None) -> str:
    return dt.strftime("%Y-%m-%d") if dt is not None else "*"


def _owner_kind(owner_type: Any) -> str:
    if owner_type == "User":
        return "candidate"
    if owner_type == "Organization":
        return "organization"
    if isinstance(owner_type, str):
        return "other"
    return "unknown"


def _role_for(candidate_id: int | None, author_id: int | None, committer_id: int | None) -> str:
    if candidate_id is None:
        return "unknown"
    if author_id is not None and author_id == candidate_id:
        return "author"
    if committer_id is not None and committer_id == candidate_id:
        return "coauthor"
    if author_id is not None:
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


def _repo_from_url(repo_url: str) -> tuple[str | None, str | None]:
    marker = "/repos/"
    idx = repo_url.find(marker)
    if idx < 0:
        return None, None
    parts = repo_url[idx + len(marker):].split("/")
    if len(parts) != 2 or not parts[0] or not parts[1]:
        return None, None
    return parts[0], parts[1]


def _repo_full_name(repo: dict[str, Any]) -> str:
    full = repo.get("full_name")
    if isinstance(full, str) and full:
        return full
    raise StreamError("schema_drift")


def _change_ref_for_pr(pr: dict[str, Any], fallback_repo_id: int | None) -> str:
    number = pr.get("number")
    base = pr.get("base") if isinstance(pr.get("base"), dict) else {}
    base_repo = base.get("repo") if isinstance(base.get("repo"), dict) else {}
    repo_id = base_repo.get("id")
    dest_id = repo_id if isinstance(repo_id, int) else fallback_repo_id
    return derive_ref("pr", f"{dest_id}:{number}")
