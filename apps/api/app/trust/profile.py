"""Locked SD-JWT profile constants and strict wire-format helpers."""

import base64
import hashlib
import json
from typing import Any

from .errors import ClaimError, ProfileError

ENV_KEY_FILE = "FIELD_MARK_KEY_FILE"

ISSUER_ID = "fieldmark"
ISSUER_ALG = "EdDSA"
ISSUER_CRV = "Ed25519"
ISSUER_TYP = "sd-jwt"
HOLDER_ALG = "ES256"
HOLDER_CRV = "P-256"
KB_TYP = "kb+jwt"
SD_ALG = "sha-256"

CLOCK_SKEW_SECONDS = 300
KB_FRESHNESS_SECONDS = 300

REQUIRED_PAYLOAD_CLAIMS = ("exp", "iat", "jti", "card_id", "projection")
RESERVED_CLAIMS = {"_sd", "_sd_alg", "cnf", "iss", "sd_hash"}

_SD_DIGEST_LEN = 43  # b64url of sha-256 without padding


def b64url_encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def b64url_decode(value: str) -> bytes:
    if not isinstance(value, str) or not value:
        raise ClaimError("invalid base64url value")
    padded = value + "=" * (-len(value) % 4)
    try:
        return base64.urlsafe_b64decode(padded)
    except Exception as exc:
        raise ClaimError("invalid base64url value") from exc


def sha256_b64url(data: bytes) -> str:
    return b64url_encode(hashlib.sha256(data).digest())


def parse_json_strict(raw: bytes, what: str) -> Any:
    """Decode JSON, rejecting duplicate member names (RFC 9901 requirement)."""

    def reject_duplicates(pairs):
        out = {}
        for key, value in pairs:
            if key in out:
                raise ClaimError(f"duplicate claim '{key}' in {what}")
            out[key] = value
        return out

    try:
        return json.loads(raw.decode("utf-8"), object_pairs_hook=reject_duplicates)
    except ClaimError:
        raise
    except Exception as exc:
        raise ClaimError(f"invalid JSON in {what}") from exc


def split_compact_jwt(value: str, what: str) -> tuple[bytes, bytes, bytes]:
    if not isinstance(value, str) or "~" in value:
        raise ClaimError(f"{what} must be a compact JWT")
    parts = value.split(".")
    if len(parts) != 3 or not all(parts):
        raise ClaimError(f"invalid compact serialization in {what}")
    return tuple(b64url_decode(p) for p in parts)  # type: ignore[return-value]


def check_no_crit(header: dict) -> None:
    if "crit" in header:
        raise ProfileError("critical headers are not permitted")


def check_sd_digest(value: Any, where: str) -> str:
    if (
        not isinstance(value, str)
        or len(value) != _SD_DIGEST_LEN
        or any(c not in "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_" for c in value)
    ):
        raise ClaimError(f"malformed disclosure digest in {where}")
    return value
