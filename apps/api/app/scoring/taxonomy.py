"""Canonical skill taxonomy and the versioned cue dictionary (docs/03-scoring.md).

One owner for the ten canonical skill IDs, their aliases and the
necessity / frequency / proficiency cue vocabularies used by the local
JD parser and the deterministic importance adapter.
"""

from __future__ import annotations


class ScoringError(ValueError):
    """Domain error carrying a stable machine-readable code."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message

    def __str__(self) -> str:
        return f"{self.code}: {self.message}"


CANONICAL_SKILLS: tuple[str, ...] = (
    "debugging",
    "automated_testing",
    "backend_delivery",
    "caching",
    "sql",
    "algorithms",
    "ml_experimentation",
    "reproducibility",
    "collaboration",
    "release_engineering",
)

SKILL_INDEX: dict[str, int] = {skill: i for i, skill in enumerate(CANONICAL_SKILLS)}

# Aliases are matched case-insensitively on word boundaries over the JD or
# the assistant question. Language tags (Go, C, R, ...) are deliberately not
# aliases: they are protected terms that surface for manual selection.
ALIASES: dict[str, str] = {
    # debugging
    "debugging": "debugging",
    "debugged": "debugging",
    "debugger": "debugging",
    "debug": "debugging",
    "troubleshooting": "debugging",
    "troubleshoot": "debugging",
    "bug fixing": "debugging",
    "bugfixing": "debugging",
    "bug fix": "debugging",
    "fix bugs": "debugging",
    "debugging skills": "debugging",
    # automated_testing
    "automated testing": "automated_testing",
    "test automation": "automated_testing",
    "test driven development": "automated_testing",
    "automated tests": "automated_testing",
    "integration testing": "automated_testing",
    "integration tests": "automated_testing",
    "unit testing": "automated_testing",
    "unit tests": "automated_testing",
    "test writing": "automated_testing",
    "writing tests": "automated_testing",
    "testing": "automated_testing",
    "tested": "automated_testing",
    "tests": "automated_testing",
    "test": "automated_testing",
    "tdd": "automated_testing",
    "qa": "automated_testing",
    # backend_delivery
    "backend development": "backend_delivery",
    "back-end development": "backend_delivery",
    "backend services": "backend_delivery",
    "api development": "backend_delivery",
    "api design": "backend_delivery",
    "server-side": "backend_delivery",
    "server side": "backend_delivery",
    "backend": "backend_delivery",
    "back-end": "backend_delivery",
    "back end": "backend_delivery",
    "microservices": "backend_delivery",
    "microservice": "backend_delivery",
    "rest api": "backend_delivery",
    "apis": "backend_delivery",
    "api": "backend_delivery",
    # caching
    "cache invalidation": "caching",
    "caching": "caching",
    "caches": "caching",
    "cache": "caching",
    "memoization": "caching",
    "memoisation": "caching",
    "redis": "caching",
    "memcached": "caching",
    # sql
    "relational databases": "sql",
    "query optimization": "sql",
    "stored procedures": "sql",
    "database design": "sql",
    "database queries": "sql",
    "sql queries": "sql",
    "query tuning": "sql",
    "postgresql": "sql",
    "postgres": "sql",
    "databases": "sql",
    "database": "sql",
    "mysql": "sql",
    "sqlite": "sql",
    "rdbms": "sql",
    "sql": "sql",
    # algorithms
    "data structures and algorithms": "algorithms",
    "data structures": "algorithms",
    "complexity analysis": "algorithms",
    "graph algorithms": "algorithms",
    "dynamic programming": "algorithms",
    "algorithms": "algorithms",
    "algorithmic": "algorithms",
    "algorithm": "algorithms",
    "dsa": "algorithms",
    # ml_experimentation
    "ml experimentation": "ml_experimentation",
    "machine learning": "ml_experimentation",
    "machine-learning": "ml_experimentation",
    "ml experiments": "ml_experimentation",
    "model evaluation": "ml_experimentation",
    "model training": "ml_experimentation",
    "training models": "ml_experimentation",
    "deep learning": "ml_experimentation",
    "experimentation": "ml_experimentation",
    "ml": "ml_experimentation",
    # reproducibility
    "reproducible builds": "reproducibility",
    "experiment tracking": "reproducibility",
    "deterministic builds": "reproducibility",
    "reproducibility": "reproducibility",
    "reproducible": "reproducibility",
    "reproduce": "reproducibility",
    # collaboration
    "pair programming": "collaboration",
    "code reviews": "collaboration",
    "code review": "collaboration",
    "peer review": "collaboration",
    "collaboration": "collaboration",
    "collaborate": "collaboration",
    "mentorship": "collaboration",
    "mentoring": "collaboration",
    "teamwork": "collaboration",
    "reviewed": "collaboration",
    "reviews": "collaboration",
    "mentor": "collaboration",
    "review": "collaboration",
    # release_engineering
    "continuous integration": "release_engineering",
    "continuous delivery": "release_engineering",
    "continuous deployment": "release_engineering",
    "release engineering": "release_engineering",
    "release management": "release_engineering",
    "deployments": "release_engineering",
    "deployment": "release_engineering",
    "ci/cd": "release_engineering",
    "ci cd": "release_engineering",
    "deployed": "release_engineering",
    "deploying": "release_engineering",
    "pipelines": "release_engineering",
    "pipeline": "release_engineering",
    "releases": "release_engineering",
    "released": "release_engineering",
    "cicd": "release_engineering",
    "release": "release_engineering",
    "deploy": "release_engineering",
    "ci": "release_engineering",
    "cd": "release_engineering",
    # Hindi cue aliases (mixed English/Hindi JD and questions)
    "डिबगिंग": "debugging",
    "डिबग": "debugging",
    "टेस्टिंग": "automated_testing",
    "परीक्षण": "automated_testing",
    "ऑटोमेटेड टेस्टिंग": "automated_testing",
    "बैकएंड": "backend_delivery",
    "बैक-एंड": "backend_delivery",
    "कैशिंग": "caching",
    "कैश": "caching",
    "एसक्यूएल": "sql",
    "एल्गोरिदम": "algorithms",
    "मशीन लर्निंग": "ml_experimentation",
    "एमएल": "ml_experimentation",
    "पुनरुत्पादनीयता": "reproducibility",
    "सहयोग": "collaboration",
    "टीमवर्क": "collaboration",
    "रिलीज़": "release_engineering",
    "डिप्लॉयमेंट": "release_engineering",
    "सीआई/सीडी": "release_engineering",
}

# Short ambiguous language tags. Never map to a skill; surface for manual
# selection instead (docs/03-scoring.md: "Protect short ambiguous aliases").
PROTECTED_TERMS: tuple[str, ...] = ("go", "c", "r", "rust")

# --- Cue vocabularies (all lowercase; phrases matched as substrings) ---

NEGATION_WORDS: tuple[str, ...] = (
    "no",
    "not",
    "never",
    "without",
    "don't",
    "doesn't",
    "isn't",
    "aren't",
    "won't",
    "lacking",
    "except",
    "excluding",
    "unnecessary",
)

NEGATION_PHRASES: tuple[str, ...] = (
    "lack of",
    "no need",
    "nothing to do with",
    "free of",
)

NECESSITY_REQUIRED: tuple[str, ...] = (
    "required",
    "requirement",
    "requirements",
    "must",
    "mandatory",
    "essential",
    "critical",
    "necessary",
    "non-negotiable",
    "आवश्यक",
    "ज़रूरी",
    "जरूरी",
    "अनिवार्य",
)

NECESSITY_REQUIRED_PHRASES: tuple[str, ...] = (
    "must have",
    "need to have",
    "needs to have",
    "have to have",
)

NECESSITY_PREFERRED: tuple[str, ...] = (
    "preferred",
    "prefer",
    "preferable",
    "desirable",
    "plus",
    "bonus",
    "advantage",
    "ideally",
    "should",
    "पसंदीदा",
    "बेहतर",
    "वांछनीय",
    "प्राथमिकता",
)

NECESSITY_PREFERRED_PHRASES: tuple[str, ...] = (
    "nice to have",
    "nice-to-have",
    "good to have",
    "would be a plus",
    "familiarity with",
    "familiar with",
    "bonus points",
)

FREQ_PRIMARY: tuple[str, ...] = (
    "primary",
    "primarily",
    "core",
    "central",
    "main",
    "key",
    "daily",
    "mostly",
    "day to day",
    "day-to-day",
    "focus on",
    "centered on",
)

FREQ_RECURRING: tuple[str, ...] = (
    "recurring",
    "regular",
    "regularly",
    "often",
    "frequently",
    "weekly",
    "routine",
)

FREQ_OCCASIONAL: tuple[str, ...] = (
    "occasional",
    "occasionally",
    "sometimes",
    "rarely",
    "from time to time",
    "time to time",
)

PROF_LEAD: tuple[str, ...] = (
    "lead",
    "leads",
    "leading",
    "architect",
    "architecting",
    "mentor",
    "mentoring",
    "set the direction",
    "set direction",
    "drive the",
)

PROF_OWN: tuple[str, ...] = (
    "own",
    "owns",
    "owning",
    "ownership",
    "responsible for",
    "responsibility for",
    "take responsibility",
    "design",
    "designs",
    "designing",
    "drive",
    "drives",
    "driving",
    "end to end",
    "end-to-end",
    "head of",
)

PROF_DELIVER: tuple[str, ...] = (
    "deliver",
    "delivers",
    "delivering",
    "build",
    "builds",
    "building",
    "implement",
    "implements",
    "implementing",
    "develop",
    "develops",
    "developing",
    "write",
    "writes",
    "writing",
    "create",
    "creates",
    "creating",
    "ship",
    "ships",
    "shipping",
    "produce",
    "produces",
    "hands-on",
    "hand on",
    "proficient in",
    "working knowledge of",
    "strong",
    "solid",
)

PROF_ASSIST: tuple[str, ...] = (
    "assist",
    "assists",
    "assisting",
    "support",
    "supports",
    "supporting",
    "help with",
    "helps with",
    "basic",
    "basics",
    "exposure to",
    "awareness of",
    "familiarity with",
    "familiar with",
    "participate",
    "contribute to",
    "some",
)

PROF_LEVEL: dict[str, int] = {"lead": 4, "own": 3, "deliver": 2, "assist": 1}


def importance_priority(necessity: str, frequency: str, required: bool) -> int:
    """Deterministic cue-to-priority mapping shared by extract and the
    importance adapter: required -> 5, preferred or primary -> 3, else 1."""
    if required or necessity == "required":
        return 5
    if necessity == "preferred" or frequency == "primary":
        return 3
    return 1
