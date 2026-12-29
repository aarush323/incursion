"""Issuer key management.

The signing key lives in FIELD_MARK_KEY_FILE by default. When FIELD_KEY_STORAGE=db
it lives in the database table `issuer_keys` instead, so it survives ephemeral
filesystems (e.g. free-tier container hosts). The private key is never logged.
"""

import os
import tempfile
from pathlib import Path

from jwcrypto import jwk

from ..config import settings
from .errors import KeyConfigError
from .profile import ENV_KEY_FILE, ISSUER_CRV

_KTY = "OKP"
_DB_CACHE: jwk.JWK | None = None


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


def _load_or_create_db_key() -> jwk.JWK:
    """Read the issuer key from the database, creating it once under a lock."""
    try:
        import psycopg
    except ImportError as exc:  # pragma: no cover - psycopg is a runtime dependency
        raise KeyConfigError("database key storage requires psycopg") from exc
    try:
        with psycopg.connect(
            host=settings.field_db_host,
            port=settings.field_port,
            user=settings.field_db_user,
            password=settings.field_db_password,
            dbname=settings.field_db_name
            or ("fieldmark" if settings.collection_mode == "fixture" else "fieldmark_live"),
            sslmode=settings.field_db_sslmode,
            connect_timeout=10,
        ) as conn:
            with conn.transaction():
                conn.execute("SELECT pg_advisory_xact_lock(hashtext('fieldmark_issuer_key'))")
                conn.execute(
                    """CREATE TABLE IF NOT EXISTS issuer_keys (
                        id smallint PRIMARY KEY CHECK (id = 1),
                        kid text NOT NULL,
                        pem text NOT NULL,
                        created timestamptz NOT NULL DEFAULT now()
                    )"""
                )
                row = conn.execute("SELECT pem FROM issuer_keys WHERE id = 1").fetchone()
                if row is None:
                    key = jwk.JWK.generate(kty=_KTY, crv=ISSUER_CRV)
                    pem = key.export_to_pem(private_key=True, password=None)
                    text = pem.decode("ascii") if isinstance(pem, bytes) else pem
                    conn.execute(
                        "INSERT INTO issuer_keys (id, kid, pem) VALUES (1, %s, %s) "
                        "ON CONFLICT (id) DO NOTHING",
                        (key.thumbprint(), text),
                    )
                    row = conn.execute("SELECT pem FROM issuer_keys WHERE id = 1").fetchone()
                if row is None:
                    raise KeyConfigError("issuer key row missing after insert")
                stored = row[0]
                try:
                    return jwk.JWK.from_pem(stored.encode("ascii") if isinstance(stored, str) else stored)
                except Exception as exc:
                    raise KeyConfigError("cannot read issuer key from database") from exc
    except KeyConfigError:
        raise
    except Exception as exc:
        raise KeyConfigError("cannot load issuer key from database") from exc


def _load_private_jwk() -> jwk.JWK:
    global _DB_CACHE
    if settings.field_key_storage == "db":
        if _DB_CACHE is None:
            _DB_CACHE = _load_or_create_db_key()
        return _DB_CACHE
    path = _key_path()
    if path.exists():
        try:
            return jwk.JWK.from_pem(path.read_bytes())
        except Exception as exc:
            raise KeyConfigError(f"cannot read issuer key at {path}") from exc
    return _generate_key_file(path)


def issuer_private_jwk() -> tuple[jwk.JWK, str]:
    """Load (or create and persist) the Ed25519 issuer key. Returns (key, kid)."""
    key = _load_private_jwk()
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
