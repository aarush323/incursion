"""Module 01 live collection entry point.

collect(source, locator, token, since, until) reads one candidate-selected
source through its live connector and returns closed observations plus the
distinct gap codes encountered. Locators accept a bare handle or a canonical
provider URL (including artifact links). Provider failures become gaps, not
synthetic successes. Invalid arguments raise ValueError.
"""

from __future__ import annotations

from typing import Any

from . import (
    sources_atcoder,
    sources_codeforces,
    sources_common,
    sources_huggingface,
    sources_kaggle,
    sources_pypi,
)

SUPPORTED_SOURCES = ("codeforces", "atcoder", "huggingface", "kaggle", "pypi")

_CONNECTORS = {
    "codeforces": sources_codeforces,
    "atcoder": sources_atcoder,
    "huggingface": sources_huggingface,
    "kaggle": sources_kaggle,
    "pypi": sources_pypi,
}


async def collect(
    source: str,
    locator: str,
    token: str | None = None,
    *,
    since: str | None = None,
    until: str | None = None,
) -> dict[str, Any]:
    if source not in _CONNECTORS:
        raise ValueError(
            f"unsupported source {source!r}; expected one of {', '.join(SUPPORTED_SOURCES)}"
        )
    if not isinstance(locator, str) or not locator.strip():
        raise ValueError("locator must be a non-empty string")
    floor, ceil = sources_common.parse_window(since, until)
    result = await _CONNECTORS[source].collect(locator, token, since=floor, until=ceil)
    return {"observations": result["observations"], "gaps": result["gaps"].sorted()}
