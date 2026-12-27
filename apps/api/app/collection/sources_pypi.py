"""PyPI live connector (platform authority).

Reads the JSON API for release metadata and the Integrity API for
attestation provenance. Author and maintainer fields are free text and are
never read. Provenance proves a repository workflow built the file, not who
wrote it, so ownership stays unknown and workflow_ref is an opaque HMAC of
the publisher workflow path. attestation is valid or invalid only after
cryptographic verification (pypi-attestations when installed, run in a
worker thread against the bundle's embedded transparency log entries, so
no verifier-side network calls happen and the result is deterministic);
without a verifier it stays unavailable. A 404 provenance response records
unavailable and a 403 adds upstream_error.
"""

from __future__ import annotations

import asyncio
import re
from datetime import datetime, timezone
from typing import Any
from urllib.parse import urlparse

import httpx

from . import sources_common as common

BASE_URL = "https://pypi.org"
PROVENANCE_ACCEPT = "application/vnd.pypi.integrity.v1+json"
MAX_FILES = 500
MAX_PROVENANCE_VERSIONS = 20

_ALLOWED_HOSTS = {"pypi.org", "www.pypi.org"}

_VERSION_RE = re.compile(r"^[A-Za-z0-9._-]+$")


def _normalize_name(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


def parse_locator(locator: str) -> tuple[str, str | None]:
    value = locator.strip()
    version: str | None = None
    if "://" in value:
        parsed = urlparse(value)
        if parsed.hostname not in _ALLOWED_HOSTS:
            raise ValueError(f"not a PyPI URL: {locator!r}")
        parts = [part for part in parsed.path.split("/") if part]
        if len(parts) >= 2 and parts[0] == "pypi" and parts[-1] == "json":
            value = parts[1]
        elif len(parts) >= 2 and parts[0] == "project":
            value = parts[1]
            if len(parts) >= 3 and parts[2]:
                version = parts[2]
        elif len(parts) >= 2 and parts[0] == "simple":
            value = parts[1]
        else:
            raise ValueError(f"expected a PyPI project URL, got {locator!r}")
    name = value.split("/")[0]
    if not common.PEP503_NAME.fullmatch(name):
        raise ValueError(f"invalid PyPI project name {locator!r}")
    if version is not None and not _VERSION_RE.fullmatch(version):
        raise ValueError(f"invalid PyPI version {locator!r}")
    return _normalize_name(name), version


def _attestation_verifier() -> Any | None:
    try:
        import pypi_attestations  # noqa: F401
    except ImportError:
        return None
    return pypi_attestations


def _verify_provenance(
    lib: Any,
    raw_bundles: list[Any],
    filename: str,
    sha256: str,
) -> str:
    try:
        Distribution = lib.Distribution
        AttestationBundle = lib.AttestationBundle
        AttestationError = lib.AttestationError
        distribution = Distribution(name=filename, digest=sha256)
        verified = False
        for raw_bundle in raw_bundles:
            try:
                bundle = AttestationBundle.model_validate(raw_bundle)
            except Exception:
                continue
            for attestation in bundle.attestations:
                try:
                    # Offline: PyPI provenance bundles embed their Rekor log
                    # entries, so the full cryptographic check runs locally.
                    # Online mode would refresh the TUF trust root over the
                    # network, which stalls on some hosts and would blur the
                    # line between "failed verification" and "network error".
                    attestation.verify(
                        identity=bundle.publisher, dist=distribution, offline=True
                    )
                    verified = True
                except AttestationError:
                    continue
        return "valid" if verified else "invalid"
    except Exception:
        return "unavailable"


async def _provenance(
    client: httpx.AsyncClient,
    lib: Any | None,
    name: str,
    version: str,
    filename: str,
    sha256: str | None,
    gaps: common.GapSet,
) -> dict[str, Any]:
    outcome: dict[str, Any] = {"workflow_ref": None, "attestation": "unavailable"}
    try:
        response = await client.get(
            f"/integrity/{name}/{version}/{filename}/provenance",
            headers={"Accept": PROVENANCE_ACCEPT},
        )
    except httpx.TimeoutException:
        gaps.add("timeout")
        return outcome
    except httpx.TransportError:
        gaps.add("upstream_error")
        return outcome
    if response.status_code == 429:
        gaps.add("rate_limited")
        return outcome
    if response.status_code == 403:
        gaps.add("upstream_error")
        gaps.add("unavailable")
        return outcome
    if response.status_code == 404:
        gaps.add("unavailable")
        return outcome
    if response.status_code >= 500:
        gaps.add("upstream_error")
        return outcome
    if response.status_code >= 400:
        gaps.add("denied")
        return outcome
    try:
        payload = response.json()
    except ValueError:
        gaps.add("schema_drift")
        return outcome
    if not isinstance(payload, dict) or payload.get("version") != 1:
        gaps.add("schema_drift")
        return outcome
    bundles = payload.get("attestation_bundles")
    if not isinstance(bundles, list):
        gaps.add("schema_drift")
        return outcome
    for raw_bundle in bundles:
        if not isinstance(raw_bundle, dict):
            continue
        publisher = raw_bundle.get("publisher")
        if not isinstance(publisher, dict):
            continue
        workflow = publisher.get("workflow")
        if isinstance(workflow, str) and workflow:
            outcome["workflow_ref"] = common.workflow_ref(workflow)
            break
    if not bundles:
        return outcome
    attestations = [
        raw_bundle.get("attestations")
        for raw_bundle in bundles
        if isinstance(raw_bundle, dict) and isinstance(raw_bundle.get("attestations"), list)
    ]
    flattened = [entry for group in attestations for entry in group]
    if not flattened:
        outcome["attestation"] = "unavailable"
        gaps.add("missing_field")
        return outcome
    if lib is None or sha256 is None:
        return outcome
    verified = await asyncio.to_thread(
        _verify_provenance, lib, bundles, filename, sha256
    )
    outcome["attestation"] = verified
    return outcome


async def collect(
    locator: str,
    token: str | None = None,
    *,
    since: float | None = None,
    until: float | None = None,
    client: httpx.AsyncClient | None = None,
) -> dict[str, Any]:
    del token
    name, requested_version = parse_locator(locator)
    ceil = until if until is not None else common.now_utc().timestamp()
    gaps = common.GapSet()
    owns_client = client is None
    if client is None:
        client = common.make_client(base_url=BASE_URL)
    try:
        try:
            response = await client.get(f"/pypi/{name}/json")
        except httpx.TimeoutException:
            gaps.add("timeout")
            return {"observations": [], "gaps": gaps}
        except httpx.TransportError:
            gaps.add("upstream_error")
            return {"observations": [], "gaps": gaps}
        if response.status_code == 429:
            gaps.add("rate_limited")
            return {"observations": [], "gaps": gaps}
        if response.status_code == 404:
            gaps.add("unavailable")
            return {"observations": [], "gaps": gaps}
        if response.status_code >= 500:
            gaps.add("upstream_error")
            return {"observations": [], "gaps": gaps}
        if response.status_code >= 400:
            gaps.add("denied")
            return {"observations": [], "gaps": gaps}
        try:
            payload = response.json()
        except ValueError:
            gaps.add("schema_drift")
            return {"observations": [], "gaps": gaps}
        releases = payload.get("releases") if isinstance(payload, dict) else None
        if not isinstance(releases, dict):
            gaps.add("schema_drift")
            return {"observations": [], "gaps": gaps}
        files: list[tuple[str, str, str, float]] = []
        for version, file_rows in releases.items():
            if requested_version is not None and version != requested_version:
                continue
            if not isinstance(file_rows, list):
                gaps.add("schema_drift")
                continue
            for row in file_rows:
                if not isinstance(row, dict):
                    gaps.add("schema_drift")
                    continue
                filename = row.get("filename")
                if not isinstance(filename, str) or not filename:
                    gaps.add("invalid_record")
                    continue
                digests = row.get("digests")
                sha256 = (digests or {}).get("sha256") if isinstance(digests, dict) else None
                if not isinstance(sha256, str) or not sha256:
                    gaps.add("invalid_record")
                    continue
                occurred = common.parse_iso_optional(
                    row.get("upload_time_iso_8601") or row.get("upload_time")
                )
                if occurred is None:
                    gaps.add("invalid_record")
                    continue
                files.append((version, filename, sha256, occurred.timestamp()))
        files.sort(key=lambda entry: entry[3])
        files = [entry for entry in files if since is None or entry[3] >= since]
        files = [entry for entry in files if entry[3] < ceil]
        if len(files) > MAX_FILES:
            files = files[-MAX_FILES:]
            gaps.add("truncated")
        provenance: dict[str, dict[str, Any]] = {}
        if files:
            version_order: list[str] = []
            for version, _, _, _ in reversed(files):
                if version not in version_order:
                    version_order.append(version)
            if len(version_order) > MAX_PROVENANCE_VERSIONS:
                version_order = version_order[:MAX_PROVENANCE_VERSIONS]
                gaps.add("truncated")
            lib = _attestation_verifier()
            for version in version_order:
                for candidate in files:
                    if candidate[0] == version:
                        _, filename, sha256, _ = candidate
                        break
                provenance[version] = await _provenance(
                    client, lib, name, version, filename, sha256, gaps
                )
        observations: list[dict[str, Any]] = []
        for version, filename, _sha256, epoch in files:
            outcome = provenance.get(version, {"workflow_ref": None, "attestation": "unavailable"})
            facts = {
                "version_ref": common.ref(f"pypi:version:{name}:{version}"),
                "workflow_ref": outcome["workflow_ref"],
                "attestation": outcome["attestation"],
            }
            observations.append(
                common.build_observation(
                    source="pypi",
                    stream="releases",
                    event_key=f"pypi:release:{name}:{version}:{filename}",
                    artifact_key=f"pypi:project:{name}",
                    occurred_at=datetime.fromtimestamp(epoch, tz=timezone.utc),
                    authority="platform",
                    ownership="unknown",
                    facts=facts,
                )
            )
    finally:
        if owns_client:
            await client.aclose()
    return {"observations": observations, "gaps": gaps}
