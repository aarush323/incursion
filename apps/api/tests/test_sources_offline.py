"""Offline unit tests for the Module 01 live connectors.

Runs against httpx.MockTransport only; no network. Loads the connector
package from apps/api/app by path so no repository files are touched.
"""

import asyncio
import base64
import json
from datetime import datetime, timezone

import httpx

from app.collection import sources
from app.collection import sources_atcoder as ac
from app.collection import sources_codeforces as cf
from app.collection import sources_common as common
from app.collection import sources_huggingface as hf
from app.collection import sources_kaggle as kg
from app.collection import sources_pypi as py

cf._pacer = common.Pacer(0.0)
ac._pacer = common.Pacer(0.0)

CANARIES = ["alice@example.com", "Alice Nguyen", "+91-9876543210", "secret-token-xyz"]

def run(coro):
    return asyncio.run(coro)

def client_for(handler, base_url):
    return httpx.AsyncClient(transport=httpx.MockTransport(handler), base_url=base_url)

def assert_no_canaries(observations):
    blob = json.dumps(observations, sort_keys=True)
    for canary in CANARIES:
        assert canary not in blob, f"canary {canary!r} leaked into observations"
    handles = ["tourist", "alice"]
    # handles/names must never appear as values
    for obs in observations:
        for value in obs.values():
            assert not (isinstance(value, str) and value in handles), f"handle leaked: {value}"
    return True

def assert_envelope(obs):
    assert set(obs) == {"id", "source", "stream", "event_ref", "artifact_ref",
                        "occurred_at", "authority", "origin", "ownership", "facts"}
    assert obs["origin"] == "api"
    assert obs["occurred_at"].endswith("Z")
    datetime.fromisoformat(obs["occurred_at"].replace("Z", "+00:00"))
    return obs

def facts_keys(obs):
    return list(obs["facts"].keys())

# ---------- common / dispatch ----------

def test_collect_validation_errors():
    async def main():
        try:
            await sources.collect("nope", "x")
            raise AssertionError("expected ValueError")
        except ValueError:
            pass
        try:
            await sources.collect("codeforces", "")
            raise AssertionError("expected ValueError")
        except ValueError:
            pass
        try:
            await sources.collect("codeforces", "tourist", since="2024-01-01")
            raise AssertionError("expected ValueError (naive)")
        except ValueError:
            pass
        try:
            await sources.collect(
                "codeforces", "tourist", since="2024-02-01T00:00:00Z", until="2024-01-01T00:00:00Z"
            )
            raise AssertionError("expected ValueError (reversed)")
        except ValueError:
            pass
    run(main())

def test_parse_window_clamps_future_until():
    floor, ceil = common.parse_window(None, "2099-01-01T00:00:00Z")
    assert ceil <= common.now_utc().timestamp()

# ---------- Codeforces ----------

CF_SUBMISSIONS = [
    {"id": 100, "creationTimeSeconds": 1700000100, "verdict": "OK",
     "programmingLanguage": "GNU C++17",
     "problem": {"contestId": 1800, "index": "A", "rating": 1200, "tags": ["dp", "math", "greedy"]},
     "author": {"participantType": "CONTESTANT", "members": [{"handle": "tourist"}]}},
    {"id": 99, "creationTimeSeconds": 1700000050, "verdict": "TESTING",
     "programmingLanguage": "Python 3",
     "problem": {"contestId": 1800, "index": "B"},
     "author": {"participantType": "CONTESTANT", "members": [{"handle": "tourist"}]}},
    {"id": 98, "creationTimeSeconds": 1699999990, "verdict": "WEIRD_VERDICT",
     "programmingLanguage": "Java 11",
     "problem": {"contestId": 1799, "index": "A", "tags": ["graphs"]},
     "author": {"participantType": "VIRTUAL", "members": [{"handle": "tourist"}, {"handle": "teammate"}]}},
    {"id": 97, "creationTimeSeconds": 1699999800, "verdict": "OK",
     "programmingLanguage": "Python 3",
     "problem": {"contestId": 1799, "index": "B"},
     "author": {"participantType": "PRACTICE", "members": [{"handle": "tourist"}]}},
]

def cf_handler(request):
    params = dict(request.url.params)
    path = request.url.path
    if path == "/api/user.status":
        if params.get("includeSources") == "true":
            assert params.get("count") == "1"
            if params.get("apiKey") is not None:
                sig = params["apiSig"]
                assert len(sig) == 6 + 128
                assert sig[:6].isalnum()
                assert int(params["time"]) > 0
                assert "apiSig" not in params["time"]
            return httpx.Response(200, json={"status": "OK", "result": [CF_SUBMISSIONS[0]]})
        start = int(params.get("from", "1"))
        if start == 1:
            return httpx.Response(200, json={"status": "OK", "result": CF_SUBMISSIONS[:3]})
        return httpx.Response(200, json={"status": "OK", "result": CF_SUBMISSIONS[2:4]})
    if path == "/api/user.rating":
        return httpx.Response(200, json={"status": "OK", "result": [
            {"contestId": 1800, "ratingUpdateTimeSeconds": 1700000000,
             "oldRating": 1100, "newRating": 1200, "rank": 500},
            {"contestId": 1500, "ratingUpdateTimeSeconds": 1600000000,
             "oldRating": 1000, "newRating": 1100, "rank": 900},
            {"contestId": 1700, "ratingUpdateTimeSeconds": 1699999500,
             "oldRating": 1050, "rank": 700},
        ]})
    return httpx.Response(404, json={})

def test_codeforces_submissions_and_ratings():
    async def main():
        client = client_for(cf_handler, cf.BASE_URL)
        result = await cf.collect("tourist", since=1699999900, until=1700000200, client=client)
        subs = [o for o in result["observations"] if o["stream"] == "submissions"]
        ratings = [o for o in result["observations"] if o["stream"] == "ratings"]
        assert len(subs) == 2  # TESTING skipped, id 97 outside window, overlap deduped
        accepted = [s for s in subs if s["facts"]["verdict"] == "accepted"]
        other = [s for s in subs if s["facts"]["verdict"] == "other"]
        assert len(accepted) == 1 and len(other) == 1
        assert "schema_drift" in result["gaps"]  # WEIRD_VERDICT
        assert accepted[0]["facts"]["language"] == "cpp"
        assert accepted[0]["facts"]["difficulty"] == 1200
        assert accepted[0]["facts"]["tags"] == ["dp", "math", "other"]
        assert accepted[0]["facts"]["participant_kind"] == "contest"
        assert accepted[0]["facts"]["team"] is False
        assert other[0]["facts"]["team"] is True
        assert other[0]["facts"]["participant_kind"] == "virtual"
        assert other[0]["facts"]["language"] == "java"
        assert len(ratings) == 1
        assert ratings[0]["facts"] == {
            "contest_ref": common.ref("codeforces:contest:1800"),
            "before": 1100, "after": 1200, "rank": 500,
        }
        assert "invalid_record" in result["gaps"]  # rating row without newRating
        for obs in result["observations"]:
            assert obs["ownership"] == "unknown"
            assert_envelope(obs)
        assert_no_canaries(result["observations"])
        ids = [o["id"] for o in subs]
        assert len(ids) == len(set(ids))
        await client.aclose()
    run(main())

def test_codeforces_signed_ownership():
    async def main():
        client = client_for(cf_handler, cf.BASE_URL)
        result = await cf.collect("tourist", token="key123:secret456", client=client)
        for obs in result["observations"]:
            assert obs["ownership"] == "confirmed"
        assert "denied" not in result["gaps"]
        await client.aclose()
    run(main())

def test_codeforces_rate_limit_failed():
    def handler(request):
        return httpx.Response(200, json={"status": "FAILED", "comment": "Call limit exceeded"})
    async def main():
        client = client_for(handler, cf.BASE_URL)
        result = await cf.collect("tourist", client=client)
        assert result["observations"] == []
        assert "rate_limited" in result["gaps"]
        await client.aclose()
    run(main())

def test_codeforces_bad_token():
    async def main():
        try:
            await cf.collect("tourist", token="nocolon")
            raise AssertionError("expected ValueError")
        except ValueError:
            pass
    run(main())

# ---------- AtCoder ----------

def atcoder_handler(request):
    path = request.url.path
    if path == "/atcoder/resources/problem-models.json":
        return httpx.Response(200, json={
            "abc180_a": {"difficulty": -12.5, "is_experimental": False},
            "arc001_a": {"difficulty": 100.0, "is_experimental": True},
        })
    if path == "/atcoder/atcoder-api/v3/user/submissions":
        from_second = int(dict(request.url.params).get("from_second", "0"))
        if from_second <= 1700000000:
            return httpx.Response(200, json=[
                {"id": 1, "epoch_second": 1700000000, "problem_id": "abc180_a", "contest_id": "abc180",
                 "language": "C++ (GCC 9.2.1)", "result": "AC"},
                {"id": 2, "epoch_second": 1700000000, "problem_id": "arc001_a", "contest_id": "arc001",
                 "language": "Python (3.8.2)", "result": "WJ"},
                {"id": 3, "epoch_second": 1700000100, "problem_id": "arc001_a", "contest_id": "arc001",
                 "language": "Python (3.8.2)", "result": "WA"},
            ])
        if from_second == 1700000100:
            return httpx.Response(200, json=[
                {"id": 3, "epoch_second": 1700000100, "problem_id": "arc001_a", "contest_id": "arc001",
                 "language": "Python (3.8.2)", "result": "WA"},
                {"id": 4, "epoch_second": 1700000200, "problem_id": "abc181_b", "contest_id": "abc181",
                 "language": "Rust (1.42.0)", "result": "TLE"},
            ])
        return httpx.Response(200, json=[])
    return httpx.Response(404, json={})

def test_atcoder_submissions():
    async def main():
        client = client_for(atcoder_handler, ac.BASE_URL)
        result = await ac.collect("tourist", since=1699999900, until=1700000150, client=client)
        subs = result["observations"]
        assert len(subs) == 2  # WJ skipped, epoch 1700000200 beyond until
        by_verdict = {s["facts"]["verdict"] for s in subs}
        assert by_verdict == {"accepted", "wrong"}
        first = subs[0]
        assert first["facts"]["difficulty"] == -12.5
        assert first["facts"]["language"] == "cpp"
        assert first["facts"]["tags"] == []
        assert first["facts"]["participant_kind"] is None
        assert first["facts"]["team"] is None
        assert first["authority"] == "mirror"
        assert first["ownership"] == "unknown"
        assert first["facts"]["contest_ref"] == common.ref("atcoder:contest:abc180")
        wrong = [s for s in subs if s["facts"]["verdict"] == "wrong"][0]
        assert wrong["facts"]["difficulty"] is None  # experimental problem
        for obs in subs:
            assert_envelope(obs)
        await client.aclose()
    run(main())

def test_atcoder_cursor_stall():
    rows = [{"id": i, "epoch_second": 1700000000, "problem_id": "abc180_a",
             "contest_id": "abc180", "language": "C++", "result": "AC"} for i in range(500)]
    def handler(request):
        path = request.url.path
        if path == "/atcoder/resources/problem-models.json":
            return httpx.Response(200, json={"abc180_a": {"difficulty": 10.0, "is_experimental": False}})
        return httpx.Response(200, json=rows)
    async def main():
        client = client_for(handler, ac.BASE_URL)
        result = await ac.collect("tourist", client=client)
        assert "cursor_stalled" in result["gaps"]
        assert len(result["observations"]) == 500
        await client.aclose()
    run(main())

def test_atcoder_unknown_user():
    def handler(request):
        return httpx.Response(404, json={})
    async def main():
        client = client_for(handler, ac.BASE_URL)
        result = await ac.collect("nosuchuser", client=client)
        assert result["observations"] == []
        assert "unavailable" in result["gaps"]
        await client.aclose()
    run(main())

# ---------- Hugging Face ----------

HF_COMMITS = {
    "c3": {"id": "c3", "date": "2024-05-01T10:00:00.000Z",
           "authors": [{"user": "alice", "fullname": "Alice Nguyen"}], "parents": ["c2"]},
    "c2": {"id": "c2", "date": "2023-01-01T00:00:00.000Z",
           "authors": [{"user": "system"}], "parents": ["c1"]},
    "c1": {"id": "c1", "date": "2020-01-01T00:00:00.000Z",
           "authors": [{"user": "alice"}], "parents": []},
}

def hf_handler(request):
    path = request.url.path
    if path == "/api/whoami-v2":
        if request.headers.get("Authorization") == "Bearer tok":
            return httpx.Response(200, json={"name": "alice", "email": "alice@example.com",
                                             "fullname": "Alice Nguyen", "auth": {"accessToken": "secret-token-xyz"}})
        return httpx.Response(401, json={"error": "invalid token"})
    if path == "/api/models/org/repo" or path == "/api/datasets/org/repo":
        return httpx.Response(200, json={
            "id": "org/repo", "sha": "c3",
            "evalResults": [
                {"filename": ".eval_results/community.yaml", "verified": False, "pullRequest": 123,
                 "data": {"dataset": {"id": "bench/x", "task_id": "main"}, "value": 0.9,
                          "date": "2024-05-02T00:00:00Z"}},
                {"filename": ".eval_results/verified.yaml", "verified": True,
                 "data": {"dataset": {"id": "bench/y", "task_id": "accuracy"}, "value": 0.8,
                          "date": "2024-05-02T00:00:00Z"}},
                {"filename": ".eval_results/plain.yaml", "verified": False,
                 "data": {"dataset": {"id": "bench/z", "task_id": "f1"}, "value": 0.62,
                          "date": "2024-05-03T00:00:00Z"}},
                {"filename": ".eval_results/bad.yaml", "verified": False,
                 "data": {"dataset": {"id": "bench/w", "task_id": "main"}, "value": "not-a-number"}},
                {"filename": ".eval_results/broken.yaml", "verified": False,
                 "error": "server-side validation failed"},
            ],
        })
    if path.startswith("/api/models/org/repo/commits/") or path.startswith("/api/datasets/org/repo/commits/"):
        return httpx.Response(200, json=[HF_COMMITS["c3"], HF_COMMITS["c2"], HF_COMMITS["c1"]])
    return httpx.Response(404, json={"error": "not found"})

def test_huggingface_versions_and_metrics_anonymous():
    async def main():
        client = client_for(hf_handler, hf.BASE_URL)
        result = await hf.collect(
            "https://huggingface.co/datasets/org/repo",
            since=common.iso_to_epoch("2021-01-01T00:00:00Z"), client=client,
        )
        versions = [o for o in result["observations"] if o["stream"] == "versions"]
        metrics = [o for o in result["observations"] if o["stream"] == "metrics"]
        assert len(versions) == 2  # c3, c2; c1 below floor
        assert versions[0]["facts"]["revision_ref"] == common.ref("hf:commit:org/repo:c3")
        assert versions[0]["facts"]["parent_ref"] == common.ref("hf:commit:org/repo:c2")
        assert versions[0]["facts"]["artifact_type"] == "dataset"
        assert versions[0]["facts"]["candidate_author"] is None
        assert versions[0]["ownership"] == "unknown"
        assert len(metrics) == 2  # pr_ excluded, bad value skipped
        contexts = {m["facts"]["context"] for m in metrics}
        assert contexts == {"independent", "reported"}
        assert {m["facts"]["metric"] for m in metrics} == {"accuracy", "f1"}
        for obs in result["observations"]:
            assert_envelope(obs)
        assert_no_canaries(result["observations"])
        await client.aclose()
    run(main())

def test_huggingface_authenticated_attribution():
    async def main():
        client = client_for(hf_handler, hf.BASE_URL)
        result = await hf.collect("org/repo", token="tok", since=common.iso_to_epoch("2021-01-01T00:00:00Z"), client=client)
        versions = [o for o in result["observations"] if o["stream"] == "versions"]
        assert versions[0]["facts"]["candidate_author"] is True
        assert versions[0]["ownership"] == "confirmed"
        assert versions[1]["facts"]["candidate_author"] is False  # system author
        assert versions[1]["ownership"] == "unknown"
        assert_no_canaries(result["observations"])
        await client.aclose()
    run(main())

def test_huggingface_rate_limit_header():
    def handler(request):
        return httpx.Response(200, json={"id": "org/repo", "sha": "c3"},
                              headers={"RateLimit": "api;r=0;t=137"})
    async def main():
        client = client_for(handler, hf.BASE_URL)
        result = await hf.collect("org/repo", client=client)
        assert result["observations"] == []
        assert "rate_limited" in result["gaps"]
        await client.aclose()
    run(main())

def test_huggingface_missing_repo():
    def handler(request):
        return httpx.Response(404, json={"error": "Repository not found"})
    async def main():
        client = client_for(handler, hf.BASE_URL)
        result = await hf.collect("org/gone", client=client)
        assert result["observations"] == []
        assert "unavailable" in result["gaps"]
        await client.aclose()
    run(main())

def test_huggingface_bad_token():
    async def main():
        client = client_for(hf_handler, hf.BASE_URL)
        result = await hf.collect("org/repo", token="wrong", client=client)
        assert "denied" in result["gaps"]
        versions = [o for o in result["observations"] if o["stream"] == "versions"]
        for obs in versions:
            assert obs["facts"]["candidate_author"] is None
        await client.aclose()
    run(main())

# ---------- Kaggle ----------

def kaggle_handler(request):
    path = request.url.path
    params = dict(request.url.params)
    if path == "/api/v1/kernels/list":
        assert request.headers.get("Authorization") == "Basic " + base64.b64encode(b"user:key").decode()
        return httpx.Response(200, json=[
            {"ref": "user/kernel1", "title": "Alice kernel", "author": "user",
             "lastRunTime": "2024-06-01T00:00:00Z", "totalVotes": 3, "versionNumber": 5},
            {"ref": "user/kernel3", "title": "No version", "author": "user",
             "lastRunTime": "2024-06-05T00:00:00Z", "totalVotes": 1},
            {"ref": "other/kernel2", "title": "Someone else", "author": "otheruser",
             "lastRunTime": "2024-06-02T00:00:00Z", "totalVotes": 9, "versionNumber": 2},
        ])
    if path == "/api/v1/competitions/list":
        return httpx.Response(200, json=[
            {"ref": "titanic", "deadline": "2025-01-01T00:00:00Z", "category": "Getting Started",
             "reward": "Knowledge", "teamCount": 1000, "userHasEntered": True, "userRank": "120"},
            {"ref": "housing", "deadline": "2025-01-01T00:00:00Z", "category": "Playground",
             "reward": "Kudos", "teamCount": 500, "userHasEntered": False, "userRank": None},
        ])
    if path == "/api/v1/competitions/submissions/list/titanic":
        return httpx.Response(200, json=[
            {"ref": "sub1", "fileName": "submission.csv", "date": "2024-06-02T00:00:00Z",
             "description": "try", "status": "complete", "publicScore": "0.8", "privateScore": None},
            {"ref": "sub2", "fileName": "submission2.csv", "date": "2024-06-03T00:00:00Z",
             "description": "try2", "status": "complete", "publicScore": "0.9", "privateScore": "0.85"},
        ])
    return httpx.Response(404, json={})

def test_kaggle_full_flow():
    async def main():
        client = client_for(kaggle_handler, kg.BASE_URL)
        result = await kg.collect("https://www.kaggle.com/user", token="user:key",
                                  since=common.iso_to_epoch("2024-01-01T00:00:00Z"), client=client)
        versions = [o for o in result["observations"] if o["stream"] == "versions"]
        metrics = [o for o in result["observations"] if o["stream"] == "metrics"]
        assert len(versions) == 2  # otheruser excluded
        assert {v["facts"]["candidate_author"] for v in versions} == {True}
        assert all(v["facts"]["parent_ref"] is None for v in versions)
        assert all(v["facts"]["artifact_type"] == "notebook" for v in versions)
        assert "missing_field" in result["gaps"]
        rank = [m for m in metrics if m["facts"]["metric"] == "rank"]
        scores = [m for m in metrics if m["facts"]["metric"] == "other"]
        assert len(rank) == 1 and rank[0]["facts"]["value"] == 120.0
        assert rank[0]["ownership"] == "unknown"  # team rank
        assert {(s["facts"]["context"], s["facts"]["value"]) for s in scores} == {
            ("public", 0.8), ("public", 0.9), ("private", 0.85)}
        assert all(s["ownership"] == "confirmed" for s in scores)
        assert all(s["facts"]["revision_ref"] is None for s in scores)
        for obs in result["observations"]:
            assert_envelope(obs)
        assert_no_canaries(result["observations"])
        await client.aclose()
    run(main())

def test_kaggle_unauthenticated_denied():
    def handler(request):
        return httpx.Response(401, json={"message": "Unauthorized"})
    async def main():
        client = client_for(handler, kg.BASE_URL)
        result = await kg.collect("user", client=client)
        assert result["observations"] == []
        assert "denied" in result["gaps"]
        await client.aclose()
    run(main())

def test_kaggle_submission_page_loop():
    rows = [{"ref": f"s{i}", "fileName": f"f{i}.csv", "date": "2024-06-02T00:00:00Z",
             "publicScore": "0.5", "privateScore": None} for i in range(100)]
    def handler(request):
        path = request.url.path
        if path == "/api/v1/kernels/list":
            return httpx.Response(200, json=[])
        if path == "/api/v1/competitions/list":
            return httpx.Response(200, json=[{"ref": "c1", "userHasEntered": True, "userRank": "5"}])
        if path == "/api/v1/competitions/submissions/list/c1":
            return httpx.Response(200, json=rows)
        return httpx.Response(404, json={})
    async def main():
        client = client_for(handler, kg.BASE_URL)
        result = await kg.collect("user", token="user:key", client=client)
        assert "cursor_stalled" in result["gaps"]
        await client.aclose()
    run(main())

# ---------- PyPI ----------

PYPI_JSON = {
    "info": {"name": "demo", "author": "Alice Nguyen", "author_email": "alice@example.com",
             "maintainer": "Alice Nguyen <alice@example.com>"},
    "releases": {
        "1.0": [
            {"filename": "demo-1.0-py3-none-any.whl",
             "digests": {"sha256": "a" * 64, "md5": "x"},
             "upload_time_iso_8601": "2024-05-01T00:00:00Z"},
            {"filename": "demo-1.0.tar.gz",
             "digests": {"sha256": "b" * 64},
             "upload_time_iso_8601": "2024-05-01T00:05:00Z"},
        ],
        "0.9": [
            {"filename": "demo-0.9.tar.gz",
             "digests": {"sha256": "c" * 64},
             "upload_time_iso_8601": "2023-01-01T00:00:00Z"},
        ],
    },
}

PROVENANCE_OK = {
    "version": 1,
    "attestation_bundles": [
        {"publisher": {"kind": "GitHub", "repository": "org/demo", "repository_id": "1",
                       "workflow": "release.yml", "environment": "release"},
         "attestations": [{"version": 1, "envelope": {}, "verification_material": {}}]},
    ],
}

def pypi_handler(request):
    path = request.url.path
    if path == "/pypi/demo/json":
        return httpx.Response(200, json=PYPI_JSON)
    if path.startswith("/integrity/demo/1.0/") and path.endswith("/provenance"):
        assert request.headers.get("Accept") == "application/vnd.pypi.integrity.v1+json"
        return httpx.Response(200, json=PROVENANCE_OK)
    if path.startswith("/integrity/demo/0.9/"):
        return httpx.Response(404, json={"message": "No provenance for this file"})
    return httpx.Response(404, json={})

def test_pypi_releases_and_provenance():
    async def main():
        client = client_for(pypi_handler, py.BASE_URL)
        result = await py.collect("https://pypi.org/project/demo/",
                                  since=common.iso_to_epoch("2024-01-01T00:00:00Z"), client=client)
        releases = result["observations"]
        assert len(releases) == 2  # 0.9 outside window
        assert all(r["stream"] == "releases" for r in releases)
        assert all(r["facts"]["version_ref"] == common.ref("pypi:version:demo:1.0") for r in releases)
        assert all(r["facts"]["workflow_ref"] == common.workflow_ref("release.yml") for r in releases)
        try:
            import pypi_attestations  # noqa: F401
            expected = "invalid"  # fake bundle fails verification
        except ImportError:
            expected = "unavailable"  # no verifier lib
        assert all(r["facts"]["attestation"] == expected for r in releases)
        assert all(r["ownership"] == "unknown" for r in releases)
        for obs in releases:
            assert_envelope(obs)
        assert_no_canaries(releases)
        await client.aclose()

        # unwindowed: the 0.9 release is included and its provenance 404s
        client = client_for(pypi_handler, py.BASE_URL)
        result = await py.collect("demo", client=client)
        assert len(result["observations"]) == 3
        assert "unavailable" in result["gaps"]
        await client.aclose()
    run(main())

def test_pypi_version_constraint():
    async def main():
        client = client_for(pypi_handler, py.BASE_URL)
        result = await py.collect("https://pypi.org/project/demo/0.9/", client=client)
        versions = {o["facts"]["version_ref"] for o in result["observations"]}
        assert versions == {common.ref("pypi:version:demo:0.9")}
        await client.aclose()
    run(main())

def test_pypi_provenance_403():
    def handler(request):
        path = request.url.path
        if path == "/pypi/demo/json":
            return httpx.Response(200, json=PYPI_JSON)
        return httpx.Response(403, json={"message": "Provenance temporarily disabled"})
    async def main():
        client = client_for(handler, py.BASE_URL)
        result = await py.collect("demo", since=common.iso_to_epoch("2024-01-01T00:00:00Z"), client=client)
        assert "unavailable" in result["gaps"]
        assert "upstream_error" in result["gaps"]
        assert all(o["facts"]["attestation"] == "unavailable" for o in result["observations"])
        await client.aclose()
    run(main())

def test_pypi_unknown_project():
    def handler(request):
        return httpx.Response(404, json={"message": "Not Found"})
    async def main():
        client = client_for(handler, py.BASE_URL)
        result = await py.collect("no-such-project-xyz", client=client)
        assert result["observations"] == []
        assert "unavailable" in result["gaps"]
        await client.aclose()
    run(main())

# ---------- determinism ----------

def test_repeated_collection_is_deterministic():
    async def main():
        client1 = client_for(cf_handler, cf.BASE_URL)
        client2 = client_for(cf_handler, cf.BASE_URL)
        first = await cf.collect("tourist", since=1699999900, until=1700000200, client=client1)
        second = await cf.collect("tourist", since=1699999900, until=1700000200, client=client2)
        assert first["observations"] == second["observations"]
        assert first["gaps"] == second["gaps"]
        await client1.aclose()
        await client2.aclose()
    run(main())


if __name__ == "__main__":
    tests = [value for name, value in sorted(globals().items())
             if name.startswith("test_") and callable(value)]
    failures = 0
    for test in tests:
        try:
            test()
            print(f"PASS {test.__name__}")
        except Exception as exc:
            failures += 1
            print(f"FAIL {test.__name__}: {type(exc).__name__}: {exc}")
    print(f"\n{len(tests) - failures}/{len(tests)} passed")
    sys.exit(1 if failures else 0)
