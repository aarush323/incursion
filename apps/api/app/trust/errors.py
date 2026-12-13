class TrustError(Exception):
    """Base error for the trust module."""


class KeyConfigError(TrustError):
    """Issuer key missing, unreadable or of the wrong type."""


class ProfileError(TrustError):
    """Violation of the locked SD-JWT profile (alg, typ, crit, _sd_alg)."""


class SignatureError(TrustError):
    """Signature, kid binding or holder proof failed to verify."""


class ClaimError(TrustError):
    """Claim schema, duplicate claim, disclosure or temporal bound violation."""
