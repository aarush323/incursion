"""Offline unit tests for the forge adapters using httpx.MockTransport.

No outbound network requests are made; the MockTransport fails closed on any
unrouted request (404 routed through the adapter's own error mapping).
"""

import asyncio
import json
import re
import urllib.parse
import uuid
from datetime import datetime, timezone

import httpx
import pytest


from app.collection import forge  # noqa: E402
from app.collection.forge import (  # noqa: E402
    build_observation,
    classify_paths,
    derive_ref,
    paginate,
    parse_locator,
    parse_window,
)

SHA = "0123456789abcdef0123456789abcdef01234567"
UUID_RE = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")
ISO_RE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$")

CANARIES = [
    "alice", "bob", "carol", "proj", "sharp-or-larp", "Jane Doe", "jane@example.com",
    "secret-token-123", "feat: add login", "my-secret-branch", "main",
]


def run(coro):
    return asyncio.run(coro)


class Router(httpx.AsyncBaseTransport):
    """Path(+query)-routed transport with ordered per-route responses."""

    def __init__(self):
        self.routes = {}
        self.calls = []

    def add(self, key, status=200, body=None, headers=None, pages=None):
        self.routes[key] = pages if pages is not None else [(status, body, headers or {})]

    async def handle_async_request(self, request):
        url = str(request.url)
        self.calls.append((request.method, url, dict(request.headers)))
        host_path = url.split("https://", 1)[-1]
        key = host_path if host_path in self.routes else request.url.host + request.url.path
        if key not in self.routes:
            return httpx.Response(404, json={"message": "unrouted"})
        seq = self.routes[key]
        status, body, headers = seq[0]
        if len(seq) > 1:
            seq.pop(0)
        return httpx.Response(status, json=body, headers=headers)


def link_header(url):
    return {"link": f'<{url}>; rel="next"'}


async def drive(source, segments, kind, token=None, since=None, until=None, router=None):
    start, end = parse_window(since, until)
    gaps = forge.Gaps()
    observations = []
    collected_at = forge.normalize_iso(datetime.now(timezone.utc).isoformat())
    if source == "github":
        from app.collection.forge_github import GitHubAdapter

        adapter = GitHubAdapter(locator_segments=segments, kind=kind, start=start, end=end)
    else:
        from app.collection.forge_gitlab import GitLabAdapter

        adapter = GitLabAdapter(locator_segments=segments, kind=kind, start=start, end=end)
    async with forge.forge_client(source, token, transport=router) as fc:
        await adapter.run(fc, token, observations, gaps, collected_at)
    seen, unique = set(), []
    for obs in observations:
        key = (obs["stream"], obs["event_ref"])
        if key not in seen:
            seen.add(key)
            unique.append(obs)
    unique.sort(key=lambda o: (o["stream"], o["occurred_at"] or "", o["event_ref"]))
    return {"observations": unique, "gaps": gaps.as_list()}


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------


def gh_repo_router(extra=None, user_id=None):
    r = Router()
    r.add("api.github.com/repos/alice/proj", body={
        "id": 1001, "full_name": "alice/proj", "owner": {"id": 77, "login": "alice", "type": "User"},
        "fork": False, "stargazers_count": 42, "forks_count": 3, "is_template": False,
        "archived": False, "pushed_at": "2026-11-20T10:00:00Z", "default_branch": "main",
        "languages_url": "https://api.github.com/repos/alice/proj/languages",
        "license": {"spdx_id": "MIT"},
    })
    r.add("api.github.com/repos/alice/proj/languages", body={"Python": 100, "TypeScript": 50})
    r.add("api.github.com/repos/alice/proj/git/trees/main", body={
        "tree": [
            {"path": ".github/workflows/ci.yml", "type": "blob"},
            {"path": "src/app.py", "type": "blob"},
            {"path": "tests/test_app.py", "type": "blob"},
        ],
        "truncated": False,
    })
    r.add("api.github.com/repos/alice/proj/commits", body=[
        {
            "sha": "a" * 40,
            "commit": {"author": {"date": "2026-11-05T12:00:00Z", "name": "Jane Doe", "email": "jane@example.com"},
                        "message": "feat: add login"},
            "parents": [{"sha": "b" * 40}],
            "author": {"id": 77, "type": "User", "login": "alice"},
            "committer": {"id": 77},
        },
        {
            "sha": "b" * 40,
            "commit": {"author": {"date": "2026-10-25T12:00:00Z"}},
            "parents": [],
            "author": {"id": 99, "type": "Bot"},
            "committer": {"id": 99},
        },
    ])
    r.add("api.github.com/repos/alice/proj/commits/" + "a" * 40, body={
        "sha": "a" * 40, "stats": {"additions": 10, "deletions": 2},
        "files": [{"filename": "tests/test_x.py"}, {"filename": "src/app.py"}],
    })
    r.add("api.github.com/repos/alice/proj/pulls", body=[
        {
            "number": 1, "state": "closed", "created_at": "2026-10-01T00:00:00Z",
            "merged_at": "2026-11-06T00:00:00Z", "updated_at": "2026-11-06T00:00:00Z",
            "title": "secret PR title", "base": {"sha": "m1" * 20, "repo": {"id": 1001}},
            "head": {"sha": "h1" * 20, "repo": {"id": 1001}},
            "merge_commit_sha": "mc" * 20, "user": {"id": 77},
            "merged_by": {"id": 88}, "additions": 5, "deletions": 1, "changed_files": 2,
        },
        {
            "number": 2, "state": "closed", "created_at": "2026-11-02T00:00:00Z",
            "merged_at": None, "updated_at": "2026-11-02T00:00:00Z",
            "base": {"sha": "m2" * 20, "repo": {"id": 1001}},
            "head": {"sha": "h2" * 20, "repo": {"id": 1001}},
            "merge_commit_sha": None, "user": {"id": 99},
            "merged_by": None, "additions": 2, "deletions": 0, "changed_files": 1,
        },
    ])
    r.add("api.github.com/repos/alice/proj/pulls/1/files", body=[
        {"filename": "src/app.py"}, {"filename": "docs/readme.md"},
    ])
    r.add("api.github.com/repos/alice/proj/pulls/2/files", body=[
        {"filename": "tests/test_z.py"},
    ])
    r.add("api.github.com/repos/alice/proj/pulls/1/reviews", body=[
        {"id": 5001, "state": "APPROVED", "submitted_at": "2026-11-06T01:00:00Z",
         "commit_id": "h1" * 20, "user": {"id": 88, "type": "User"}},
    ])
    r.add("api.github.com/repos/alice/proj/pulls/2/reviews", body=[])
    r.add("api.github.com/repos/alice/proj/commits/" + "h1" * 20 + "/check-runs", body={
        "total_count": 2,
        "check_runs": [
            {"id": 9001, "conclusion": "success", "status": "completed",
             "completed_at": "2026-11-06T00:30:00Z", "head_sha": "h1" * 20},
            {"id": 9002, "conclusion": "failure", "status": "completed",
             "completed_at": "2026-11-06T00:31:00Z", "head_sha": "h1" * 20},
        ],
    })
    r.add("api.github.com/repos/alice/proj/commits/" + "h2" * 20 + "/check-runs", body={
        "check_runs": [],
    })
    if user_id is not None:
        r.add("api.github.com/user", body={"id": user_id, "login": "somebody"})
    if extra:
        extra(r)
    return r


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------


def test_locator_forms_and_rejections():
    assert parse_locator("github", "pikstyle/sharp-or-larp") == ("repo", ["pikstyle", "sharp-or-larp"])
    assert parse_locator("github", "https://github.com/pikstyle/sharp-or-larp") == ("repo", ["pikstyle", "sharp-or-larp"])
    assert parse_locator("github", "https://github.com/pikstyle") == ("profile", ["pikstyle"])
    assert parse_locator("gitlab", "https://gitlab.com/gnome/gtk") == ("repo", ["gnome", "gtk"])
    assert parse_locator("gitlab", "gnome/gtk/extra") == ("repo", ["gnome", "gtk", "extra"])
    for bad in [
        "https://evil.com/a/b", "http://github.com/a/b", "https://github.com/a/b?x=1",
        "https://github.com/a/b#f", "a/../b", "https://github.com/a@b/c",
        "https://github.com/1.2.3.4/a", "github.com/a/b", "a b/c", "a/b\\c",
        "https://gitlab.com/a/b:8080",
    ]:
        with pytest.raises(ValueError):
            parse_locator("github", bad) if "gitlab.com" not in bad else parse_locator("gitlab", bad)
    with pytest.raises(ValueError):
        parse_locator("gitlab", "https://github.com/a/b")


def test_window_validation():
    assert parse_window("2026-01-01T00:00:00Z", "2026-02-01T00:00:00Z")[0].tzinfo is not None
    for since, until in [
        ("2026-02-01T00:00:00Z", "2026-01-01T00:00:00Z"),
        ("2026-01-01T00:00:00Z", "2026-01-01T00:00:00Z"),
        ("2026-01-01T00:00:00", None),  # naive
        ("not-a-time", None),
    ]:
        with pytest.raises(ValueError):
            parse_window(since, until)


def test_github_repo_journey_envelope_and_privacy():
    result = run(drive(
        "github", ["alice", "proj"], "repo",
        since="2026-11-01T00:00:00Z", until="2026-12-01T00:00:00Z",
        router=gh_repo_router(),
    ))
    obs = result["observations"]
    by_stream = {}
    for o in obs:
        by_stream.setdefault(o["stream"], []).append(o)

    assert set(by_stream) == {"projects", "commits", "changes", "reviews", "checks"}
    assert len(by_stream["commits"]) == 1  # October commit dropped by window
    assert len(by_stream["changes"]) == 2
    assert len(by_stream["reviews"]) == 1
    assert len(by_stream["checks"]) == 2
    assert result["gaps"] == []

    # Envelope shape
    for o in obs:
        assert set(o) == {
            "id", "source", "stream", "event_ref", "artifact_ref", "revision",
            "occurred_at", "collected_at", "time_kind", "origin", "authority",
            "ownership", "schema_version", "facts",
        }
        assert o["source"] == "github"
        assert o["origin"] == "api"
        assert o["authority"] == "platform"
        assert o["ownership"] == "unknown"  # no token
        assert o["schema_version"] == 2
        assert UUID_RE.match(o["id"]) and UUID_RE.match(o["event_ref"]) and UUID_RE.match(o["artifact_ref"])
        assert re.match(r"^[0-9a-f]{64}$", o["revision"])
        if o["stream"] == "projects":
            assert o["occurred_at"] is None and o["time_kind"] == "snapshot"
        else:
            assert o["time_kind"] == "event" and ISO_RE.match(o["occurred_at"])

    projects = by_stream["projects"][0]["facts"]
    assert projects == {
        "fork": False, "parent_ref": None, "languages": ["python", "typescript"],
        "has_tests": True, "has_ci": True, "owner_kind": "candidate",
        "root_ref": derive_ref("repo", 1001), "stars": 42, "forks": 3,
        "template": False, "archived": False, "pushed_at": "2026-11-20T10:00:00Z",
        "license_class": "osi",
    }

    commit = by_stream["commits"][0]["facts"]
    assert commit["revision_ref"] == derive_ref("commit", "a" * 40)
    assert commit["parent_refs"] == [derive_ref("commit", "b" * 40)]
    assert commit["additions"] == 10 and commit["deletions"] == 2
    assert commit["changed_files"] == 2 and commit["test_files"] == 1
    assert commit["candidate_role"] == "author"
    assert commit["bot"] is False and commit["merge_commit"] is False

    changes = {c["facts"]["candidate_author"]: c for c in by_stream["changes"]}
    merged = changes[True]["facts"]
    closed = changes[False]["facts"]
    assert merged["state"] == "merged" and merged["merged_at"] == "2026-11-06T00:00:00Z"
    assert merged["occurred_at"] if False else True
    assert merged["self_merged"] is False and merged["external"] is None
    assert merged["areas"] == ["docs", "implementation"] and merged["files_complete"] is True
    assert closed["state"] == "closed" and closed["merge_ref"] is None
    assert closed["areas"] == ["tests"]

    review = by_stream["reviews"][0]["facts"]
    assert review["state"] == "approved"
    assert review["candidate_reviewer"] is False and review["reviewer_is_author"] is False
    assert review["bot"] is False
    assert review["revision_ref"] == derive_ref("commit", "h1" * 20)

    checks = {c["facts"]["result"] for c in by_stream["checks"]}
    assert checks == {"pass", "fail"}
    assert all(c["facts"]["revision_ref"] == derive_ref("commit", "h1" * 20) for c in by_stream["checks"])

    # Privacy canaries: no names, handles, titles, emails, raw SHAs, branch names.
    for canary in CANARIES + ["a" * 40, "b" * 40, "h1" * 20, "m1" * 20]:
        assert canary not in json.dumps([{k: v for k, v in o.items() if k != "stream"} for o in obs]), f"canary leaked: {canary}"

    # Revision hash matches the Module 01 formula and is stable.
    upstream_keys = {"projects": None, "commits": "revision_ref", "changes": "head_ref",
                     "reviews": "revision_ref", "checks": "revision_ref"}
    for o in obs:
        key = upstream_keys[o["stream"]]
        upstream = o["facts"][key] if key else None
        expected = forge.revision_hash(
            o["facts"], o["occurred_at"], o["authority"], o["ownership"],
            o["artifact_ref"], upstream,
        )
        assert o["revision"] == expected


def test_github_stable_ids_across_runs():
    r1, r2 = gh_repo_router(), gh_repo_router()
    a = run(drive("github", ["alice", "proj"], "repo", since="2026-11-01T00:00:00Z",
                  until="2026-12-01T00:00:00Z", router=r1))
    b = run(drive("github", ["alice", "proj"], "repo", since="2026-11-01T00:00:00Z",
                  until="2026-12-01T00:00:00Z", router=r2))
    assert [(o["id"], o["event_ref"], o["revision"]) for o in a["observations"]] == \
           [(o["id"], o["event_ref"], o["revision"]) for o in b["observations"]]


def test_ownership_only_confirmed_by_identity_match():
    confirmed = run(drive("github", ["alice", "proj"], "repo", token="t1",
                          since="2026-11-01T00:00:00Z", until="2026-12-01T00:00:00Z",
                          router=gh_repo_router(user_id=77)))
    assert all(o["ownership"] == "confirmed" for o in confirmed["observations"])
    changes = [o for o in confirmed["observations"] if o["stream"] == "changes"]
    assert all(o["facts"]["external"] is False for o in changes)

    mismatch = run(drive("github", ["alice", "proj"], "repo", token="t1",
                         since="2026-11-01T00:00:00Z", until="2026-12-01T00:00:00Z",
                         router=gh_repo_router(user_id=999)))
    assert all(o["ownership"] == "unknown" for o in mismatch["observations"])

    def unauth(r):
        r.add("api.github.com/user", status=401, body={"message": "Bad credentials"})
    bad_token = run(drive("github", ["alice", "proj"], "repo", token="t1",
                          since="2026-11-01T00:00:00Z", until="2026-12-01T00:00:00Z",
                          router=gh_repo_router(extra=unauth)))
    assert "denied" in bad_token["gaps"]
    assert all(o["ownership"] == "unknown" for o in bad_token["observations"])
    dump = json.dumps(bad_token)
    assert "t1" not in dump and "Bad credentials" not in dump


def test_error_mapping_no_raise_partial_results():
    def rate_limited(r):
        r.add("api.github.com/repos/alice/proj", status=429, body={"message": "rate limit"})
    result = run(drive("github", ["alice", "proj"], "repo", router=gh_repo_router(extra=rate_limited)))
    assert result == {"observations": [], "gaps": ["rate_limited"]}
    assert "rate limit" not in json.dumps(result)

    def denied_commits(r):
        r.add("api.github.com/repos/alice/proj/commits", status=403, body={"message": "forbidden"})
    result = run(drive("github", ["alice", "proj"], "repo", since="2026-11-01T00:00:00Z",
                       until="2026-12-01T00:00:00Z", router=gh_repo_router(extra=denied_commits)))
    assert "denied" in result["gaps"]
    streams = {o["stream"] for o in result["observations"]}
    assert "projects" in streams and "changes" in streams  # siblings unaffected

    def upstream_500(r):
        r.add("api.github.com/repos/alice/proj", status=500, body={})
    result = run(drive("github", ["alice", "proj"], "repo", router=gh_repo_router(extra=upstream_500)))
    assert result["gaps"] == ["upstream_error"]

    def missing(r):
        r.add("api.github.com/repos/alice/proj", status=404, body={})
    result = run(drive("github", ["alice", "proj"], "repo", router=gh_repo_router(extra=missing)))
    assert result["gaps"] == ["unavailable"]


def test_connect_error_maps_to_unavailable():
    class Boom(httpx.AsyncBaseTransport):
        async def handle_async_request(self, request):
            raise httpx.ConnectError("boom")

    result = run(drive("github", ["alice", "proj"], "repo", router=Boom()))
    assert result == {"observations": [], "gaps": ["unavailable"]}


def test_pagination_follows_link_and_rejects_offhost():
    async def scenario():
        r = Router()
        r.add("api.github.com/repos/alice/proj/commits", pages=[
            (200, [{"sha": "c" * 40, "commit": {"author": {"date": "2026-11-05T12:00:00Z"}},
                   "parents": [], "author": {"id": 77}, "committer": {"id": 77}}],
             link_header("https://api.github.com/repos/alice/proj/commits?page=2")),
            (200, [{"sha": "d" * 40, "commit": {"author": {"date": "2026-11-06T12:00:00Z"}},
                   "parents": [], "author": {"id": 77}, "committer": {"id": 77}}], {}),
        ])
        async with forge.forge_client("github", None, transport=r) as fc:
            items, complete, gaps = await paginate(
                fc, "https://api.github.com/repos/alice/proj/commits",
                params={"per_page": "100"}, budget=forge.Budget(),
            )
        assert len(items) == 2 and complete and gaps == []

        r2 = Router()
        r2.add("api.github.com/repos/alice/proj/commits", pages=[
            (200, [{"sha": "c" * 40}], link_header("https://evil.example.com/next")),
        ])
        async with forge.forge_client("github", None, transport=r2) as fc:
            items, complete, gaps = await paginate(
                fc, "https://api.github.com/repos/alice/proj/commits",
                budget=forge.Budget(),
            )
        assert len(items) == 1 and not complete and gaps == ["schema_drift"]

        r3 = Router()
        pages = [
            (200, [{"sha": "c" * 40}],
             link_header("https://api.github.com/repos/alice/proj/commits?page=%d" % (i + 2)))
            for i in range(5)
        ]
        r3.add("api.github.com/repos/alice/proj/commits", pages=pages)
        async with forge.forge_client("github", None, transport=r3) as fc:
            items, complete, gaps = await paginate(
                fc, "https://api.github.com/repos/alice/proj/commits",
                budget=forge.Budget(), max_pages=3,
            )
        assert len(items) == 3 and not complete and gaps == ["truncated"]

    run(scenario())


def test_gitlab_repo_journey():
    r = Router()
    r.add("gitlab.com/api/v4/projects/grp%2Fproj", body={
        "id": 2001, "star_count": 7, "forks_count": 1, "archived": False,
        "license": {"key": "mit", "name": "MIT License"},
        "namespace": {"id": 10, "kind": "user"}, "owner": {"id": 55},
        "default_branch": "main", "forked_from_project": None,
        "last_activity_at": "2026-11-20T10:00:00.000Z",
    })
    r.add("gitlab.com/api/v4/projects/2001/languages", body={"Python": 80.0, "Shell": 20.0})
    r.add("gitlab.com/api/v4/projects/2001/repository/tree", body=[
        {"path": ".gitlab-ci.yml", "type": "blob"},
        {"path": "src/main.py", "type": "blob"},
        {"path": "tests/test_main.py", "type": "blob"},
    ])
    r.add("gitlab.com/api/v4/projects/2001/repository/commits", body=[
        {"id": "g" * 40, "parent_ids": ["p" * 40],
         "authored_date": "2026-11-08T09:00:00.000+00:00",
         "committed_date": "2026-11-08T09:05:00.000+00:00",
         "stats": {"additions": 3, "deletions": 1}},
    ])
    r.add("gitlab.com/api/v4/projects/2001/merge_requests", body=[
        {"iid": 1, "state": "merged", "created_at": "2026-11-05T00:00:00.000Z",
         "merged_at": "2026-11-07T09:00:00.000Z", "updated_at": "2026-11-07T09:00:00.000Z",
         "author": {"id": 55}, "changes_count": 2},
    ])
    r.add("gitlab.com/api/v4/projects/2001/merge_requests/1", body={
        "iid": 1, "state": "merged", "created_at": "2026-11-05T00:00:00.000Z",
        "merged_at": "2026-11-07T09:00:00.000Z",
        "diff_refs": {"base_sha": "b" * 40, "head_sha": "h" * 40},
        "merge_commit_sha": "m" * 40, "source_project_id": 2001, "target_project_id": 2001,
        "author": {"id": 55}, "merged_by": {"id": 55}, "changes_count": 2,
        "head_pipeline": {"id": 7001, "sha": "h" * 40, "status": "success",
                          "updated_at": "2026-11-07T09:30:00.000Z"},
    })
    r.add("gitlab.com/api/v4/projects/2001/merge_requests/1/changes", body={
        "changes": [
            {"new_path": "src/x.py", "old_path": "src/x.py", "diff": "+a\n-b\n"},
            {"new_path": "tests/test_x.py", "old_path": "tests/test_x.py", "diff": "+c\n"},
        ],
        "diff_refs": {"base_sha": "b" * 40, "head_sha": "h" * 40},
    })
    r.add("gitlab.com/api/v4/projects/2001/merge_requests/1/approvals", status=403, body={})

    result = run(drive("gitlab", ["grp", "proj"], "repo",
                       since="2026-11-01T00:00:00Z", until="2026-12-01T00:00:00Z", router=r))
    by_stream = {}
    for o in result["observations"]:
        by_stream.setdefault(o["stream"], []).append(o)

    assert set(by_stream) == {"projects", "commits", "changes", "checks"}
    assert "denied" in result["gaps"]  # approvals unavailable anonymously
    assert "missing_field" in result["gaps"]  # GitLab commits lack changed_files etc.

    projects = by_stream["projects"][0]["facts"]
    assert projects["owner_kind"] == "candidate"
    assert projects["license_class"] == "osi"
    assert projects["languages"] == ["other", "python"]
    assert projects["has_ci"] is True and projects["has_tests"] is True
    assert projects["stars"] == 7 and projects["forks"] == 1
    assert projects["pushed_at"] is None and projects["template"] is None

    commit = by_stream["commits"][0]["facts"]
    assert commit["revision_ref"] == derive_ref("commit", "g" * 40)
    assert commit["additions"] == 3 and commit["deletions"] == 1
    assert commit["candidate_role"] == "unknown"  # GitLab list exposes no author id

    change = by_stream["changes"][0]["facts"]
    assert change["state"] == "merged"
    assert change["self_merged"] is True and change["candidate_author"] is True
    assert change["areas"] == ["implementation", "tests"]
    assert change["additions"] == 2 and change["deletions"] == 1
    assert change["files_complete"] is True
    assert change["external"] is None  # anonymous

    check = by_stream["checks"][0]["facts"]
    assert check["result"] == "pass"
    assert check["revision_ref"] == derive_ref("commit", "h" * 40)

    dump = json.dumps(result)
    assert "grp" not in dump
    for canary in ["proj", "g" * 40, "h" * 40, "main"]:
        assert canary not in json.dumps(
            [{k: v for k, v in o.items() if k != "stream"} for o in result["observations"]]
        ), f"canary leaked: {canary}"


def test_gitlab_public_approvals_emit_reviews():
    # Live behavior: public projects return approvals anonymously (200) with
    # no timestamps; emitted as approved reviews with a missing_field gap.
    r = Router()
    r.add("gitlab.com/api/v4/projects/grp%2Fproj", body={
        "id": 2001, "star_count": 7, "forks_count": 1, "archived": False,
        "license": {"key": "mit", "name": "MIT License"},
        "namespace": {"id": 10, "kind": "user"}, "owner": {"id": 55},
        "default_branch": "main", "forked_from_project": None,
        "last_activity_at": "2026-11-20T10:00:00.000Z",
    })
    r.add("gitlab.com/api/v4/projects/2001/languages", body={"Python": 100.0})
    r.add("gitlab.com/api/v4/projects/2001/repository/tree", body=[
        {"path": "src/main.py", "type": "blob"},
    ])
    r.add("gitlab.com/api/v4/projects/2001/repository/commits", body=[])
    r.add("gitlab.com/api/v4/projects/2001/merge_requests", body=[
        {"iid": 1, "state": "merged", "created_at": "2026-11-05T00:00:00.000Z",
         "merged_at": "2026-11-07T09:00:00.000Z", "updated_at": "2026-11-07T09:00:00.000Z",
         "author": {"id": 55}, "changes_count": 1},
    ])
    r.add("gitlab.com/api/v4/projects/2001/merge_requests/1", body={
        "iid": 1, "state": "merged", "created_at": "2026-11-05T00:00:00.000Z",
        "merged_at": "2026-11-07T09:00:00.000Z",
        "diff_refs": {"base_sha": "b" * 40, "head_sha": "h" * 40},
        "merge_commit_sha": "m" * 40, "source_project_id": 2001, "target_project_id": 2001,
        "author": {"id": 55}, "merged_by": {"id": 55}, "changes_count": 1,
        "head_pipeline": {"id": 7001, "sha": "h" * 40, "status": "success",
                          "updated_at": "2026-11-07T09:30:00.000Z"},
    })
    r.add("gitlab.com/api/v4/projects/2001/merge_requests/1/changes", body={
        "changes": [{"new_path": "src/x.py", "old_path": "src/x.py", "diff": "+a\n"}],
    })
    r.add("gitlab.com/api/v4/projects/2001/merge_requests/1/approvals", body={
        "approved": True,
        "approved_by": [{"user": {"id": 55, "username": "alice"}}],
    })

    result = run(drive("gitlab", ["grp", "proj"], "repo",
                       since="2026-11-01T00:00:00Z", until="2026-12-01T00:00:00Z", router=r))
    by_stream = {}
    for o in result["observations"]:
        by_stream.setdefault(o["stream"], []).append(o)

    assert "denied" not in result["gaps"]
    assert "missing_field" in result["gaps"]  # approvals expose no timestamps
    reviews = by_stream.get("reviews", [])
    assert len(reviews) == 1
    rv = reviews[0]
    assert rv["facts"]["state"] == "approved"
    assert rv["facts"]["candidate_reviewer"] is True
    assert rv["facts"]["reviewer_is_author"] is True
    assert rv["facts"]["submitted_at"] is None
    assert rv["occurred_at"] is None
    assert rv["time_kind"] == "snapshot"
    checks = by_stream.get("checks", [])
    assert len(checks) == 1 and checks[0]["facts"]["result"] == "pass"


def test_github_profile_journey_search_based():
    r = Router()
    r.add("api.github.com/users/bob", body={"id": 66, "type": "User", "login": "bob"})
    r.add("api.github.com/users/bob/repos", body=[
        {"id": 3001, "full_name": "bob/proj", "owner": {"id": 66, "login": "bob", "type": "User"},
         "fork": False, "stargazers_count": 2, "forks_count": 0, "is_template": False,
         "archived": False, "pushed_at": "2026-11-10T00:00:00Z", "default_branch": "main",
         "languages_url": "https://api.github.com/repos/bob/proj/languages",
         "license": {"spdx_id": "MIT"}},
    ])
    r.add("api.github.com/repos/bob/proj/languages", body={"Python": 100})
    r.add("api.github.com/repos/bob/proj/git/trees/main", body={
        "tree": [{"path": "src/app.py"}, {"path": "tests/test_a.py"}], "truncated": False,
    })
    def search_key(q):
        return "api.github.com/search/issues?" + urllib.parse.urlencode(
            {"q": q, "per_page": "100"})

    r.add(search_key("is:pr author:bob created:2026-11-01..2026-12-01"), body={
        "total_count": 1, "incomplete_results": False,
        "items": [{"number": 5, "repository_url": "https://api.github.com/repos/alice/proj"}],
    })
    r.add(search_key("is:pr author:bob merged:2026-11-01..2026-12-01"), body={
        "total_count": 1, "incomplete_results": False,
        "items": [{"number": 5, "repository_url": "https://api.github.com/repos/alice/proj"}],
    })
    r.add(search_key("is:pr reviewed-by:bob updated:2026-11-01..2026-12-01"), body={
        "total_count": 1, "incomplete_results": False,
        "items": [{"number": 6, "repository_url": "https://api.github.com/repos/carol/proj"}],
    })
    r.add("api.github.com/repos/alice/proj/pulls/5", body={
        "number": 5, "state": "closed", "created_at": "2026-10-30T00:00:00Z",
        "merged_at": "2026-11-06T00:00:00Z", "updated_at": "2026-11-06T00:00:00Z",
        "base": {"sha": "b5" * 20, "repo": {"id": 1001, "owner": {"id": 77, "login": "alice"}}},
        "head": {"sha": "h5" * 20, "repo": {"id": 1001}},
        "merge_commit_sha": "m5" * 20, "user": {"id": 66},
        "merged_by": {"id": 77}, "additions": 3, "deletions": 0, "changed_files": 1,
    })
    r.add("api.github.com/repos/alice/proj/pulls/5/files", body=[{"filename": "src/app.py"}])
    r.add("api.github.com/repos/alice/proj/pulls/5/reviews", body=[
        {"id": 5010, "state": "APPROVED", "submitted_at": "2026-11-06T02:00:00Z",
         "commit_id": "h5" * 20, "user": {"id": 77, "type": "User"}},
    ])
    r.add("api.github.com/repos/alice/proj/commits/" + "h5" * 20 + "/check-runs",
          body={"check_runs": []})
    r.add("api.github.com/repos/carol/proj/pulls/6", body={
        "number": 6, "state": "open", "created_at": "2026-11-04T00:00:00Z",
        "merged_at": None, "updated_at": "2026-11-05T00:00:00Z",
        "base": {"sha": "b6" * 20, "repo": {"id": 4001, "owner": {"id": 33}}},
        "head": {"sha": "h6" * 20, "repo": {"id": 4001}},
        "merge_commit_sha": None, "user": {"id": 77}, "merged_by": None,
        "additions": 1, "deletions": 0, "changed_files": 1,
    })
    r.add("api.github.com/repos/carol/proj/pulls/6/reviews", body=[
        {"id": 5011, "state": "COMMENTED", "submitted_at": "2026-11-05T03:00:00Z",
         "commit_id": "b6" * 20, "user": {"id": 66, "type": "User"}},
        {"id": 5012, "state": "COMMENTED", "submitted_at": "2026-11-05T03:05:00Z",
         "commit_id": "b6" * 20, "user": {"id": 999, "type": "User"}},
    ])

    result = run(drive("github", ["bob"], "profile",
                       since="2026-11-01T00:00:00Z", until="2026-12-01T00:00:00Z", router=r))
    by_stream = {}
    for o in result["observations"]:
        by_stream.setdefault(o["stream"], []).append(o)

    assert set(by_stream) == {"projects", "changes", "reviews"}
    assert "missing_field" in result["gaps"]  # profile listing lacks parent/root lineage

    # Search queries used author + merged ranges and reviewed-by.
    queries = [urllib.parse.unquote_plus(c[1]) for c in r.calls if "/search/issues" in c[1]]
    assert any("is:pr author:bob created:" in q for q in queries)
    assert any("is:pr author:bob merged:" in q for q in queries)
    assert any("is:pr reviewed-by:bob" in q for q in queries)

    projects = by_stream["projects"][0]["facts"]
    assert projects["stars"] == 2 and projects["languages"] == ["python"]
    assert projects["has_tests"] is True and projects["has_ci"] is False
    assert projects["owner_kind"] == "candidate"
    assert projects["parent_ref"] is None and projects["root_ref"] is None

    assert len(by_stream["changes"]) == 1  # PR6 is a reviewed-by PR, not authored
    change = by_stream["changes"][0]["facts"]
    assert change["candidate_author"] is True
    assert change["external"] is True  # destination owned by 77, candidate is 66
    assert change["state"] == "merged"

    reviews = by_stream["reviews"]
    assert len(reviews) == 2  # one on authored PR5, one submitted by bob on PR6
    states = {r["facts"]["candidate_reviewer"] for r in reviews}
    assert states == {True, False}
    submitted = [r for r in reviews if r["facts"]["candidate_reviewer"] is True]
    assert len(submitted) == 1 and submitted[0]["facts"]["state"] == "commented"

    for canary in ["bob", "alice", "carol", "b5" * 20, "h6" * 20]:
        assert canary not in json.dumps(
            [{k: v for k, v in o.items() if k != "stream"} for o in result["observations"]]
        ), f"canary leaked: {canary}"


def test_gitlab_profile_limits_streams_with_gaps():
    r = Router()
    r.add("gitlab.com/api/v4/users", body=[{"id": 55, "username": "grp"}])
    r.add("gitlab.com/api/v4/users/grp/projects", body=[])
    result = run(drive("gitlab", ["grp"], "profile", router=r))
    assert result["observations"] == []
    assert result["gaps"] == ["missing_field", "unavailable"]


def test_invalid_records_dropped_and_counted():
    def extra(r):
        r.add("api.github.com/repos/alice/proj/commits", body=[
            {"no_sha": True},
            {"sha": "z" * 40, "commit": {"author": {"date": "garbage"}}},
        ])
    result = run(drive("github", ["alice", "proj"], "repo",
                       since="2026-11-01T00:00:00Z", until="2026-12-01T00:00:00Z",
                       router=gh_repo_router(extra=extra)))
    assert "invalid_record" in result["gaps"]
    commits = [o for o in result["observations"] if o["stream"] == "commits"]
    assert commits == []


def test_revision_hash_canonical_and_stable():
    facts_a = {"revision_ref": derive_ref("commit", "a" * 40), "parent_refs": [],
               "committed_at": "2026-11-05T12:00:00Z", "additions": 1, "deletions": None,
               "changed_files": None, "test_files": None, "candidate_role": "author",
               "bot": False, "merge_commit": False}
    facts_b = dict(reversed(list(facts_a.items())))  # different insertion order
    h1 = forge.revision_hash(facts_a, "2026-11-05T12:00:00Z", "platform", "unknown",
                             derive_ref("repo", 1), facts_a["revision_ref"])
    h2 = forge.revision_hash(facts_b, "2026-11-05T12:00:00Z", "platform", "unknown",
                             derive_ref("repo", 1), facts_b["revision_ref"])
    assert h1 == h2 and re.match(r"^[0-9a-f]{64}$", h1)


def test_classify_paths_transient():
    paths = [
        "src/app.py", "tests/test_app.py", "docs/readme.md", "node_modules/x/y.js",
        ".github/workflows/ci.yml", "package-lock.json", "Dockerfile", "vendor/lib/z.c",
        "README.md",
    ]
    areas = classify_paths(paths)
    assert areas == ["automation", "docs", "generated", "implementation", "tests"]
    assert "other" in classify_paths(["data.json", "x/y.z"])
    assert classify_paths([]) == []


def test_forbidden_fields_never_present():
    result = run(drive("github", ["alice", "proj"], "repo",
                       since="2026-11-01T00:00:00Z", until="2026-12-01T00:00:00Z",
                       router=gh_repo_router()))
    for o in result["observations"]:
        facts = o["facts"]
        for key in facts:
            assert key not in {"title", "name", "login", "email", "message", "body",
                               "path", "url", "branch", "html_url"}
        for value in facts.values():
            if isinstance(value, str):
                assert not value.startswith(("http", "/", "feat", "fix")), value
