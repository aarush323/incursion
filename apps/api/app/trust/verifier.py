"""Strict verification of blind tokens and audience-bound presentations."""

import time
from typing import Any

from jwcrypto import jwk, jws

from .errors import ClaimError, ProfileError, SignatureError
from .keys import issuer_private_jwk
from .profile import (
    CLOCK_SKEW_SECONDS,
    HOLDER_ALG,
    HOLDER_CRV,
    ISSUER_ALG,
    ISSUER_ID,
    ISSUER_TYP,
    KB_FRESHNESS_SECONDS,
    KB_TYP,
    REQUIRED_PAYLOAD_CLAIMS,
    SD_ALG,
    b64url_decode,
    check_no_crit,
    check_sd_digest,
    parse_json_strict,
    sha256_b64url,
    split_compact_jwt,
)


def _verify_token(token: str, issuer: str) -> tuple[dict, dict]:
    """Verify the blind SD-JWT and return (protected_header, payload)."""
    header_raw, payload_raw, _ = split_compact_jwt(token, "token")
    header = parse_json_strict(header_raw, "token header")
    payload = parse_json_strict(payload_raw, "token payload")
    if not isinstance(header, dict) or not isinstance(payload, dict):
        raise ClaimError("token header and payload must be objects")

    check_no_crit(header)
    if header.get("alg") != ISSUER_ALG:
        raise ProfileError(f"issuer signature algorithm must be {ISSUER_ALG}")
    if header.get("typ") != ISSUER_TYP:
        raise ProfileError(f"token typ must be '{ISSUER_TYP}'")
    kid = header.get("kid")
    if not isinstance(kid, str) or not kid:
        raise ProfileError("token header is missing kid")

    issuer_key, expected_kid = issuer_private_jwk()
    if kid != expected_kid:
        raise SignatureError("unknown issuer kid")

    parsed = jws.JWS()
    parsed.deserialize(token)
    try:
        parsed.verify(issuer_key, alg=ISSUER_ALG)
    except Exception as exc:
        raise SignatureError("issuer signature verification failed") from exc

    _validate_payload(payload, issuer)
    return header, payload


def _require_int(value: Any, name: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise ClaimError(f"'{name}' must be an integer")
    return value


def _validate_payload(payload: dict, issuer: str) -> None:
    now = int(time.time())
    for name in REQUIRED_PAYLOAD_CLAIMS:
        if name not in payload:
            raise ClaimError(f"payload is missing required claim '{name}'")
    if payload["iss"] != issuer:
        raise ClaimError(f"iss must be '{issuer}'")
    iat = _require_int(payload["iat"], "iat")
    exp = _require_int(payload["exp"], "exp")
    if exp <= now:
        raise ClaimError("token is expired")
    if iat > now + CLOCK_SKEW_SECONDS:
        raise ClaimError("token is future-dated")
    if exp <= iat:
        raise ClaimError("exp must be after iat")
    for name in ("jti", "card_id"):
        value = payload[name]
        if not isinstance(value, str) or not value:
            raise ClaimError(f"'{name}' must be a non-empty string")
    if not isinstance(payload["projection"], dict):
        raise ClaimError("projection must be an object")

    if payload.get("_sd_alg") != SD_ALG:
        raise ProfileError(f"_sd_alg must be '{SD_ALG}'")
    # The reference issuer omits _sd when no fields are selectively disclosable.
    blind_only = payload.get("fields") == [] and "_sd" not in payload
    digests = payload.get("_sd", [])
    if not isinstance(digests, list) or (not digests and not blind_only):
        raise ClaimError("_sd must be a non-empty array")
    seen: set[str] = set()
    for digest in digests:
        digest = check_sd_digest(digest, "_sd")
        if digest in seen:
            raise ClaimError(f"duplicate disclosure digest '{digest}' in _sd")
        seen.add(digest)

    cnf = payload.get("cnf")
    if not isinstance(cnf, dict):
        raise ClaimError("cnf must be an object")
    holder = cnf.get("jwk")
    if not isinstance(holder, dict):
        raise ClaimError("cnf.jwk must be an object")
    if holder.get("kty") != "EC" or holder.get("crv") != HOLDER_CRV:
        raise ProfileError(f"holder key must be EC/{HOLDER_CRV}")
    for name in ("x", "y"):
        try:
            if len(b64url_decode(holder[name])) != 32:
                raise ClaimError(f"cnf.jwk '{name}' is malformed")
        except (KeyError, TypeError) as exc:
            raise ClaimError(f"cnf.jwk is missing '{name}'") from exc


def verify(token: str, *, issuer: str = ISSUER_ID) -> dict:
    """Verify a blind SD-JWT and return its signed claims."""
    _, payload = _verify_token(token, issuer)
    return payload


def verify_presentation(presentation: str, token: str, audience: str, nonce: str, *, issuer: str = ISSUER_ID) -> dict:
    """Verify an SD-JWT presentation and return the disclosed fields."""
    if not isinstance(audience, str) or not audience:
        raise ClaimError("audience must be a non-empty string")
    if not isinstance(nonce, str) or not nonce:
        raise ClaimError("nonce must be a non-empty string")
    if not isinstance(presentation, str) or not presentation:
        raise ClaimError("presentation must be a string")

    parts = presentation.split("~")
    if len(parts) < 3 or not parts[-1]:
        raise ClaimError("presentation is missing disclosures or key binding JWT")
    if parts[0] != token:
        raise ClaimError("presentation is not derived from the given token")
    kb_jwt = parts[-1]
    disclosure_strings = parts[1:-1]

    _, payload = _verify_token(token, issuer)
    digest_set = set(payload["_sd"])

    fields: dict[str, Any] = {}
    for disclosure_string in disclosure_strings:
        entry = parse_json_strict(b64url_decode(disclosure_string), "disclosure")
        if not isinstance(entry, list) or len(entry) != 3:
            raise ClaimError("disclosure must be a [salt, name, value] array")
        salt, name, value = entry
        if not isinstance(salt, str) or not salt or not isinstance(name, str) or not name:
            raise ClaimError("disclosure salt and name must be non-empty strings")
        digest = sha256_b64url(disclosure_string.encode("ascii"))
        if digest not in digest_set:
            raise ClaimError(f"disclosure for '{name}' is not part of the signed token")
        if name in fields:
            raise ClaimError(f"duplicate disclosure for '{name}'")
        fields[name] = value

    header_raw, kb_payload_raw, _ = split_compact_jwt(kb_jwt, "key binding JWT")
    kb_header = parse_json_strict(header_raw, "kb header")
    kb_payload = parse_json_strict(kb_payload_raw, "kb payload")
    if not isinstance(kb_header, dict) or not isinstance(kb_payload, dict):
        raise ClaimError("kb header and payload must be objects")

    check_no_crit(kb_header)
    if kb_header.get("alg") != HOLDER_ALG:
        raise ProfileError(f"holder proof algorithm must be {HOLDER_ALG}")
    if kb_header.get("typ") != KB_TYP:
        raise ProfileError(f"kb typ must be '{KB_TYP}'")

    if kb_payload.get("aud") != audience:
        raise ClaimError("kb audience does not match")
    if kb_payload.get("nonce") != nonce:
        raise ClaimError("kb nonce does not match")
    now = int(time.time())
    iat = _require_int(kb_payload["iat"], "iat")
    if abs(now - iat) > KB_FRESHNESS_SECONDS:
        raise ClaimError("kb iat is not fresh")
    if "exp" in kb_payload and _require_int(kb_payload["exp"], "exp") <= now:
        raise ClaimError("kb is expired")

    # RFC 9901 6.1: hash over the presentation without the final kb-jwt part
    hash_input = "~".join(parts[:-1]) + "~"
    if kb_payload.get("sd_hash") != sha256_b64url(hash_input.encode("ascii")):
        raise ClaimError("kb sd_hash does not match the presentation")

    holder_key = jwk.JWK(**{k: v for k, v in payload["cnf"]["jwk"].items() if k in ("kty", "crv", "x", "y")})
    parsed_kb = jws.JWS()
    parsed_kb.deserialize(kb_jwt)
    try:
        parsed_kb.verify(holder_key, alg=HOLDER_ALG)
    except Exception as exc:
        raise SignatureError("holder proof signature verification failed") from exc

    return fields
