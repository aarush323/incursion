"""Blind SD-JWT issuance with the OWF reference implementation."""

import json
import time

from jwcrypto import jwk
from sd_jwt.common import SDObj
from sd_jwt.issuer import SDJWTIssuer

from .errors import ClaimError
from .keys import issuer_private_jwk
from .profile import (
    CLOCK_SKEW_SECONDS,
    HOLDER_CRV,
    ISSUER_ALG,
    ISSUER_ID,
    ISSUER_TYP,
    REQUIRED_PAYLOAD_CLAIMS,
    RESERVED_CLAIMS,
    b64url_decode,
)


def _require_int(value, name: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise ClaimError(f"'{name}' must be an integer")
    return value


def _validate_payload(payload: dict, issuer: str) -> dict:
    if not isinstance(payload, dict):
        raise ClaimError("payload must be an object")
    now = int(time.time())
    for name in REQUIRED_PAYLOAD_CLAIMS:
        if name not in payload:
            raise ClaimError(f"payload is missing required claim '{name}'")
    iss = payload["iss"]
    if iss != issuer:
        raise ClaimError(f"iss must be '{issuer}'")
    iat = _require_int(payload["iat"], "iat")
    exp = _require_int(payload["exp"], "exp")
    if exp <= now:
        raise ClaimError("exp is already in the past")
    if iat > now + CLOCK_SKEW_SECONDS:
        raise ClaimError("iat is in the future")
    if exp <= iat:
        raise ClaimError("exp must be after iat")
    for name in ("jti", "card_id"):
        value = payload[name]
        if not isinstance(value, str) or not value:
            raise ClaimError(f"'{name}' must be a non-empty string")
    if not isinstance(payload["projection"], dict):
        raise ClaimError("projection must be an object")
    for key in payload:
        if not isinstance(key, str) or key in ("cnf", "sd_hash") or key.startswith("_"):
            raise ClaimError(f"reserved claim name '{key}' in payload")
    return dict(payload)


def _validate_identity(identity: dict, payload: dict) -> dict:
    if payload.get("fields") == [] and identity == {}:
        return {}
    if not isinstance(identity, dict) or not identity:
        raise ClaimError("identity must be a non-empty object")
    for name in identity:
        if not isinstance(name, str) or not name:
            raise ClaimError("identity field names must be non-empty strings")
        if name in payload or name in RESERVED_CLAIMS or name.startswith("_"):
            raise ClaimError(f"identity field '{name}' collides with a payload claim")
    return dict(identity)


def _validate_holder_jwk(holder_jwk: dict) -> jwk.JWK:
    if not isinstance(holder_jwk, dict):
        raise ClaimError("holder_jwk must be an object")
    if holder_jwk.get("kty") != "EC" or holder_jwk.get("crv") != HOLDER_CRV:
        raise ClaimError(f"holder key must be EC/{HOLDER_CRV}")
    if "d" in holder_jwk:
        raise ClaimError("holder_jwk must be a public key")
    for name in ("x", "y"):
        try:
            if len(b64url_decode(holder_jwk[name])) != 32:
                raise ClaimError(f"holder_jwk '{name}' is malformed")
        except (KeyError, TypeError) as exc:
            raise ClaimError(f"holder_jwk is missing '{name}'") from exc
    return jwk.JWK(**{k: v for k, v in holder_jwk.items() if k in ("kty", "crv", "x", "y")})


def issue(payload: dict, identity: dict, holder_jwk: dict, *, issuer: str = ISSUER_ID) -> dict:
    """Sign a blind SD-JWT binding the holder key, returning it with its disclosures."""
    claims = _validate_payload(payload, issuer)
    private_fields = _validate_identity(identity, claims)
    holder = _validate_holder_jwk(holder_jwk)
    issuer_key, kid = issuer_private_jwk()

    user_claims = {**claims, **{SDObj(name): value for name, value in private_fields.items()}}
    try:
        issued = SDJWTIssuer(
            user_claims=user_claims,
            issuer_key=issuer_key,
            holder_key=holder,
            sign_alg=ISSUER_ALG,
            add_decoy_claims=False,
            extra_header_parameters={"typ": ISSUER_TYP, "kid": kid},
        )
    except (ValueError, TypeError, KeyError) as exc:
        raise ClaimError(f"issuance failed: {exc}") from exc

    disclosures: dict[str, str] = {}
    for disclosure in issued.ii_disclosures:
        entry = json.loads(disclosure.json)
        disclosures[entry[1]] = disclosure.b64
    return {"token": issued.serialized_sd_jwt, "disclosures": disclosures}
