"""Issuer key management. The signing key lives only in FIELD_MARK_KEY_FILE."""

import os
import tempfile
from pathlib import Path

from jwcrypto import jwk

from .errors import KeyConfigError
from .profile import ENV_KEY_FILE, ISSUER_CRV

_KTY = "OKP"


def _key_path() -> Path:
    value = os.environ.get(ENV_KEY_FILE)
    if not value:
        raise KeyConfigError(f"{ENV_KEY_FILE} is not set")
    return Path(value)


def _generate_key_file(path: Path) -> jwk.JWK:
    key = jwk.JWK.generate(kty=_KTY, crv=ISSUER_CRV)
    pem = key.export_to_pem(private_key=True, password=None)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".issuer-key-")
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(pem)
        os.chmod(tmp, 0o600)
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)
    return key


def issuer_private_jwk() -> tuple[jwk.JWK, str]:
    """Load (or create and persist) the Ed25519 issuer key. Returns (key, kid)."""
    path = _key_path()
    if path.exists():
        try:
            key = jwk.JWK.from_pem(path.read_bytes())
        except Exception as exc:
            raise KeyConfigError(f"cannot read issuer key at {path}") from exc
    else:
        key = _generate_key_file(path)
    try:
        public = key.export_public(as_dict=True)
    except Exception as exc:
        raise KeyConfigError("issuer key has no public part") from exc
    if public.get("kty") != _KTY or public.get("crv") != ISSUER_CRV:
        raise KeyConfigError(f"issuer key must be {_KTY}/{ISSUER_CRV}")
    return key, key.thumbprint()


def public_jwk() -> dict:
    """Public issuer JWK for GET /v1/public/keys."""
    key, kid = issuer_private_jwk()
    public = key.export_public(as_dict=True)
    public["kid"] = kid
    return public
