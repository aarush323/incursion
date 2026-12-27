"""Live end-to-end verification of the Fieldmark platform connectors.

Performs real unauthenticated reads against public targets for every
connector (Codeforces, AtCoder, GitHub, GitLab, PyPI, Hugging Face, Kaggle),
feeds the collected observations straight into app.validation.analyze() to
prove envelope compatibility end to end, and prints a sanitized summary.

Output contains public target locators, observation/unit/skill counts, gap
codes and elapsed times only: no tokens, secrets or candidate PII. Kaggle is
expected to report its honest credential gap (denied) when no token is
configured via FIELDMARK_KAGGLE_TOKEN (username:key).

Run: apps/api/.venv/bin/python scripts/verify_live_connectors.py
"""

from __future__ import annotations

import asyncio
import os
import sys
import time
from collections import Counter
from datetime import timedelta
from pathlib import Path
from typing import Any, Awaitable, Callable

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "apps" / "api"))

import httpx  # noqa: E402

from app.collection import forge, sources  # noqa: E402
from app.collection import sources_common as common  # noqa: E402
from app.validation import analyze  # noqa: E402

# Availability failures: connector could not do what consent asked for.
# Data-completeness gaps (missing_field, truncated, ...) keep status verified.
HARD_GAPS = frozenset(
    {"denied", "unavailable", "timeout", "upstream_error", "unsupported", "private"}
)
DAYS = 86400.0

Connectors = Callable[[], Awaitable[tuple[list[dict[str, Any]], list[str]]]]


def since_iso(days: float) -> str:
    return common.format_iso(common.now_utc() - timedelta(seconds=days * DAYS))


def since_epoch(days: float) -> float:
    return common.now_utc().timestamp() - days * DAYS


async def codeforces() -> tuple[list[dict[str, Any]], list[str]]:
    result = await sources.collect(
        "codeforces", "tourist", since=common.epoch_to_iso(since_epoch(60))
    )
    return result["observations"], result["gaps"]


async def atcoder() -> tuple[list[dict[str, Any]], list[str]]:
    result = await sources.collect(
        "atcoder", "tourist", since=common.epoch_to_iso(since_epoch(30))
    )
    return result["observations"], result["gaps"]


async def pypi() -> tuple[list[dict[str, Any]], list[str]]:
    result = await sources.collect(
        "pypi", "pydantic", since=common.epoch_to_iso(since_epoch(60))
    )
    return result["observations"], result["gaps"]


async def huggingface() -> tuple[list[dict[str, Any]], list[str]]:
    result = await sources.collect("huggingface", "prajjwal1/bert-tiny")
    return result["observations"], result["gaps"]


async def github() -> tuple[list[dict[str, Any]], list[str]]:
    result = await forge.collect("github", "pallets/click", since=since_iso(7))
    return result["observations"], result["gaps"]


async def gitlab() -> tuple[list[dict[str, Any]], list[str]]:
    result = await forge.collect("gitlab", "gitlab-org/gitlab-shell", since=since_iso(30))
    return result["observations"], result["gaps"]


async def kaggle() -> tuple[list[dict[str, Any]], list[str]]:
    token = os.environ.get("FIELDMARK_KAGGLE_TOKEN")
    result = await sources.collect("kaggle", "fka", token)
    return result["observations"], result["gaps"]


TARGETS: dict[str, tuple[str, Connectors]] = {
    "codeforces": ("handle tourist, 60-day window", codeforces),
    "atcoder": ("user tourist, 30-day window (mirror)", atcoder),
    "pypi": ("project pydantic, 60-day window", pypi),
    "huggingface": ("model prajjwal1/bert-tiny", huggingface),
    "github": ("repo pallets/click, 7-day window", github),
    "gitlab": ("project gitlab-org/gitlab-shell, 30-day window", gitlab),
    "kaggle": ("profile fka, unauthenticated", kaggle),
}


def status_for(observations: list[dict[str, Any]], gaps: list[str]) -> str:
    if "rate_limited" in gaps:
        return "rate_limited"
    hard = HARD_GAPS & set(gaps)
    if not observations:
        return "blocked" if hard else "empty"
    if hard:
        return "partial"
    return "verified"


def run_analyze(observations: list[dict[str, Any]]) -> dict[str, Any]:
    if not observations:
        return {}
    result = analyze(observations)
    gap_codes = Counter(gap["code"] for gap in result["gaps"])
    skills = {skill: entry["level"] for skill, entry in result["skills"].items()}
    return {
        "units": len(result["units"]),
        "skills": skills,
        "disposition": result["disposition"],
        "analysis_gaps": dict(gap_codes),
        "accepted": result["manifest"]["counts"]["observations"],
    }


def fmt_map(mapping: dict[str, Any]) -> str:
    if not mapping:
        return "-"
    return ",".join(f"{key}:{value}" for key, value in sorted(mapping.items()))


def truncate(value: str, width: int) -> str:
    return value if len(value) <= width else value[: width - 1] + "…"


async def run_connector(name: str) -> dict[str, Any]:
    target, runner = TARGETS[name]
    started = time.monotonic()
    try:
        observations, gaps = await runner()
        error = None
    except Exception as exc:  # noqa: BLE001 - report class only, never raw text
        observations, gaps, error = [], [], type(exc).__name__
    elapsed = time.monotonic() - started
    return {
        "connector": name,
        "target": target,
        "status": "error" if error else status_for(observations, gaps),
        "error": error,
        "observations": len(observations),
        "streams": sorted({obs["stream"] for obs in observations}),
        "gaps": gaps,
        "analysis": run_analyze(observations),
        "elapsed": elapsed,
    }


def print_report(results: list[dict[str, Any]]) -> bool:
    width = 112
    print("=" * width)
    print(
        f"Fieldmark live connector verification · {common.format_iso(common.now_utc())}"
    )
    print(
        f"python {sys.version.split()[0]} · httpx {httpx.__version__} · "
        "all HTTP transports pinned to IPv4 · unauthenticated public reads"
    )
    print("=" * width)
    header = (
        f"{'connector':<13}{'status':<13}{'obs':>5}  "
        f"{'streams':<34}{'units':>5}  {'skills':<30}{'gaps':<28}{'s':>6}"
    )
    print(header)
    print("-" * width)
    ok = True
    for row in results:
        analysis = row["analysis"]
        skills = fmt_map(analysis.get("skills", {}))
        analysis_gaps = ",".join(
            f"{code}x{count}" for code, count in sorted(analysis.get("analysis_gaps", {}).items())
        )
        gap_text = ",".join(row["gaps"]) or "-"
        if analysis_gaps:
            gap_text = f"{gap_text}|anl:{analysis_gaps}" if gap_text != "-" else f"anl:{analysis_gaps}"
        print(
            f"{row['connector']:<13}{row['status']:<13}{row['observations']:>5}  "
            f"{truncate(','.join(row['streams']) or '-', 34):<34}"
            f"{analysis.get('units', 0):>5}  {truncate(skills, 30):<30}"
            f"{truncate(gap_text, 28):<28}{row['elapsed']:>6.1f}"
        )
        ok = ok and row["status"] in ("verified", "blocked")
    print("-" * width)
    for row in results:
        detail = f"{row['connector']} [{row['status']}] target={row['target']}"
        if row["error"]:
            detail += f" · exception={row['error']}"
        if row["analysis"]:
            detail += (
                f" · analyze accepted {row['analysis']['accepted']} observations"
                f" · disposition={row['analysis']['disposition']}"
            )
        print(detail)
    print("=" * width)
    print(
        "Statuses: verified=live data collected and analyzed · rate_limited=provider "
        "quota hit · blocked=honest gap (expected for Kaggle without credentials) · "
        "partial=live data with an availability gap · empty/error=unexpected"
    )
    return ok


async def main() -> int:
    results: list[dict[str, Any]] = []
    for name in TARGETS:
        row = await run_connector(name)
        results.append(row)
        print(
            f"  {row['connector']:<12} {row['status']:<12} "
            f"{row['observations']:>4} obs · {row['elapsed']:.1f}s",
            file=sys.stderr,
        )
    ok = print_report(results)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
