"""Typed claim drafts from certificate and resume content.

Predicates use the closed Module 02 vocabulary. Drafts carry only enum
values; no raw text or identifiers ever leave the parser.
"""

import re

from .intake_links import normalize_display_text

_TOKEN_RE = re.compile(r"[a-z0-9]+")

ISSUERS = ("aws", "microsoft", "credly", "nptel", "digilocker", "open_badges")
_ISSUER_TOKEN_MARKERS: dict[str, frozenset[str]] = {
    "aws": frozenset({"aws"}),
    "microsoft": frozenset({"microsoft"}),
    "credly": frozenset({"credly", "acclaim"}),
    "nptel": frozenset({"nptel"}),
    "digilocker": frozenset({"digilocker"}),
}
_ISSUER_PHRASE_MARKERS: dict[str, tuple[str, ...]] = {
    "aws": ("amazon web services",),
    "open_badges": ("open badges",),
}
_CERTIFICATE_TOKENS = frozenset(
    {"certificate", "certificates", "certified", "certification", "credential", "credentials"}
)
_CREDLY_HOSTS = frozenset({"credly.com", "credly.acclaim.com"})

_WINNER_TOKENS = frozenset({"won", "winner", "winners", "champion", "1st"})
_WINNER_PHRASES = ("first place", "first prize")
_FINALIST_TOKENS = frozenset({"finalist", "finalists", "2nd"})
_FINALIST_PHRASES = ("runner-up", "runner up", "second place", "top 3", "top 5", "top 10")
_TOP_ONE_RE = re.compile(r"\btop\s*1\b")
_RANK_ONE_RE = re.compile(r"\brank(?:ed)?\s*1\b")


def _tokens(text: str) -> set[str]:
    return set(_TOKEN_RE.findall(normalize_display_text(text).lower()))


def detect_issuer(text: str, qr_hosts: frozenset[str]) -> tuple[str | None, bool]:
    """Return (issuer, ambiguous). QR credly hosts count only when no text marker exists."""
    toks = _tokens(text)
    lowered = normalize_display_text(text).lower()
    found: list[str] = []
    for issuer in ISSUERS:
        if (
            toks & _ISSUER_TOKEN_MARKERS.get(issuer, frozenset())
            or any(phrase in lowered for phrase in _ISSUER_PHRASE_MARKERS.get(issuer, ()))
        ):
            found.append(issuer)
    if not found and qr_hosts & _CREDLY_HOSTS:
        found.append("credly")
    if not found:
        return None, False
    return found[0], len(found) > 1


def credential_draft(
    text: str, qr_hosts: frozenset[str]
) -> tuple[dict[str, str] | None, bool]:
    """Return (draft, issuer_ambiguous). Draft is None when no credential signal exists."""
    toks = _tokens(text)
    issuer, ambiguous = detect_issuer(text, qr_hosts)
    if issuer is None and not (toks & _CERTIFICATE_TOKENS):
        return None, False
    if "revoked" in toks:
        validity = "revoked"
    elif "expired" in toks:
        validity = "expired"
    else:
        validity = "unknown"
    return (
        {
            "predicate": "holds_credential",
            "source": "credential",
            "issuer": issuer if issuer is not None else "other",
            "record": "found",
            "holder": "unknown",
            "validity": validity,
            "proof": "unchecked",
        },
        ambiguous,
    )


def hackathon_drafts(text: str) -> list[dict[str, object]]:
    drafts: list[dict[str, object]] = []
    seen: set[tuple[object, ...]] = set()
    for line in normalize_display_text(text).splitlines():
        lowered = line.lower()
        if "hackathon" not in lowered:
            continue
        toks = set(_TOKEN_RE.findall(lowered))
        winner = bool(toks & _WINNER_TOKENS) or any(
            phrase in lowered for phrase in _WINNER_PHRASES
        ) or bool(_TOP_ONE_RE.search(lowered) or _RANK_ONE_RE.search(lowered))
        finalist = bool(toks & _FINALIST_TOKENS) or any(
            phrase in lowered for phrase in _FINALIST_PHRASES
        )
        if finalist:
            outcome = "finalist"
        elif winner:
            outcome = "winner"
        else:
            outcome = "submitted"
        draft: dict[str, object] = {
            "predicate": "achieved_result",
            "source": "hackathon",
            "outcome": outcome,
            "organizer_confirmed": False,
        }
        key = tuple(sorted(draft.items()))
        if key not in seen:
            seen.add(key)
            drafts.append(draft)
    return drafts
