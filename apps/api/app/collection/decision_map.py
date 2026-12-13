"""Map a stored observation to the closed decision vocabulary.

Only server-selected enums leave this module. Streams outside the fixed
signal list are skipped so no request is built for them.
"""

_RESULT_OUTCOMES = {
    "pass": "passed",
    "passed": "passed",
    "fail": "failed",
    "failed": "failed",
    "merged": "merged",
    "accepted": "accepted",
}


def decision_pair(data):
    if not isinstance(data, dict):
        return None
    facts = data.get("facts") if isinstance(data.get("facts"), dict) else {}

    def outcome(value):
        if value is None or value == "":
            return "unknown"
        return _RESULT_OUTCOMES.get(str(value).lower(), "observed")

    stream = data.get("stream")
    if stream == "workflow":
        signal = "test_run" if facts.get("action") == "test" else "workflow"
        return signal, outcome(facts.get("result"))
    if stream == "changes":
        state = facts.get("state")
        if state in (None, ""):
            return "change", "unknown"
        return "change", "merged" if state == "merged" else "observed"
    if stream == "reviews":
        state = facts.get("state")
        return ("review", "unknown") if state in (None, "") else ("review", "reviewed")
    if stream == "checks":
        return "check", outcome(facts.get("result"))
    if stream == "submissions":
        return "submission", outcome(facts.get("verdict"))
    if stream == "versions":
        artifact = facts.get("artifact_type")
        return (artifact, "observed") if artifact in ("notebook", "model") else None
    return None
