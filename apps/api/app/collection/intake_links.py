"""Allowlisted link extraction for document intake.

Only exact configured ASCII hosts with fixed route patterns ever become
suggestions. Locators are normalized host+path strings. Query strings,
fragments, userinfo, ports, IP literals, encoded separators, traversal,
bidi formatting and non-ASCII hosts or paths are never extracted or kept.
No network access is used anywhere in this module.
"""

import ipaddress
import re
import unicodedata
from collections.abc import Callable
from dataclasses import dataclass
from urllib.parse import urlsplit

_BIDI_FORMAT_CHARS = frozenset(
    "\u061c\u200b\u200e\u200f\u202a\u202b\u202c\u202d\u202e\u2066\u2067\u2068\u2069\ufeff\u00ad"
)
_CONTAMINANT_CHARS = "".join(sorted(_BIDI_FORMAT_CHARS))

# Captures bidi/control contaminants so contaminated URLs are rejected whole
# instead of being truncated into a valid-looking prefix.
_URL_SCAN = re.compile(
    "https://[A-Za-z0-9._~:/?#\\[\\]@!$&'()*+,;=%~\\-\\\\"
    + _CONTAMINANT_CHARS
    + "]+",
    re.IGNORECASE,
)
_TRAILING_PUNCTUATION = set(".,;:!?'\"*_~)]}>")


def normalize_display_text(text: str) -> str:
    text = unicodedata.normalize("NFKC", text)
    return "".join(
        ch
        if ch == "\n"
        else " "
        if unicodedata.category(ch) in ("Cc", "Cf", "Cs")
        or ch in _BIDI_FORMAT_CHARS
        else ch
        for ch in text
    )


def extract_text_urls(text: str) -> list[str]:
    urls: list[str] = []
    for match in _URL_SCAN.finditer(text):
        raw = match.group(0)
        while raw and raw[-1] in _TRAILING_PUNCTUATION:
            raw = raw[:-1]
        normalized = unicodedata.normalize("NFKC", raw)
        while normalized and normalized[-1] in _TRAILING_PUNCTUATION:
            normalized = normalized[:-1]
        urls.append(normalized)
    return urls


@dataclass(frozen=True)
class _Route:
    source: str
    host: str
    path_re: re.Pattern[str]
    locator: Callable[[re.Match[str]], str]
    reject_reserved_first: bool = False


def _profile_locator(m: re.Match[str], host: str) -> str:
    return f"{host}/{m['user'].lower()}"


def _handle_locator(m: re.Match[str], host: str) -> str:
    return f"{host}/{m['handle'].lower()}"


_ROUTES: tuple[_Route, ...] = (
    _Route(
        "github",
        "github.com",
        re.compile(
            r"/(?P<user>[A-Za-z0-9](?:[A-Za-z0-9-]{0,37}[A-Za-z0-9])?)(?:/.*)?"
        ),
        lambda m: _profile_locator(m, "github.com"),
        True,
    ),
    _Route(
        "gitlab",
        "gitlab.com",
        re.compile(
            r"/(?P<user>[A-Za-z0-9](?:[A-Za-z0-9_.-]{0,253}[A-Za-z0-9])?)(?:/.*)?"
        ),
        lambda m: _profile_locator(m, "gitlab.com"),
        True,
    ),
    _Route(
        "codeforces",
        "codeforces.com",
        re.compile(r"/profile/(?P<handle>[A-Za-z0-9_.-]{1,64})"),
        lambda m: _handle_locator(m, "codeforces.com/profile"),
    ),
    _Route(
        "atcoder",
        "atcoder.jp",
        re.compile(r"/users/(?P<handle>[A-Za-z0-9_-]{1,64})"),
        lambda m: _handle_locator(m, "atcoder.jp/users"),
    ),
    _Route(
        "huggingface",
        "huggingface.co",
        re.compile(
            r"/(?P<user>[A-Za-z0-9](?:[A-Za-z0-9-]{0,63}[A-Za-z0-9])?)(?:/.*)?"
        ),
        lambda m: _profile_locator(m, "huggingface.co"),
        True,
    ),
    _Route(
        "kaggle",
        "kaggle.com",
        re.compile(r"/(?P<user>[A-Za-z0-9_-]{1,64})"),
        lambda m: _profile_locator(m, "kaggle.com"),
        True,
    ),
    _Route(
        "pypi",
        "pypi.org",
        re.compile(r"/user/(?P<name>[A-Za-z0-9_.-]{1,128})"),
        lambda m: f"pypi.org/user/{m['name'].lower()}",
    ),
    _Route(
        "pypi",
        "pypi.org",
        re.compile(r"/(?:project|p)/(?P<name>[A-Za-z0-9_.-]{1,128})"),
        lambda m: f"pypi.org/project/{m['name'].lower()}",
    ),
    _Route(
        "leetcode",
        "leetcode.com",
        re.compile(r"/u/(?P<handle>[A-Za-z0-9_.-]{1,64})"),
        lambda m: f"leetcode.com/u/{m['handle'].lower()}",
    ),
    _Route(
        "leetcode",
        "leetcode.com",
        re.compile(r"/(?P<handle>[A-Za-z0-9_.-]{1,64})"),
        lambda m: f"leetcode.com/u/{m['handle'].lower()}",
        True,
    ),
    _Route(
        "codechef",
        "codechef.com",
        re.compile(r"/users/(?P<handle>[A-Za-z0-9_-]{1,64})"),
        lambda m: _handle_locator(m, "codechef.com/users"),
    ),
    _Route(
        "credential",
        "credly.com",
        re.compile(
            r"/users/(?P<name>[A-Za-z0-9._-]{1,64})"
            r"(?:/badges(?:/(?P<badge>[A-Za-z0-9-]{1,128}))?)?"
        ),
        lambda m: f"credly.com/users/{m['name'].lower()}"
        + (f"/badges/{m['badge']}" if m["badge"] else ""),
    ),
    _Route(
        "credential",
        "credly.acclaim.com",
        re.compile(r"/badges/(?P<badge>[A-Za-z0-9-]{1,128})"),
        lambda m: f"credly.acclaim.com/badges/{m['badge']}",
    ),
)

_ROUTES_BY_HOST: dict[str, tuple[_Route, ...]] = {}
for _route in _ROUTES:
    _ROUTES_BY_HOST.setdefault(_route.host, ())
    _ROUTES_BY_HOST[_route.host] += (_route,)

_RESERVED_FIRST_SEGMENTS = frozenset(
    {
        "about", "account", "accounts", "api", "apps", "auth", "badges", "blog",
        "careers", "code", "collections", "community", "companies", "company",
        "competitions", "contact", "contest", "contests", "customer-stories",
        "dashboard", "datasets", "developers", "discuss", "discussion", "docs",
        "downloads", "education", "enterprise", "events", "examples", "explore",
        "features", "forum", "guides", "help", "home", "index", "interview",
        "jobs", "join", "leaderboard", "learn", "login", "logout", "main",
        "marketplace", "models", "new", "notifications", "open-source",
        "organizations", "orgs", "partners", "post", "practice", "premium",
        "pricing", "privacy", "problems", "problemset", "profile", "profiles",
        "pulls", "readme", "redirect", "search", "security", "services",
        "session", "sessions", "settings", "showcases", "signin", "signup",
        "site", "solutions", "spaces", "sponsors", "status", "store",
        "subscribe", "support", "teams", "terms", "topics", "trending",
        "tutorials", "users", "watch",
    }
)


def _is_ip_literal(host: str) -> bool:
    try:
        ipaddress.ip_address(host)
    except ValueError:
        return False
    return True


def parse_allowed_url(url: str) -> tuple[str, str] | None:
    """Return (source, locator) for an allowed URL, or None."""
    url = unicodedata.normalize("NFKC", url)
    try:
        parts = urlsplit(url)
    except ValueError:
        return None
    if parts.scheme.lower() != "https":
        return None
    if parts.username is not None or parts.password is not None or parts.port is not None:
        return None
    host = parts.hostname
    if host is None or not host.isascii():
        return None
    host = host.lower()
    host = host.removeprefix("www.")
    if _is_ip_literal(host):
        return None
    path = parts.path
    if (
        not path
        or not path.isascii()
        or "%" in path
        or "\\" in path
        or ".." in path
        or any(ord(ch) < 0x21 or ch in _BIDI_FORMAT_CHARS for ch in path)
    ):
        return None
    path = path.rstrip("/") or "/"
    for route in _ROUTES_BY_HOST.get(host, ()):
        match = route.path_re.fullmatch(path)
        if match is None:
            continue
        if route.reject_reserved_first:
            first = path.lstrip("/").split("/", 1)[0].lower()
            if first in _RESERVED_FIRST_SEGMENTS:
                return None
        return route.source, route.locator(match)
    return None


def suggestions_from_urls(urls: list[str]) -> list[dict[str, str]]:
    found: dict[tuple[str, str], None] = {}
    for url in urls:
        hit = parse_allowed_url(url)
        if hit is not None:
            found[hit] = None
    return [{"source": source, "locator": locator} for source, locator in sorted(found)]
