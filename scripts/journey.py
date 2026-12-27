"""Browser acceptance on an isolated fixture stack only. Run with the API venv."""

import os
from pathlib import Path
from uuid import uuid4
import base64
import json
import re
import time
from playwright.sync_api import sync_playwright, expect

origin = os.environ.get("FIELD_TEST_ORIGIN", "http://127.0.0.1:3000")
if not re.fullmatch(r"http://127\.0\.0\.1:[0-9]+", origin):
    raise ValueError("A loopback server is required")
accounts = dict(
    line.split()
    for line in Path(os.environ["FIELD_TEST_ACCESS"]).read_text().splitlines()
)
title = "Platform engineer " + uuid4().hex[:6]


def click(page, name):
    page.get_by_role("button", name=name, exact=True).first.click()


def login(browser, kind):
    page = browser.new_page(viewport={"width": 1440, "height": 900})
    page.set_default_timeout(12000)
    page.goto(origin + "/login")
    assert page.request.get(origin + "/v1/health").json()["synthetic"]
    email = kind + "@fieldmark.example"
    page.locator("input[name=email]").fill(email)
    page.locator("input[name=password]").fill(accounts[email])
    click(page, "Sign in")
    page.wait_for_url(re.compile(r"/(work/roles|work/reviews|passport)$"))
    return page


def get(page, path):
    return page.request.get(origin + "/v1" + path)


def mobile(page):
    page.set_viewport_size({"width": 390, "height": 844})
    page.wait_for_timeout(150)
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), (
        "mobile overflow"
    )
    page.set_viewport_size({"width": 1440, "height": 900})


SKILL_TAGS = ["redis", "python", "sql", "testing", "caching", "graphs", "ml"]
ACTIVE_STATES = {"queued", "running"}


def settle_activity(page, analysis_id, timeout_ms=180000):
    deadline = time.monotonic() + timeout_ms / 1000
    while True:
        activity = get(page, "/analyses/" + analysis_id + "/activity").json()
        if (
            activity["relevance"] not in ACTIVE_STATES
            and activity["brief"] not in ACTIVE_STATES
        ):
            return activity
        if time.monotonic() > deadline:
            return activity
        page.wait_for_timeout(2000)


def settle_brief(page, analysis_id, require_ready, timeout_ms=180000):
    deadline = time.monotonic() + timeout_ms / 1000
    while True:
        envelope = get(page, "/analyses/" + analysis_id + "/brief").json()
        state = envelope["state"]
        settled = state not in ACTIVE_STATES and (not require_ready or state == "ready")
        if settled or time.monotonic() > deadline:
            return envelope
        page.wait_for_timeout(2000)


def collect(page, example):
    click(page, "Add evidence")
    page.get_by_role("checkbox", name="Rings", exact=True).check()
    page.get_by_label("Rings example").select_option(example)
    page.get_by_role("checkbox", name=re.compile("Recovered from a failure")).check()
    page.get_by_role("checkbox", name=re.compile("I authorise")).check()
    with page.expect_response("**/v1/collection/batches") as response:
        click(page, "Start collection")
    assert response.value.status == 202
    posted = json.loads(response.value.request.post_data or "{}")
    assert posted["skills"] == SKILL_TAGS, posted.get("skills")
    assert posted["summary_disclosure"] == "brief-v1", posted.get("summary_disclosure")
    batch = response.value.json()["batch_id"]
    for _ in range(40):
        row = get(page, "/collection/batches/" + batch).json()
        if row["status"] in ("complete", "partial", "failed"):
            break
        page.wait_for_timeout(500)
    assert row["status"] == "complete", row["status"]
    page.reload()
    return get(page, "/analyses/" + row["analysis_id"]).json()


def share(page, employer=False):
    click(page, "Choose skills to share")
    dialog = page.get_by_role("dialog")
    dialog.get_by_role("checkbox", name=re.compile("Debugging")).check()
    if employer:
        dialog.locator("select").select_option(
            label="Summit Systems · " + title + " · v1"
        )
        dialog.get_by_label("Name (optional)").fill("Synthetic Canary")
        dialog.get_by_label("College (optional)").fill("Private Campus")
    click(page, "Preview card")
    expect(dialog.get_by_text("Confirm your share")).to_be_visible()
    with page.expect_response("**/v1/cards") as response:
        click(page, "Share with employer" if employer else "Create public link")
    assert response.value.status == 201, response.value.status
    expect(dialog).to_have_count(0)
    return response.value.json()


def evaluation_profiles(report):
    """Total held-out profiles in a report, tolerating a renamed field."""
    dataset = report.get("dataset") or {}
    for source in (dataset, report):
        for key in ("profile_count", "total_profiles", "profiles", "submitted"):
            value = source.get(key)
            if isinstance(value, int):
                return value
    holdout = report.get("holdout") or {}
    submitted = (holdout.get("metrics") or {}).get("submitted")
    return submitted if isinstance(submitted, int) else 0


def note_bodies(page, path, attempts=12):
    """Read the private note list, allowing a just-written note to commit."""
    bodies = []
    for _ in range(attempts):
        response = get(page, path)
        assert response.status == 200, response.status
        bodies = [note.get("body") for note in response.json()]
        if any(body for body in bodies):
            return bodies
        page.wait_for_timeout(500)
    return bodies


def check_evaluation(browser):
    """The public benchmark report must be measurable, not a placeholder."""
    page = browser.new_page()
    page.set_default_timeout(12000)
    response = get(page, "/public/evaluation")
    assert response.status == 200, response.status
    payload = response.json()
    report = payload["report"] if isinstance(payload.get("report"), dict) else payload
    profiles = evaluation_profiles(report)
    assert profiles >= 30, report
    holdout = report.get("holdout") or {}
    coverage = (holdout.get("metrics") or {}).get("decision_coverage") or {}
    assert isinstance(coverage.get("numerator"), int), holdout
    assert coverage.get("denominator", 0) >= 30, coverage
    matrix = holdout.get("confusion_matrix") or {}
    counted = sum(
        count
        for row in matrix.values()
        for count in (row or {}).values()
        if isinstance(count, int)
    )
    assert counted == profiles, (counted, profiles)
    baseline = report.get("baseline_comparison") or {}
    assert baseline.get("metrics"), baseline
    page.goto(origin + "/evaluation")
    expect(page.get_by_text("Decision coverage", exact=True).first).to_be_visible(
        timeout=20000
    )
    expect(page.get_by_text("Confusion matrix", exact=True).first).to_be_visible()
    expect(page.get_by_text("Baseline comparison", exact=True).first).to_be_visible()
    mobile(page)
    print("Public evaluation report and page passed", profiles, "held-out profiles")


def journey(browser):
    check_evaluation(browser)
    manager = login(browser, "manager")
    manager.locator('a[href="/work/roles/new"]').first.click()
    manager.locator("#re-title").fill(title)
    manager.locator("#re-jd").fill(
        "Debugging is required. SQL is preferred. Debugging is required."
    )
    captured = {}

    def capture(response):
        for kind in ("extract", "priorities", "weights"):
            if re.search(r"/v1/roles/" + kind + r"$", response.url):
                try:
                    captured[kind] = response.json()
                except Exception:
                    captured[kind] = None

    manager.on("response", capture)
    click(manager, "Build rubric")
    targets = manager.locator('select[aria-label^="Target level"]')
    expect(targets).to_have_count(2, timeout=85000)
    for target in targets.all():
        target.select_option("3")
    deadline = time.monotonic() + 90
    while "priorities" not in captured and time.monotonic() < deadline:
        manager.wait_for_timeout(500)
    assert "priorities" in captured, "Build rubric never requested skill priorities"
    inference = captured["priorities"]["inference"]
    assert inference in {"model", "disabled", "unresolved"}
    # Build rubric auto-runs priorities then weights; wait for that draft to settle.
    expect(
        manager.get_by_role("button", name="Preview weights", exact=True)
    ).to_be_visible(timeout=90000)
    click(manager, "Set SQL priority to Core")
    click(manager, "Set Debugging priority to Supporting")
    preview = manager.get_by_role("button", name="Preview weights", exact=True)
    expect(preview).to_be_enabled(timeout=90000)
    with manager.expect_response("**/v1/roles/weights") as response:
        preview.click()
    proposed = response.value.json()
    assert proposed["inference"] == "confirmed"
    weights = {r["skill"]: r["weight"] for r in proposed["rows"]}
    assert weights == {"sql": 83, "debugging": 17}, weights
    click(manager, "Apply weights")
    print("Priority source", inference, "and manual override passed")
    with manager.expect_response("**/v1/roles") as response:
        click(manager, "Publish role")
    role = response.value.json()
    assert {r["skill"]: r["weight"] for r in role["requirements"]} == weights
    code = manager.locator(".codeBox").inner_text()
    manager.goto(origin + "/work/roles/" + role["id"])
    question = manager.get_by_placeholder(re.compile("Show candidates"))
    question.fill("Show SQL and private notes")
    with manager.expect_response("**/assistant") as response:
        click(manager, "Ask")
    assert response.value.json() == {"state": "refused"}
    question.fill("Demonstrated SQL and unknown debugging")
    manager.get_by_role("checkbox", name=re.compile("Use DeepSeek Flash")).check()
    with manager.expect_response("**/assistant", timeout=60000) as response:
        click(manager, "Ask")
    answer = response.value.json()
    assert set(answer) == {"state", "inference"}
    if inference == "model":
        assert answer == {"state": "suppressed", "inference": "model"}, answer
    elif inference == "disabled":
        assert answer == {"state": "clarify", "inference": "disabled"}, answer
    print("Private filter refusal and mixed evidence search", answer["state"])
    mobile(manager)
    candidate = login(browser, "candidate")
    candidate.goto(origin + "/invite#" + code)
    expect(candidate.get_by_text(title, exact=True)).to_be_visible()
    click(candidate, "Accept invitation")
    candidate.wait_for_url("**/passport")
    print("Role, extraction, invitation and preview passed")
    report = collect(candidate, "summit")
    assert report["report"]["claims"][0]["label"] == "supported"
    assert {e["source"] for e in report["events"]} == {"rings"}
    click(candidate, "View evidence")
    expect(candidate.get_by_text("Debugging", exact=True).first).to_be_visible()
    activity = settle_activity(candidate, report["id"])
    envelope = settle_brief(candidate, report["id"], inference == "model")
    if inference == "model":
        assert activity["relevance"] in {"ready", "partial"}, activity
        assert activity["brief"] == "ready", activity
        assert envelope["state"] == "ready", envelope["state"]
        assert envelope["brief"]["citations"], envelope["brief"]
        assert envelope["brief"]["shared"] is False
        assert envelope["brief"].get("narrative_en", "").strip(), envelope["brief"]
        assert envelope["brief"].get("narrative_hi", "").strip(), envelope["brief"]
        relevance_text = (
            "finished with some observations left unresolved"
            if activity["relevance"] == "partial"
            else "The relevance check is complete."
        )
    elif inference == "disabled":
        assert activity["relevance"] == "disabled", activity
        assert activity["brief"] in {"disabled", "unresolved", "not_requested"}, activity
        assert envelope["brief"] is None, envelope
        relevance_text = "Relevance checks are not configured in this environment."
    else:
        assert report["report"], "evidence analysis must remain present"
        assert activity["relevance"] == "unresolved", activity
        assert activity["brief"] == "unresolved", activity
        assert envelope["brief"] is None, envelope
        relevance_text = "No suggestion was saved, and the evidence is unchanged."
    print("Activity relevance", activity["relevance"], "and brief", activity["brief"])
    mobile(candidate)
    candidate.reload()
    click(candidate, "View evidence")
    expect(candidate.get_by_text(re.compile(re.escape(relevance_text)))).to_be_visible()
    candidate.reload()
    card = share(candidate)
    public = browser.new_page()
    public.set_default_timeout(10000)
    path = "/public/cards/" + card["handle"]
    receipt = get(public, path).json()
    assert set(receipt) == {"token", "checked_at"}
    payload = base64.urlsafe_b64decode(receipt["token"].split(".")[1] + "===")
    assert all(
        s.encode() not in payload
        for s in (
            "fieldmark.example",
            "Synthetic Canary",
            "Private Campus",
            title,
            report["id"],
            report["scope_id"],
        )
    )
    public.goto(origin + "/verify/" + card["handle"])
    expect(
        public.get_by_text(
            re.compile("signature verified|valid signature|signature valid", re.I)
        ).first
    ).to_be_visible()
    mobile(public)
    click(public, "हिन्दी")
    expect(public.get_by_text("हस्ताक्षर सत्यापित", exact=True)).to_be_visible()
    assert public.pdf().startswith(b"%PDF")
    click(public, "English")
    with public.expect_download() as downloaded:
        click(public, "Download blind file")
    imported = browser.new_page()
    imported.goto(origin + "/verify")
    imported.locator("input[type=file]").set_input_files(downloaded.value.path())
    expect(imported.get_by_text("Signature verified", exact=True)).to_be_visible()
    click(public, "Corrupt one byte (demo)")
    expect(public.get_by_text(re.compile("modified copy failed"))).to_be_visible()
    expect(public.get_by_text("Debugging", exact=True)).to_have_count(0)
    click(public, "Restore original")
    expect(public.get_by_text("Signature verified", exact=True)).to_be_visible()
    print("Hindi, print, file download and import, tamper rejection and restore passed")
    print("Rings, supported claim, public blind signature and mobile passed")
    private = share(candidate, True)
    assert get(public, "/public/cards/" + private["handle"]).status == 404
    app = "/applications/" + private["application_id"]
    other = login(browser, "manager2")
    assert get(other, app).status == 404
    assert get(manager, app + "/identity").status == 404
    manager.goto(origin + "/work/roles/" + role["id"] + app)
    manager.get_by_label("Add a note").fill("Internal-only observation")
    click(manager, "Add note")
    expect(manager.get_by_text("Internal-only observation", exact=True)).to_be_visible()
    bodies = note_bodies(manager, app + "/notes")
    assert any("Internal-only observation" in (body or "") for body in bodies), bodies
    assert get(other, app + "/notes").status == 404
    manager.get_by_label("Message to the candidate").fill("Good recovery evidence")
    click(manager, "Preview feedback")
    with manager.expect_response("**/feedback") as sent:
        click(manager, "Send feedback")
    assert sent.value.ok
    inbox = get(candidate, "/me/inbox").text()
    assert (
        "Internal-only observation" not in inbox and "Good recovery evidence" in inbox
    )
    click(manager, "Waitlist")
    with manager.expect_response("**/decisions") as decided:
        click(manager, "Record decision")
    assert decided.value.ok
    assert get(manager, app + "/identity").status == 404
    print("Private note, feedback preview and delivery, manual decision passed")
    manager.get_by_role("checkbox", name="Full name").check()
    manager.get_by_role("checkbox", name="College").check()
    click(manager, "Request disclosure")
    expect(manager.get_by_text(re.compile("Request pending"))).to_be_visible()
    candidate.reload()
    candidate.get_by_role("checkbox", name="Name", exact=True).check()
    with candidate.expect_response("**/present") as response:
        click(candidate, "Approve selected fields")
    assert response.value.status == 200, response.value.status
    proof = response.value.request
    replay = candidate.request.post(
        proof.url,
        data=proof.post_data,
        headers={
            "origin": origin,
            "content-type": "application/json",
            "x-csrf-token": proof.headers["x-csrf-token"],
        },
    )
    assert replay.status == 409
    assert get(manager, app + "/identity").json()["fields"] == {
        "name": "Synthetic Canary"
    }
    assert get(other, app + "/identity").status == 404
    assert "Synthetic Canary" not in get(manager, app).text()
    click(candidate, "Revoke identity access")
    expect(candidate.get_by_text("Revoke identity access")).to_have_count(0)
    assert get(manager, app + "/identity").status == 404
    print(
        "Employer-only share, wallet presentation, second tenant denial and revocation passed"
    )
    click(candidate, "Withdraw collection")
    click(candidate, "Withdraw and delete")
    expect(candidate.locator('a[href="/verify/' + card["handle"] + '"]')).to_have_count(
        0
    )
    assert get(public, path).status == 404
    assert get(manager, app).status == 404
    assert get(candidate, "/analyses/" + report["id"]).status == 404
    flagged = collect(candidate, "terrace")
    assert flagged["report"]["disposition"] != "clear"
    reviewer = login(browser, "reviewer")
    with reviewer.expect_response("**/claim") as response:
        click(reviewer, "Claim case")
    assert response.value.ok
    reviewer.get_by_role("checkbox").first.check()
    reviewer.locator("select").first.select_option("insufficient:insufficient")
    with reviewer.expect_response("**/decision") as response:
        click(reviewer, "Record decision")
    assert response.value.ok
    print("Withdrawal and reviewer decision passed")


if __name__ == "__main__":
    with sync_playwright() as playwright:
        journey(playwright.chromium.launch())
