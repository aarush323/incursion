"""Seed realistic synthetic demo data through the real Fieldmark API.

Run against a fixture-mode API with its background worker running:

    apps/api/.venv/bin/python scripts/seed_demo.py
    apps/api/.venv/bin/python scripts/seed_demo.py --api http://127.0.0.1:8047

The script never writes analysis results directly. It signs in as each demo
account and drives the product flows: publish roles, invite candidates, collect
and analyse synthetic evidence, preview and issue signed cards, approve identity
reveals, decide applications, add manager notes and send feedback.

Everything is idempotent and resumable: progress plus local demo wallet
material for seeded cards is kept in ``.local/seed-demo.json`` (mode 600), and
new demo account credentials are written once to ``.local/demo-accounts.txt``.
Existing database rows for the original accounts are left untouched.
"""

from __future__ import annotations

import argparse
import asyncio
import base64
import hashlib
import json
import os
import secrets
import sys
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from uuid import uuid4

import httpx
from jwcrypto import jwk, jws

ROOT = Path(__file__).resolve().parents[1]
LOCAL = ROOT / ".local"
ACCESS_PATH = LOCAL / "access.txt"
ACCOUNTS_PATH = LOCAL / "demo-accounts.txt"
MANIFEST_PATH = LOCAL / "seed-demo.json"

sys.path.insert(0, str(ROOT / "apps" / "api"))

INFERENCE_SKILLS = ["redis", "python", "sql", "testing", "caching", "graphs", "ml"]

# ---------------------------------------------------------------------------
# Demo people and accounts
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class Person:
    key: str
    name: str
    college: str
    email: str


CANDIDATES: tuple[Person, ...] = (
    Person("ananya", "Ananya Sharma", "IIT Bombay", "ananya.sharma@fieldmark.example"),
    Person("rohan", "Rohan Mehta", "BITS Pilani", "rohan.mehta@fieldmark.example"),
    Person("meera", "Meera Pillai", "VIT Vellore", "meera.pillai@fieldmark.example"),
    Person("aditya", "Aditya Rao", "NIT Surathkal", "aditya.rao@fieldmark.example"),
    Person("ishita", "Ishita Banerjee", "Jadavpur University", "ishita.banerjee@fieldmark.example"),
    Person("priya", "Priya Nair", "NIT Trichy", "priya.nair@fieldmark.example"),
    Person("kabir", "Kabir Verma", "Delhi Technological University", "kabir.verma@fieldmark.example"),
    Person("tara", "Tara Joshi", "IIT Delhi", "tara.joshi@fieldmark.example"),
    Person("sneha", "Sneha Kulkarni", "COEP Technological University", "sneha.kulkarni@fieldmark.example"),
    Person("arjun", "Arjun Iyer", "IIIT Hyderabad", "arjun.iyer@fieldmark.example"),
)

MANAGERS: dict[str, tuple[str, str]] = {
    # key -> (email, organization label); "manager" and "manager2" already exist.
    "manager": ("manager@fieldmark.example", "Summit Systems"),
    "manager2": ("manager2@fieldmark.example", "Orbit Works"),
    "manager3": ("manager3@fieldmark.example", "Meridian Labs"),
}

NEW_ACCOUNTS: dict[str, tuple[str, str]] = {
    MANAGERS["manager3"][0]: ("manager", MANAGERS["manager3"][1]),
    **{person.email: ("candidate", person.name) for person in CANDIDATES},
}

# ---------------------------------------------------------------------------
# Roles, evidence and applications
# ---------------------------------------------------------------------------

ROLES: dict[str, dict[str, Any]] = {
    "summit_payments": {
        "manager": "manager",
        "title": "Senior Backend Engineer, Payments",
        "cutoff": 70,
        "requirements": [
            {"skill": "backend_delivery", "target": 4, "weight": 35, "required": True},
            {"skill": "automated_testing", "target": 4, "weight": 25, "required": True},
            {"skill": "debugging", "target": 3, "weight": 25, "required": True},
            {"skill": "algorithms", "target": 3, "weight": 15, "required": False},
        ],
    },
    "summit_platform": {
        "manager": "manager",
        "title": "Platform Engineer, Release Infrastructure",
        "cutoff": 60,
        "requirements": [
            {"skill": "release_engineering", "target": 3, "weight": 30, "required": True},
            {"skill": "automated_testing", "target": 4, "weight": 25, "required": True},
            {"skill": "debugging", "target": 3, "weight": 25, "required": True},
            {"skill": "backend_delivery", "target": 3, "weight": 20, "required": True},
        ],
    },
    "summit_fullstack": {
        "manager": "manager",
        "title": "Full-Stack Product Engineer",
        "cutoff": 65,
        "requirements": [
            {"skill": "backend_delivery", "target": 3, "weight": 30, "required": True},
            {"skill": "automated_testing", "target": 3, "weight": 25, "required": True},
            {"skill": "debugging", "target": 3, "weight": 25, "required": True},
            {"skill": "collaboration", "target": 2, "weight": 20, "required": False},
        ],
    },
    "orbit_ml": {
        "manager": "manager2",
        "title": "Machine Learning Engineer, Search Ranking",
        "cutoff": 70,
        "requirements": [
            {"skill": "ml_experimentation", "target": 3, "weight": 35, "required": True},
            {"skill": "reproducibility", "target": 3, "weight": 20, "required": True},
            {"skill": "algorithms", "target": 3, "weight": 20, "required": True},
            {"skill": "backend_delivery", "target": 3, "weight": 15, "required": False},
            {"skill": "sql", "target": 2, "weight": 10, "required": False},
        ],
    },
    "orbit_data": {
        "manager": "manager2",
        "title": "Data Platform Engineer",
        "cutoff": 60,
        "requirements": [
            {"skill": "sql", "target": 3, "weight": 30, "required": True},
            {"skill": "backend_delivery", "target": 3, "weight": 25, "required": True},
            {"skill": "reproducibility", "target": 2, "weight": 20, "required": True},
            {"skill": "release_engineering", "target": 3, "weight": 15, "required": False},
            {"skill": "automated_testing", "target": 3, "weight": 10, "required": False},
        ],
    },
    "meridian_devtools": {
        "manager": "manager3",
        "title": "Software Engineer, Developer Tools",
        "cutoff": 55,
        "requirements": [
            {"skill": "debugging", "target": 3, "weight": 30, "required": True},
            {"skill": "automated_testing", "target": 4, "weight": 25, "required": True},
            {"skill": "backend_delivery", "target": 3, "weight": 20, "required": True},
            {"skill": "release_engineering", "target": 3, "weight": 15, "required": False},
            {"skill": "collaboration", "target": 2, "weight": 10, "required": False},
        ],
    },
    "meridian_graduate": {
        "manager": "manager3",
        "title": "Junior Software Engineer (Graduate)",
        "cutoff": 60,
        "requirements": [
            {"skill": "debugging", "target": 2, "weight": 30, "required": True},
            {"skill": "automated_testing", "target": 3, "weight": 30, "required": True},
            {"skill": "algorithms", "target": 3, "weight": 25, "required": True},
            {"skill": "backend_delivery", "target": 2, "weight": 15, "required": True},
        ],
    },
}


def _targets(*items: tuple[str, str]) -> list[dict[str, str]]:
    return [{"source": source, "locator": locator} for source, locator in items]


EVIDENCE: dict[str, dict[str, Any]] = {
    "ananya_full": {
        "candidate": "ananya",
        "targets": _targets(("rings", "summit"), ("github", "summit"), ("codeforces", "summit")),
        "claims": ["recovered_failure", "authored_change", "merged_change", "solved_problem"],
        "disposition": "clear",
        "skills": ["debugging", "automated_testing", "backend_delivery", "algorithms"],
        "days": 90,
    },
    "rohan_backend": {
        "candidate": "rohan",
        "targets": _targets(("rings", "summit"), ("github", "summit")),
        "claims": ["recovered_failure", "authored_change", "merged_change"],
        "disposition": "clear",
        "skills": ["debugging", "automated_testing", "backend_delivery"],
        "days": 90,
    },
    "meera_backend": {
        "candidate": "meera",
        "targets": _targets(("rings", "summit"), ("github", "summit")),
        "claims": ["recovered_failure", "authored_change", "merged_change"],
        "disposition": "clear",
        "skills": ["debugging", "automated_testing", "backend_delivery"],
        "days": 90,
    },
    "aditya_full": {
        "candidate": "aditya",
        "targets": _targets(("rings", "summit"), ("github", "summit"), ("codeforces", "summit")),
        "claims": ["recovered_failure", "authored_change", "merged_change", "solved_problem"],
        "disposition": "clear",
        "skills": ["debugging", "automated_testing", "backend_delivery", "algorithms"],
        "days": 90,
    },
    "ishita_sparse": {
        "candidate": "ishita",
        "targets": _targets(("codeforces", "summit")),
        "claims": ["solved_problem"],
        "disposition": "clear",
        "skills": ["algorithms"],
        "days": 60,
    },
    "priya_ml": {
        "candidate": "priya",
        "targets": _targets(("huggingface", "summit"), ("codeforces", "summit"), ("github", "summit")),
        "claims": ["trained_model", "solved_problem", "authored_change", "merged_change"],
        "disposition": "clear",
        "skills": ["ml_experimentation", "reproducibility", "algorithms", "automated_testing", "backend_delivery"],
        "days": 180,
    },
    "kabir_ml": {
        "candidate": "kabir",
        "targets": _targets(("huggingface", "summit"), ("codeforces", "summit"), ("github", "summit")),
        "claims": ["trained_model", "solved_problem", "authored_change", "merged_change"],
        "disposition": "clear",
        "skills": ["ml_experimentation", "reproducibility", "algorithms", "automated_testing", "backend_delivery"],
        "days": 180,
    },
    "tara_ml": {
        "candidate": "tara",
        "targets": _targets(("huggingface", "summit"), ("github", "summit")),
        "claims": ["trained_model", "authored_change", "merged_change"],
        "disposition": "clear",
        "skills": ["ml_experimentation", "reproducibility", "automated_testing", "backend_delivery"],
        "days": 180,
    },
    "sneha_flagged": {
        "candidate": "sneha",
        "targets": _targets(("rings", "ridge")),
        "claims": ["recovered_failure"],
        "disposition": "flagged",
        "skills": ["debugging"],
        "days": 90,
    },
    "sneha_clear": {
        "candidate": "sneha",
        "targets": _targets(("github", "summit")),
        "claims": ["authored_change", "merged_change"],
        "disposition": "clear",
        "skills": ["automated_testing", "backend_delivery"],
        "days": 90,
    },
    "arjun_review": {
        "candidate": "arjun",
        "targets": _targets(("rings", "terrace")),
        "claims": ["recovered_failure"],
        "disposition": "review",
        "skills": ["debugging"],
        "days": 90,
    },
}

# Each application is keyed by "<candidate>_<role>". When "share" is false the
# candidate accepts the invitation but has not yet issued a card to the role.
APPLICATIONS: dict[str, dict[str, Any]] = {
    # Summit Systems — Senior Backend Engineer, Payments
    "ananya_payments": {
        "candidate": "ananya", "role": "summit_payments", "evidence": "ananya_full",
        "share": ["debugging", "automated_testing", "backend_delivery", "algorithms"],
        "search": True, "cohort": True, "days": 90,
    },
    "rohan_payments": {
        "candidate": "rohan", "role": "summit_payments", "evidence": "rohan_backend",
        "share": ["debugging", "automated_testing", "backend_delivery"],
        "search": True, "cohort": True, "days": 90,
    },
    "meera_payments": {
        "candidate": "meera", "role": "summit_payments", "evidence": "meera_backend",
        "share": ["debugging", "automated_testing", "backend_delivery"],
        "search": True, "cohort": True, "days": 90,
    },
    "aditya_payments": {
        "candidate": "aditya", "role": "summit_payments", "evidence": "aditya_full",
        "share": ["debugging", "automated_testing", "backend_delivery", "algorithms"],
        "search": True, "cohort": True, "days": 90,
    },
    "ishita_payments": {
        "candidate": "ishita", "role": "summit_payments", "evidence": "ishita_sparse",
        "share": ["algorithms"],
        "search": True, "cohort": True, "days": 60,
    },
    # Summit Systems — Full-Stack Product Engineer
    "rohan_fullstack": {
        "candidate": "rohan", "role": "summit_fullstack", "evidence": "rohan_backend",
        "share": ["debugging", "automated_testing", "backend_delivery"],
        "search": True, "cohort": False, "days": 90,
    },
    # Summit Systems — Platform Engineer, Release Infrastructure
    "meera_platform": {
        "candidate": "meera", "role": "summit_platform", "evidence": "meera_backend",
        "share": ["debugging", "automated_testing", "backend_delivery"],
        "search": True, "cohort": False, "days": 90,
    },
    "aditya_platform": {
        "candidate": "aditya", "role": "summit_platform", "evidence": "aditya_full",
        "share": ["debugging", "automated_testing", "backend_delivery", "algorithms"],
        "search": True, "cohort": False, "days": 90,
    },
    "arjun_platform": {
        "candidate": "arjun", "role": "summit_platform", "evidence": "arjun_review",
        "share": False,
    },
    # Orbit Works — Machine Learning Engineer, Search Ranking
    "priya_orbit_ml": {
        "candidate": "priya", "role": "orbit_ml", "evidence": "priya_ml",
        "share": ["ml_experimentation", "reproducibility", "algorithms", "backend_delivery"],
        "search": True, "cohort": True, "days": 90,
    },
    "kabir_orbit_ml": {
        "candidate": "kabir", "role": "orbit_ml", "evidence": "kabir_ml",
        "share": ["ml_experimentation", "reproducibility", "algorithms", "backend_delivery"],
        "search": True, "cohort": True, "days": 90,
    },
    "tara_orbit_ml": {
        "candidate": "tara", "role": "orbit_ml", "evidence": "tara_ml",
        "share": ["ml_experimentation", "reproducibility", "backend_delivery"],
        "search": True, "cohort": False, "days": 90,
    },
    # Orbit Works — Data Platform Engineer
    "priya_orbit_data": {
        "candidate": "priya", "role": "orbit_data", "evidence": "priya_ml",
        "share": ["backend_delivery", "reproducibility", "automated_testing"],
        "search": True, "cohort": False, "days": 90,
    },
    "tara_orbit_data": {
        "candidate": "tara", "role": "orbit_data", "evidence": "tara_ml",
        "share": ["backend_delivery", "reproducibility", "automated_testing"],
        "search": False, "cohort": False, "days": 90,
    },
    # Meridian Labs — Software Engineer, Developer Tools
    "rohan_devtools": {
        "candidate": "rohan", "role": "meridian_devtools", "evidence": "rohan_backend",
        "share": ["debugging", "automated_testing", "backend_delivery"],
        "search": True, "cohort": True, "days": 90,
    },
    "meera_devtools": {
        "candidate": "meera", "role": "meridian_devtools", "evidence": "meera_backend",
        "share": ["debugging", "automated_testing", "backend_delivery"],
        "search": True, "cohort": True, "days": 90,
    },
    "sneha_devtools": {
        "candidate": "sneha", "role": "meridian_devtools", "evidence": "sneha_clear",
        "share": ["automated_testing", "backend_delivery"],
        "search": True, "cohort": True, "days": 90,
    },
    "ananya_devtools": {
        "candidate": "ananya", "role": "meridian_devtools", "evidence": "ananya_full",
        "share": ["debugging", "automated_testing", "backend_delivery", "algorithms"],
        "search": True, "cohort": True, "days": 90,
    },
    "priya_devtools": {
        "candidate": "priya", "role": "meridian_devtools", "evidence": "priya_ml",
        "share": ["automated_testing", "backend_delivery"],
        "search": True, "cohort": True, "days": 90,
    },
    # Meridian Labs — Junior Software Engineer (Graduate)
    "ananya_graduate": {
        "candidate": "ananya", "role": "meridian_graduate", "evidence": "ananya_full",
        "share": ["debugging", "automated_testing", "backend_delivery", "algorithms"],
        "search": True, "cohort": False, "days": 90,
    },
    "aditya_graduate": {
        "candidate": "aditya", "role": "meridian_graduate", "evidence": "aditya_full",
        "share": ["debugging", "automated_testing", "backend_delivery", "algorithms"],
        "search": True, "cohort": False, "days": 90,
    },
    "kabir_graduate": {
        "candidate": "kabir", "role": "meridian_graduate", "evidence": "kabir_ml",
        "share": False,
    },
    "ishita_graduate": {
        "candidate": "ishita", "role": "meridian_graduate", "evidence": "ishita_sparse",
        "share": ["algorithms"],
        "search": True, "cohort": False, "days": 60,
    },
}

PUBLIC_CARDS: dict[str, dict[str, Any]] = {
    "ananya_public": {
        "candidate": "ananya", "evidence": "ananya_full",
        "skills": ["backend_delivery", "automated_testing", "debugging", "algorithms"], "days": 60,
    },
    "priya_public": {
        "candidate": "priya", "evidence": "priya_ml",
        "skills": ["ml_experimentation", "reproducibility", "algorithms", "backend_delivery"], "days": 60,
    },
    "rohan_public": {
        "candidate": "rohan", "evidence": "rohan_backend",
        "skills": ["backend_delivery", "automated_testing", "debugging"], "days": 90,
    },
    "kabir_public": {
        "candidate": "kabir", "evidence": "kabir_ml",
        "skills": ["ml_experimentation", "reproducibility", "algorithms", "automated_testing"], "days": 45,
    },
    "aditya_public": {
        "candidate": "aditya", "evidence": "aditya_full",
        "skills": ["backend_delivery", "automated_testing", "algorithms"], "days": 60,
    },
}

# Pre-approved identity disclosures. Never leave pending requests behind: demo
# cards are bound to seed-held keys, not to a browser wallet.
REVEALS: tuple[dict[str, Any], ...] = (
    {"app": "ananya_payments", "fields": ["name", "college"], "purpose": "interview_coordination"},
    {"app": "aditya_payments", "fields": ["college"], "purpose": "credential_check"},
    {"app": "priya_orbit_ml", "fields": ["name", "college"], "purpose": "interview_coordination"},
    {"app": "meera_devtools", "fields": ["name"], "purpose": "interview_coordination"},
)

# Decisions are applied after cards exist. Decisions on the same application
# are ordered from first to last.
DECISIONS: tuple[dict[str, Any], ...] = (
    {"app": "ananya_payments", "action": "approve", "reason": "role_evidence"},
    {"app": "aditya_payments", "action": "approve", "reason": "role_evidence"},
    {"app": "meera_payments", "action": "approve", "reason": "role_evidence"},
    {"app": "rohan_payments", "action": "waitlist", "reason": "additional_evidence"},
    {"app": "ishita_payments", "action": "reject", "reason": "additional_evidence"},
    {"app": "priya_orbit_ml", "action": "approve", "reason": "role_evidence"},
    {"app": "kabir_orbit_ml", "action": "waitlist", "reason": "additional_evidence"},
    {"app": "tara_orbit_data", "action": "waitlist", "reason": "additional_evidence"},
    {"app": "meera_devtools", "action": "approve", "reason": "role_evidence"},
    {"app": "rohan_devtools", "action": "waitlist", "reason": "additional_evidence"},
    {"app": "ananya_devtools", "action": "reject", "reason": "additional_evidence"},
    {"app": "ananya_graduate", "action": "approve", "reason": "role_evidence"},
    {"app": "aditya_graduate", "action": "approve", "reason": "role_evidence"},
)

NOTES: tuple[dict[str, Any], ...] = (
    {"app": "ananya_payments", "body": "Strong GitHub delivery and testing evidence. Clean recovery on the Rings session; recommend a backend systems interview."},
    {"app": "rohan_payments", "body": "Solid backend and testing evidence. Algorithms not demonstrated for a senior role; keep warm while the loop finishes."},
    {"app": "meera_payments", "body": "Consistent backend delivery and testing. Approved to technical screen."},
    {"app": "aditya_payments", "body": "Full coverage against the rubric. Strong algorithms signal alongside backend delivery."},
    {"app": "ishita_payments", "body": "Only competitive-programming evidence so far. Not enough backend or debugging depth for this role."},
    {"app": "rohan_fullstack", "body": "Good backend coverage; no collaboration evidence yet. Worth a product-engineering conversation."},
    {"app": "meera_platform", "body": "Backend and testing map well. Release engineering is unknown — ask about deployment ownership in the screen."},
    {"app": "aditya_platform", "body": "Strong evidence overall; release engineering not demonstrated."},
    {"app": "priya_orbit_ml", "body": "Trained-model and reproducibility evidence aligns with the ranking role. Move to ML interview."},
    {"app": "kabir_orbit_ml", "body": "Strong experimentation; reproducibility is level 2 against a target of 3. Waitlist."},
    {"app": "tara_orbit_ml", "body": "Good ML and backend evidence; algorithms not demonstrated."},
    {"app": "priya_orbit_data", "body": "Backend, reproducibility and testing shown; SQL not yet demonstrated."},
    {"app": "tara_orbit_data", "body": "Backend, reproducibility and testing shown; SQL not yet demonstrated."},
    {"app": "rohan_devtools", "body": "Backend and testing solid; release and collaboration unknown."},
    {"app": "meera_devtools", "body": "Well-rounded backend and testing evidence for developer tools. Approved."},
    {"app": "sneha_devtools", "body": "Clear GitHub evidence is relevant. Her separate Rings record is flagged and under review."},
    {"app": "ananya_devtools", "body": "Strong skills, but the role needs demonstrated release engineering and collaboration that are currently unknown."},
    {"app": "priya_devtools", "body": "Testing and backend shown; debugging unknown for this role."},
    {"app": "ananya_graduate", "body": "Full coverage on the graduate rubric. Strong hire-track signal."},
    {"app": "aditya_graduate", "body": "Full coverage; strong algorithms and testing."},
    {"app": "ishita_graduate", "body": "Algorithms shown; backend and testing not yet demonstrated."},
)

FEEDBACK: tuple[dict[str, Any], ...] = (
    {
        "app": "ananya_payments",
        "body": "Thanks for sharing your evidence. Your GitHub changes and testing work stood out, and the failed-then-fixed session on Rings was a clear signal. We would like to invite you to a backend systems interview.",
        "skills": ["backend_delivery", "automated_testing"],
    },
    {
        "app": "rohan_payments",
        "body": "Your backend delivery and automated testing evidence is strong. For this senior payments role we would like to see algorithmic reasoning in the next conversation.",
        "skills": ["backend_delivery", "automated_testing"],
    },
    {
        "app": "ishita_payments",
        "body": "Thanks for applying. We only saw algorithms evidence for this role, which weighs 15% of the rubric. Adding a backend project with tests would make your record more competitive.",
        "skills": ["algorithms"],
    },
    {
        "app": "priya_orbit_ml",
        "body": "Your trained-model and reproducibility evidence maps well to search ranking. We would like to schedule an ML interview.",
        "skills": ["ml_experimentation", "reproducibility"],
    },
    {
        "app": "kabir_orbit_ml",
        "body": "Strong experimentation evidence. Reproducibility was demonstrated at level 2 against a target of 3, so we are keeping you on the waitlist for now.",
        "skills": ["ml_experimentation", "reproducibility"],
    },
    {
        "app": "meera_platform",
        "body": "Backend and testing evidence looks solid; release engineering is not yet demonstrated. We will follow up after the screen.",
        "skills": ["backend_delivery", "automated_testing"],
    },
    {
        "app": "meera_devtools",
        "body": "Your backend delivery and automated testing evidence fits the developer tools team. Approved to the next stage.",
        "skills": ["backend_delivery", "automated_testing"],
    },
    {
        "app": "ananya_devtools",
        "body": "Thanks for sharing your evidence. This role weights release engineering and collaboration, which we could not see in your record yet.",
        "skills": ["backend_delivery", "automated_testing", "debugging", "algorithms"],
    },
)


# ---------------------------------------------------------------------------
# Local files and accounts
# ---------------------------------------------------------------------------


def read_credentials(path: Path) -> dict[str, str]:
    if not path.exists():
        return {}
    rows: dict[str, str] = {}
    for line in path.read_text().splitlines():
        parts = line.split()
        if len(parts) == 2:
            rows[parts[0]] = parts[1]
    return rows


def write_private(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(path.name + ".tmp")
    fd = os.open(temp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    try:
        with os.fdopen(fd, "w") as handle:
            handle.write(content)
        os.chmod(temp, 0o600)
        os.replace(temp, path)
    finally:
        if temp.exists():
            temp.unlink()


class Manifest:
    def __init__(self, path: Path) -> None:
        self.path = path
        if path.exists():
            self.data = json.loads(path.read_text())
        else:
            self.data = {"version": 1}
        for section in (
            "roles", "analyses", "applications", "cards", "public_cards",
            "reveals", "decisions", "feedback", "inbox_read",
        ):
            self.data.setdefault(section, {})
        self.data.setdefault("notes", {})

    def save(self) -> None:
        write_private(self.path, json.dumps(self.data, indent=2, sort_keys=True) + "\n")


async def ensure_accounts() -> tuple[dict[str, str], dict[str, str]]:
    """Create or repair the demo accounts without touching existing users."""
    from fastapi_users import schemas as user_schemas
    from sqlalchemy import select

    from app.db import User, engine, sessions
    from app.identity import NewUser, manager as user_manager

    credentials: dict[str, str] = {}
    if ACCESS_PATH.exists():
        credentials.update(read_credentials(ACCESS_PATH))
    else:
        raise SystemExit(f"Missing {ACCESS_PATH}; run python -m app.bootstrap first")
    demo_credentials = read_credentials(ACCOUNTS_PATH)
    for email in NEW_ACCOUNTS:
        demo_credentials.setdefault(email, secrets.token_urlsafe(18))
    credentials.update(demo_credentials)

    missing: list[str] = []
    async with sessions() as db:
        users = user_manager(db)
        for email, (kind, label) in NEW_ACCOUNTS.items():
            password = demo_credentials[email]
            existing = await db.scalar(select(User).where(User.email == email))
            if existing is None:
                await users.create(
                    NewUser(email=email, kind=kind, label=label, password=password, is_verified=True)
                )
                missing.append(email)
                continue
            if existing.kind != kind or existing.label != label:
                raise SystemExit(
                    f"Existing account {email} has unexpected kind/label; refusing to overwrite"
                )
            from types import SimpleNamespace

            verified = await users.authenticate(SimpleNamespace(username=email, password=password))
            if verified is None:
                await users.update(existing, user_schemas.BaseUserUpdate(password=password))
        await db.commit()
    await engine.dispose()

    write_private(
        ACCOUNTS_PATH,
        "".join(f"{email} {demo_credentials[email]}\n" for email in NEW_ACCOUNTS),
    )
    if missing:
        print(f"Created {len(missing)} demo account(s). Credentials: {ACCOUNTS_PATH}")
    return credentials, demo_credentials


# ---------------------------------------------------------------------------
# API client
# ---------------------------------------------------------------------------

_MISSING = object()


class ApiError(RuntimeError):
    def __init__(self, who: str, method: str, path: str, status: int, detail: str) -> None:
        super().__init__(f"{who}: {method} {path} -> HTTP {status}: {detail}")
        self.status = status


class Api:
    def __init__(self, base: str, origin: str, email: str, password: str) -> None:
        self.email = email
        self.password = password
        self.client = httpx.Client(
            base_url=base.rstrip("/"),
            headers={"Origin": origin},
            timeout=60.0,
            follow_redirects=False,
        )

    def close(self) -> None:
        self.client.close()

    def _csrf(self) -> str:
        response = self.client.get("/v1/auth/csrf")
        if response.status_code != 200:
            raise ApiError(self.email, "GET", "/v1/auth/csrf", response.status_code, response.text[:300])
        return response.json()["token"]

    def request(
        self,
        method: str,
        path: str,
        body: Any = _MISSING,
        *,
        headers: dict[str, str] | None = None,
        allow: tuple[int, ...] = (),
    ) -> httpx.Response:
        extra = dict(headers or {})
        if method != "GET":
            extra["X-CSRF-Token"] = self._csrf()
        if body is not _MISSING:
            response = self.client.request(method, path, json=body, headers=extra)
        else:
            response = self.client.request(method, path, headers=extra)
        if response.status_code >= 400 and response.status_code not in allow:
            try:
                detail = response.json().get("detail") or response.text
            except ValueError:
                detail = response.text
            raise ApiError(self.email, method, path, response.status_code, str(detail)[:500])
        return response

    def json(self, method: str, path: str, body: Any = _MISSING, **kwargs: Any) -> Any:
        response = self.request(method, path, body, **kwargs)
        if response.status_code == 204 or not response.content:
            return None
        return response.json()

    def login(self) -> dict[str, Any]:
        profile = self.json("POST", "/v1/auth/login", {"email": self.email, "password": self.password})
        return profile


# ---------------------------------------------------------------------------
# Seeding steps
# ---------------------------------------------------------------------------


def ensure_role(manager: Api, manifest: Manifest, key: str, spec: dict[str, Any]) -> str:
    existing = manager.json("GET", "/v1/roles")
    for role in existing:
        if role["title"] == spec["title"]:
            manifest.data["roles"][key] = role["id"]
            manifest.save()
            return role["id"]
    requirements = [
        {**row, "locked": False, "required": bool(row["required"])}
        for row in spec["requirements"]
    ]
    role = manager.json(
        "POST",
        "/v1/roles",
        {"title": spec["title"], "requirements": requirements, "cutoff": spec["cutoff"]},
    )
    manifest.data["roles"][key] = role["id"]
    manifest.save()
    print(f"  role {spec['title']} -> {role['id'][:8]}…")
    return role["id"]


def wait_for_analysis(api: Api, batch_id: str, timeout: float = 180.0) -> dict[str, Any]:
    deadline = time.monotonic() + timeout
    while True:
        state = api.json("GET", f"/v1/collection/batches/{batch_id}")
        if state["status"] in ("complete", "partial") and state.get("analysis_id"):
            return state
        if state["status"] == "failed":
            raise RuntimeError(f"Collection batch {batch_id} failed for {api.email}")
        if time.monotonic() > deadline:
            raise RuntimeError(
                f"Collection batch {batch_id} for {api.email} did not finish within {timeout:.0f}s "
                f"(status={state['status']})"
            )
        time.sleep(0.75)


def wait_for_activity(api: Api, analysis_id: str, timeout: float = 45.0) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        activity = api.json("GET", f"/v1/analyses/{analysis_id}/activity")
        if activity["relevance"] not in ("queued", "running") and activity["brief"] not in ("queued", "running"):
            return
        time.sleep(0.5)


def ensure_analysis(
    api: Api, manifest: Manifest, key: str, spec: dict[str, Any]
) -> dict[str, Any]:
    analyses = manifest.data["analyses"]
    entry = analyses.get(key)
    if entry and entry.get("analysis_id"):
        try:
            details = api.json("GET", f"/v1/analyses/{entry['analysis_id']}")
            report = details["report"]
            if report["disposition"] == spec["disposition"] and set(report["skills"]) == set(spec["skills"]):
                return entry
        except ApiError as error:
            if error.status not in (404, 410):
                raise
        analyses.pop(key, None)
        manifest.save()

    if entry and entry.get("batch_id") and not entry.get("analysis_id"):
        # Resume an interrupted run that already created a batch.
        try:
            state = wait_for_analysis(api, entry["batch_id"])
            entry["analysis_id"] = str(state["analysis_id"])
            manifest.save()
        except (ApiError, RuntimeError) as error:
            if isinstance(error, ApiError) and error.status not in (404, 410):
                raise
            analyses.pop(key, None)
            manifest.save()
            entry = None
            state = None
        if entry and entry.get("analysis_id"):
            details = api.json("GET", f"/v1/analyses/{entry['analysis_id']}")
            report = details["report"]
            if report["disposition"] != spec["disposition"] or set(report["skills"]) != set(spec["skills"]):
                raise RuntimeError(
                    f"Resumed analysis {key} has unexpected result: "
                    f"{report['disposition']} {sorted(report['skills'])}"
                )
            wait_for_activity(api, entry["analysis_id"])
            return entry

    # Fallback discovery: an earlier run may have finished a batch before its
    # manifest entry was written.
    used = {row.get("analysis_id") for row in analyses.values() if row.get("analysis_id")}
    history = api.json("GET", "/v1/analyses")
    for row in history:
        if (
            row.get("analysis_id")
            and row["analysis_id"] not in used
            and row["status"] in ("complete", "partial")
            and row.get("disposition") == spec["disposition"]
            and set(row.get("skills") or []) == set(spec["skills"])
        ):
            details = api.json("GET", f"/v1/analyses/{row['analysis_id']}")
            entry = {
                "batch_id": details["batch_id"],
                "analysis_id": row["analysis_id"],
                "scope_id": details["scope_id"],
                "disposition": row["disposition"],
                "skills": sorted(row["skills"]),
            }
            analyses[key] = entry
            manifest.save()
            wait_for_activity(api, entry["analysis_id"])
            return entry

    scope = api.json(
        "POST",
        "/v1/collection/scopes",
        {
            "targets": spec["targets"],
            "days": spec["days"],
            "expires_days": 365,
            "inference_allowed": True,
        },
    )
    started = api.json(
        "POST",
        "/v1/collection/batches",
        {
            "scope_id": scope["scope_id"],
            "claims": spec["claims"],
            "skills": INFERENCE_SKILLS,
            "summary_disclosure": "brief-v1",
        },
        headers={"Idempotency-Key": str(uuid4())},
    )
    entry = {
        "batch_id": started["batch_id"],
        "analysis_id": None,
        "scope_id": scope["scope_id"],
    }
    analyses[key] = entry
    manifest.save()

    state = wait_for_analysis(api, started["batch_id"])
    entry["analysis_id"] = str(state["analysis_id"])
    manifest.save()
    details = api.json("GET", f"/v1/analyses/{entry['analysis_id']}")
    report = details["report"]
    if report["disposition"] != spec["disposition"]:
        raise RuntimeError(
            f"Analysis {key} disposition {report['disposition']} != expected {spec['disposition']}"
        )
    if set(report["skills"]) != set(spec["skills"]):
        raise RuntimeError(
            f"Analysis {key} skills {sorted(report['skills'])} != expected {sorted(spec['skills'])}"
        )
    entry["disposition"] = report["disposition"]
    entry["skills"] = sorted(report["skills"])
    manifest.save()
    wait_for_activity(api, entry["analysis_id"])
    print(f"  evidence {key}: {report['disposition']} {sorted(report['skills'])}")
    return entry


def ensure_application(
    candidate: Api, manager: Api, manifest: Manifest, app_key: str, role_id: str
) -> str:
    applications = manifest.data["applications"]
    mine = candidate.json("GET", "/v1/me/applications")
    active_ids = {row["application_id"] for row in mine}
    if applications.get(app_key) in active_ids:
        return applications[app_key]
    for row in mine:
        if row["id"] == role_id:
            applications[app_key] = row["application_id"]
            manifest.save()
            return row["application_id"]
    invitation = manager.json("POST", f"/v1/roles/{role_id}/invite", {})
    accepted = candidate.json("POST", "/v1/invitations/accept", {"code": invitation["code"]})
    applications[app_key] = accepted["application_id"]
    manifest.save()
    return accepted["application_id"]


def _b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def issue_card(
    candidate: Api,
    manifest: Manifest,
    app_key: str,
    *,
    analysis_id: str,
    application_id: str | None,
    skills: list[str],
    days: int,
    search_allowed: bool,
    cohort_allowed: bool,
    identity: dict[str, str],
) -> dict[str, Any]:
    cards = manifest.data["cards"]
    existing = cards.get(app_key)
    if existing:
        wallet = candidate.json("GET", "/v1/cards")
        if any(card["id"] == existing["card_id"] for card in wallet):
            return existing

    preview = candidate.json(
        "POST",
        "/v1/cards/preview",
        {
            "analysis_id": analysis_id,
            "application_id": application_id,
            "skills": sorted(set(skills)),
            "days": days,
            "search_allowed": search_allowed,
            "cohort_allowed": cohort_allowed,
        },
    )
    holder = jwk.JWK.generate(kty="EC", crv="P-256")
    private_jwk = json.loads(holder.export_private())
    public_jwk = {key: private_jwk[key] for key in ("kty", "crv", "x", "y")}
    issued = candidate.json(
        "POST",
        "/v1/cards",
        {
            "preview_id": preview["preview_id"],
            "digest": preview["digest"],
            "holder_public_jwk": public_jwk,
            "identity": identity,
        },
    )
    projection = issued["projection"]
    entry = {
        "card_id": issued["id"],
        "handle": issued["handle"],
        "token": issued["token"],
        "disclosures": issued["disclosures"],
        "holder_jwk": private_jwk,
        "analysis_id": analysis_id,
        "application_id": application_id,
        "preview_id": preview["preview_id"],
        "disposition": projection["status"],
        "shared_skills": [skill["skill"] for skill in projection["skills"]],
        "expires": issued["expires"],
    }
    cards[app_key] = entry
    manifest.save()
    return entry


def ensure_public_card(
    candidate: Api, manifest: Manifest, key: str, spec: dict[str, Any], analysis_id: str
) -> dict[str, Any]:
    cards = manifest.data["public_cards"]
    existing = cards.get(key)
    if existing:
        status = candidate.json("GET", f"/v1/public/status/{existing['handle']}")
        if status["state"] == "active":
            return existing
    entry = issue_card(
        candidate,
        manifest,
        f"public:{key}",
        analysis_id=analysis_id,
        application_id=None,
        skills=spec["skills"],
        days=spec["days"],
        search_allowed=False,
        cohort_allowed=False,
        identity={},
    )
    public = {
        "handle": entry["handle"],
        "card_id": entry["card_id"],
        "expires": entry["expires"],
    }
    cards[key] = public
    manifest.save()
    print(f"  public card {key}: /verify/{entry['handle']}")
    return public


def ensure_reveal(
    candidate: Api,
    manager: Api,
    manifest: Manifest,
    spec: dict[str, Any],
) -> dict[str, Any]:
    app_key = spec["app"]
    fields = list(spec["fields"])
    application_id = manifest.data["applications"][app_key]
    card = manifest.data["cards"][app_key]
    reveals = manifest.data["reveals"]

    status = manager.json("GET", f"/v1/applications/{application_id}/reveal-requests")
    request = status.get("request")
    if request and request["status"] == "approved":
        try:
            identity = manager.json("GET", f"/v1/applications/{application_id}/identity")
            reveals[app_key] = {
                "reveal_id": str(request["id"]),
                "status": "approved",
                "fields": identity["fields"],
                "purpose": spec["purpose"],
            }
            manifest.save()
            return reveals[app_key]
        except ApiError as error:
            if error.status not in (404, 410):
                raise
            # Approved disclosure expired; request again below.

    if request and request["status"] == "pending":
        existing_fields = set(request["fields"])
        if not set(fields) <= existing_fields:
            candidate.json("DELETE", f"/v1/reveal-requests/{request['id']}")
            request = None
    if not request:
        manager.json(
            "POST",
            f"/v1/applications/{application_id}/reveal-requests",
            {"fields": fields, "purpose": spec["purpose"]},
        )
        status = manager.json("GET", f"/v1/applications/{application_id}/reveal-requests")
        request = status["request"]
    reveal_id = str(request["id"])
    challenge = candidate.json(
        "POST", f"/v1/reveal-requests/{reveal_id}/challenge", {"fields": fields}
    )
    shown_fields = challenge["fields"]
    disclosures = [card["disclosures"][name] for name in shown_fields]
    hash_input = "~".join([card["token"], *disclosures, ""])
    sd_hash = _b64url(hashlib.sha256(hash_input.encode("ascii")).digest())
    kb_payload = {
        "aud": challenge["audience"],
        "nonce": challenge["nonce"],
        "iat": int(time.time()),
        "sd_hash": sd_hash,
    }
    kb = jws.JWS(payload=json.dumps(kb_payload).encode())
    holder = jwk.JWK(**card["holder_jwk"])
    kb.add_signature(
        holder, alg="ES256", protected=json.dumps({"alg": "ES256", "typ": "kb+jwt"})
    )
    presentation = f"{card['token']}~{'~'.join(disclosures)}~{kb.serialize(compact=True)}"
    candidate.json(
        "POST",
        f"/v1/reveal-requests/{reveal_id}/present",
        {"presentation": presentation, "nonce": challenge["nonce"]},
    )
    identity = manager.json("GET", f"/v1/applications/{application_id}/identity")
    if set(identity["fields"]) != set(shown_fields):
        raise RuntimeError(f"Revealed fields mismatch for {app_key}: {identity['fields']}")
    reveals[app_key] = {
        "reveal_id": reveal_id,
        "status": "approved",
        "fields": identity["fields"],
        "purpose": spec["purpose"],
    }
    manifest.save()
    print(f"  reveal {app_key}: {', '.join(sorted(identity['fields']))}")
    return reveals[app_key]


def ensure_decision(
    manager: Api, manifest: Manifest, spec: dict[str, Any]
) -> bool:
    app_key = spec["app"]
    application_id = manifest.data["applications"][app_key]
    detail = manager.json("GET", f"/v1/applications/{application_id}")
    target_stage = {
        "approve": "approved",
        "waitlist": "waitlisted",
        "reject": "rejected",
        "reopen": "submitted",
    }[spec["action"]]
    if detail["stage"] == target_stage:
        manifest.data["decisions"][app_key] = spec
        manifest.save()
        return False
    if spec["action"] not in detail["allowed_actions"]:
        raise RuntimeError(
            f"Action {spec['action']} unavailable for {app_key} in stage {detail['stage']}"
        )
    result = manager.json(
        "POST",
        f"/v1/applications/{application_id}/decisions",
        {"action": spec["action"], "reason": spec["reason"], "revision": detail["revision"]},
    )
    if result["stage"] != target_stage:
        raise RuntimeError(f"Decision on {app_key} produced {result['stage']}, expected {target_stage}")
    manifest.data["decisions"][app_key] = {**spec, "stage": result["stage"]}
    manifest.save()
    return True


def ensure_note(manager: Api, manifest: Manifest, spec: dict[str, Any]) -> bool:
    app_key = spec["app"]
    application_id = manifest.data["applications"][app_key]
    notes = manager.json("GET", f"/v1/applications/{application_id}/notes")
    if any(note["body"] == spec["body"] and note["mine"] for note in notes):
        return False
    manager.json("POST", f"/v1/applications/{application_id}/notes", {"body": spec["body"]})
    manifest.data["notes"].setdefault(app_key, [])
    if spec["body"] not in manifest.data["notes"][app_key]:
        manifest.data["notes"][app_key].append(spec["body"])
    manifest.save()
    return True


def ensure_feedback(manager: Api, manifest: Manifest, spec: dict[str, Any]) -> bool:
    app_key = spec["app"]
    application_id = manifest.data["applications"][app_key]
    events = manager.json("GET", f"/v1/applications/{application_id}/events")
    for event in events:
        body = event.get("body")
        if event["kind"] == "feedback" and isinstance(body, dict) and body.get("text") == spec["body"]:
            manifest.data["feedback"][app_key] = {"sent": True, "digest_skill_ids": sorted(set(spec["skills"]))}
            manifest.save()
            return False
    card = manifest.data["cards"][app_key]
    if not set(spec["skills"]) <= set(card["shared_skills"]):
        raise RuntimeError(
            f"Feedback skills for {app_key} are not in the shared card: "
            f"{sorted(spec['skills'])} vs {sorted(card['shared_skills'])}"
        )
    preview = manager.json(
        "POST",
        f"/v1/applications/{application_id}/feedback/preview",
        {"body": spec["body"], "skill_ids": sorted(set(spec["skills"]))},
    )
    result = manager.json(
        "POST",
        f"/v1/applications/{application_id}/feedback",
        {"preview_id": preview["preview_id"], "digest": preview["digest"]},
    )
    if not result.get("delivered"):
        raise RuntimeError(f"Feedback was not delivered for {app_key}")
    manifest.data["feedback"][app_key] = {"sent": True, "digest_skill_ids": sorted(set(spec["skills"]))}
    manifest.save()
    return True


def mark_one_inbox_read(candidate: Api, manifest: Manifest, role_title: str) -> bool:
    inbox = candidate.json("GET", "/v1/me/inbox")
    for item in inbox:
        if item["role"] == role_title and not item.get("read"):
            candidate.json("POST", f"/v1/inbox/{item['id']}/read", {})
            manifest.data["inbox_read"][role_title] = str(item["id"])
            manifest.save()
            return True
    return False


# ---------------------------------------------------------------------------
# Main orchestration
# ---------------------------------------------------------------------------


def build_sessions(
    base: str, origin: str, credentials: dict[str, str]
) -> tuple[dict[str, Api], dict[str, Api]]:
    managers = {
        key: Api(base, origin, email, credentials[email]) for key, (email, _) in MANAGERS.items()
    }
    candidates = {
        person.key: Api(base, origin, person.email, credentials[person.email]) for person in CANDIDATES
    }
    return managers, candidates


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--api", default=os.environ.get("FIELD_SEED_API", "http://127.0.0.1:8047"))
    parser.add_argument(
        "--origin",
        default=os.environ.get("FIELD_SEED_ORIGIN", "http://127.0.0.1:3000"),
        help="Origin header the API accepts (must match FIELD_ORIGIN)",
    )
    args = parser.parse_args()

    health = httpx.get(args.api.rstrip("/") + "/v1/health", timeout=10)
    health.raise_for_status()
    status = health.json()
    if not status.get("synthetic") or status.get("status") != "ok":
        raise SystemExit(
            "This seeder is for the fixture-mode demo stack only (health must report synthetic=true)"
        )

    credentials, demo_credentials = asyncio.run(ensure_accounts())
    manifest = Manifest(MANIFEST_PATH)
    managers, candidates = build_sessions(args.api, args.origin, credentials)
    people = {person.key: person for person in CANDIDATES}
    try:
        print("Signing in demo accounts…")
        for api in [*managers.values(), *candidates.values()]:
            api.login()

        print("Publishing roles…")
        role_ids = {
            key: ensure_role(managers[spec["manager"]], manifest, key, spec)
            for key, spec in ROLES.items()
        }

        print("Collecting and analysing evidence through the worker…")
        for key, spec in EVIDENCE.items():
            person = spec["candidate"]
            ensure_analysis(candidates[person], manifest, key, spec)

        print("Inviting candidates and accepting applications…")
        for app_key, spec in APPLICATIONS.items():
            ensure_application(
                candidates[spec["candidate"]],
                managers[ROLES[spec["role"]]["manager"]],
                manifest,
                app_key,
                role_ids[spec["role"]],
            )

        print("Previewing and issuing signed cards…")
        # Sensitive card/reveal endpoints require a session under ten minutes old.
        for api in [*managers.values(), *candidates.values()]:
            api.login()
        for app_key, spec in APPLICATIONS.items():
            if not spec.get("share", True):
                continue
            person = people[spec["candidate"]]
            analysis = manifest.data["analyses"][spec["evidence"]]
            card = issue_card(
                candidates[spec["candidate"]],
                manifest,
                app_key,
                analysis_id=analysis["analysis_id"],
                application_id=manifest.data["applications"][app_key],
                skills=spec["share"],
                days=spec.get("days", 90),
                search_allowed=bool(spec.get("search", False)),
                cohort_allowed=bool(spec.get("cohort", False)),
                identity={"name": person.name, "college": person.college},
            )
            print(f"  card {app_key}: {card['disposition']} {card['shared_skills']}")

        print("Issuing public blind cards…")
        for key, spec in PUBLIC_CARDS.items():
            analysis = manifest.data["analyses"][spec["evidence"]]
            ensure_public_card(candidates[spec["candidate"]], manifest, key, spec, analysis["analysis_id"])

        print("Approving identity disclosures…")
        for api in [*managers.values(), *candidates.values()]:
            api.login()
        for spec in REVEALS:
            ensure_reveal(candidates[APPLICATIONS[spec["app"]]["candidate"]], managers[ROLES[APPLICATIONS[spec["app"]]["role"]]["manager"]], manifest, spec)

        print("Recording manager decisions, notes and feedback…")
        for spec in DECISIONS:
            manager = managers[ROLES[APPLICATIONS[spec["app"]]["role"]]["manager"]]
            if ensure_decision(manager, manifest, spec):
                print(f"  decision {spec['app']}: {spec['action']}")
        for spec in NOTES:
            manager = managers[ROLES[APPLICATIONS[spec["app"]]["role"]]["manager"]]
            ensure_note(manager, manifest, spec)
        for spec in FEEDBACK:
            manager = managers[ROLES[APPLICATIONS[spec["app"]]["role"]]["manager"]]
            if ensure_feedback(manager, manifest, spec):
                print(f"  feedback {spec['app']}")

        mark_one_inbox_read(candidates["ananya"], manifest, "Senior Backend Engineer, Payments")

        print("\nVerification summary")
        verify(args, managers, candidates, manifest)
        return 0
    finally:
        for api in [*managers.values(), *candidates.values()]:
            api.close()


def verify(
    args: argparse.Namespace,
    managers: dict[str, Api],
    candidates: dict[str, Api],
    manifest: Manifest,
) -> None:
    reviewer_email = "reviewer@fieldmark.example"
    credentials = read_credentials(ACCESS_PATH)
    reviewer = Api(args.api, args.origin, reviewer_email, credentials[reviewer_email])
    reviewer.login()
    try:
        reviews = reviewer.json("GET", "/v1/reviews")
        print(f"Reviewer queue: {len(reviews)} open review(s)")
    finally:
        reviewer.close()

    for key, role_id in manifest.data["roles"].items():
        manager = managers[ROLES[key]["manager"]]
        roster = manager.json("GET", f"/v1/roles/{role_id}/applications")
        analytics = manager.json("GET", f"/v1/roles/{role_id}/analytics")
        print(f"Role {ROLES[key]['title']}: {len(roster)} shared application(s), analytics={analytics['state']}")

    payments_id = manifest.data["roles"]["summit_payments"]
    answer = managers["manager"].json(
        "POST", f"/v1/roles/{payments_id}/assistant", {"question": "List all candidates.", "assist": False}
    )
    print(f"Assistant on payments ('List all candidates.'): state={answer['state']}, rows={len(answer.get('rows', []))}")

    for spec in REVEALS:
        app_key = spec["app"]
        role_key = APPLICATIONS[app_key]["role"]
        manager = managers[ROLES[role_key]["manager"]]
        application_id = manifest.data["applications"][app_key]
        identity = manager.json("GET", f"/v1/applications/{application_id}/identity")
        print(f"Identity {app_key}: {identity['fields']}")

    for person in CANDIDATES:
        api = candidates[person.key]
        wallet = api.json("GET", "/v1/cards")
        inbox = api.json("GET", "/v1/me/inbox")
        inbox_read = sum(1 for item in inbox if item.get("read"))
        print(f"Candidate {person.name}: {len(wallet)} active card(s), {len(inbox)} feedback message(s), {inbox_read} read")

    for key, card in manifest.data["public_cards"].items():
        print(f"Public card {key}: {args.origin}/verify/{card['handle']}")


if __name__ == "__main__":
    raise SystemExit(main())
