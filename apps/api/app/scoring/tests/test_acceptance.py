"""Acceptance vectors from docs/contracts/acceptance.json plus gate vectors
from docs/03-scoring.md and docs/05b-assistant.md. Stdlib unittest only;
run with `python3 -m unittest discover -s tests -v` from the scoring dir
(or `python3 -m pytest` from apps/api).
"""

from __future__ import annotations

import itertools
import json
import pathlib
import sys
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[2]))

from scoring import (
    CANONICAL_SKILLS,
    ScoringError,
    assess,
    distribute,
    extract,
    parse_jd,
    plan,
    priorities_from_importance,
    priority_request,
    sanitized_cues,
    search,
    validate_priority_response,
)

ROOT = pathlib.Path(__file__).resolve().parents[5]
CONTRACT_PATH = ROOT / "docs" / "contracts" / "acceptance.json"

ROLE = [
    {"skill": "debugging", "weight": 40, "target": 3, "required": True},
    {"skill": "automated_testing", "weight": 35, "target": 2, "required": False},
    {"skill": "release_engineering", "weight": 25, "target": 2, "required": True},
]

SKILL_ORDER = {req["skill"]: i for i, req in enumerate(ROLE)}


def skills_of(levels):
    return {
        req["skill"]: {
            "level": level,
            "evidence_ids": [f"e-{req['skill']}-{k}" for k in range(level or 0)],
            "independent_count": 1 if level and level >= 2 else 0,
            "reason": "fixture",
        }
        for req, level in zip(ROLE, levels)
    }


class TestAcceptanceContract(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not CONTRACT_PATH.exists():
            raise unittest.SkipTest("docs/contracts/acceptance.json not found")
        cls.contract = json.loads(CONTRACT_PATH.read_text())

    def test_role_fixture_matches_contract(self):
        role = self.contract["role"]
        self.assertEqual(role, ROLE)

    def test_scoring_vectors(self):
        for vector in self.contract["scoring"]:
            with self.subTest(vector=vector):
                result = assess(skills_of(vector["levels"]), ROLE)
                self.assertEqual(result["coverage"], vector["coverage"])
                self.assertEqual(result["points_low"], vector["low"])
                self.assertEqual(result["points_high"], vector["high"])
                self.assertEqual(result["score"], vector["score"])

    def test_weights_vectors(self):
        self.assertEqual(distribute([5, 3, 1], [None, None, None]), [55, 33, 12])
        self.assertEqual(distribute([5, 3, 1], [40, None, None]), [40, 45, 15])
        with self.assertRaises(ScoringError) as ctx:
            distribute([5, 3, 1], [99, None, None])
        self.assertEqual(ctx.exception.code, "invalid_weights")

    def test_doc_worked_example(self):
        result = assess(skills_of([3, 1, None]), ROLE)
        self.assertEqual(result["coverage"], 75.0)
        self.assertEqual(result["points_low"], 57.5)
        self.assertEqual(result["points_high"], 82.5)
        self.assertIsNone(result["score"])
        self.assertEqual(result["cutoff_state"], "unconfigured")

    def test_weights_acceptance_expected_values(self):
        for vector in self.contract["weights"]:
            priorities, locked, expected = (
                vector["priorities"],
                vector["locked"],
                vector["expected"],
            )
            if expected == "invalid":
                with self.assertRaises(ScoringError):
                    distribute(priorities, locked)
            else:
                self.assertEqual(distribute(priorities, locked), expected)


class TestScoringInvariants(unittest.TestCase):
    def test_216_level_combinations(self):
        levels = [None, 0, 1, 2, 3, 4]
        for combo in itertools.product(levels, repeat=3):
            with self.subTest(combo=combo):
                result = assess(skills_of(list(combo)), ROLE)
                known = [(w, lvl, tgt) for (w, lvl, tgt) in
                         ((40, combo[0], 3), (35, combo[1], 2), (25, combo[2], 2))
                         if lvl is not None]
                expected_coverage = sum(w for w, _, _ in known)
                expected_low = round(
                    sum(w * min(lvl / tgt, 1.0) for w, lvl, tgt in known), 1
                )
                self.assertEqual(result["coverage"], float(expected_coverage))
                self.assertEqual(result["points_low"], expected_low)
                self.assertEqual(
                    result["points_high"], round(expected_low + 100 - expected_coverage, 1)
                )
                if expected_coverage == 100:
                    self.assertEqual(result["score"], expected_low)
                    self.assertEqual(result["points_low"], result["points_high"])
                else:
                    self.assertIsNone(result["score"])
                # cutoff states
                full = assess(skills_of(list(combo)), ROLE, cutoff=60)
                if expected_coverage < 100:
                    self.assertEqual(full["cutoff_state"], "incomplete")
                elif full["score"] >= 60:
                    self.assertEqual(full["cutoff_state"], "meets")
                else:
                    self.assertEqual(full["cutoff_state"], "below")
                # rows never mutate requirements
                for row in result["rows"]:
                    self.assertIn(row["skill"], CANONICAL_SKILLS)

    def test_duplicate_evidence_cannot_change_score(self):
        base = skills_of([3, 1, 2])
        duplicated = skills_of([3, 1, 2])
        for info in duplicated.values():
            info["evidence_ids"] = info["evidence_ids"] * 5
        self.assertEqual(assess(base, ROLE), assess(duplicated, ROLE))

    def test_redaction_only_reduces_coverage(self):
        full = assess(skills_of([3, 1, 2]), ROLE)
        withheld = skills_of([3, None, None])
        partial = assess(withheld, ROLE)
        self.assertEqual(partial["coverage"], 40.0)
        self.assertEqual(partial["points_low"], 40.0)
        self.assertEqual(partial["points_high"], 100.0)
        self.assertLessEqual(partial["points_low"], full["points_low"])
        self.assertGreaterEqual(partial["points_high"], full["points_high"])

    def test_replay_is_identical(self):
        self.assertEqual(assess(skills_of([3, 1, 2]), ROLE), assess(skills_of([3, 1, 2]), ROLE))

    def test_strength_rules(self):
        levels = [3, 2, 4]
        info = skills_of(levels)
        info["release_engineering"]["independent_count"] = 0
        info["automated_testing"]["independent_count"] = 9
        result = assess(info, ROLE)
        self.assertEqual(result["strength"], {"skill": "release_engineering", "level": 4, "independent_count": 0})
        self.assertIsNone(assess(skills_of([None, 1, 1]), ROLE)["strength"])
        self.assertIsNone(assess(skills_of([None, None, None]), ROLE)["strength"])

    def test_level_zero_is_known_not_unknown(self):
        result = assess(skills_of([0, 0, 0]), ROLE)
        self.assertEqual(result["coverage"], 100.0)
        self.assertEqual(result["points_low"], 0.0)
        self.assertEqual(result["score"], 0.0)
        for row in result["rows"]:
            self.assertEqual(row["points"], 0.0)

    def test_conflict_blocks_full_score(self):
        info = skills_of([3, 1, 2])
        info["debugging"]["conflict"] = True
        result = assess(info, ROLE)
        self.assertIsNone(result["score"])
        self.assertEqual(result["cutoff_state"], "unconfigured")
        gated = assess(info, ROLE, cutoff=60)
        self.assertIsNone(gated["score"])
        self.assertEqual(gated["cutoff_state"], "incomplete")

    def test_validation_errors(self):
        with self.assertRaises(ScoringError):
            assess(skills_of([3, 1, 2]), [])  # empty requirements
        bad = [dict(req, weight=39) for req in ROLE]  # sums to 99
        with self.assertRaises(ScoringError):
            assess(skills_of([3, 1, 2]), bad)
        dup = [dict(ROLE[0]), dict(ROLE[0]), dict(ROLE[1])]
        with self.assertRaises(ScoringError):
            assess(skills_of([3, 1, 2]), dup)
        with self.assertRaises(ScoringError):
            assess({"debugging": {"level": 5, "evidence_ids": [], "independent_count": 0, "reason": "x"}}, ROLE)
        with self.assertRaises(ScoringError):
            assess({"not_a_skill": {"level": 1, "evidence_ids": [], "independent_count": 0, "reason": "x"}}, ROLE)
        with self.assertRaises(ScoringError):
            assess(skills_of([3, 1, 2]), ROLE, cutoff="high")

    def test_output_keys_exact(self):
        result = assess(skills_of([3, 1, None]), ROLE)
        self.assertEqual(
            set(result),
            {"rows", "coverage", "points_low", "points_high", "score", "cutoff_state", "strength"},
        )
        for row in result["rows"]:
            self.assertEqual(
                set(row), {"skill", "level", "target", "weight", "required", "points"}
            )


class TestExtract(unittest.TestCase):
    JD = (
        "Required: debugging skills, must write SQL queries.\n"
        "Preferred: familiarity with CI/CD pipelines.\n"
        "Experience with machine learning.\n"
        "No need for caching."
    )

    def test_basic_extraction(self):
        rows = extract(self.JD)
        by = {row["skill"]: row for row in rows}
        self.assertEqual(
            set(by), {"debugging", "sql", "release_engineering", "ml_experimentation"}
        )
        self.assertEqual(by["debugging"]["required"], True)
        self.assertIsNone(by["debugging"]["target"])
        self.assertEqual(by["sql"]["required"], True)
        self.assertEqual(by["sql"]["target"], 2)  # "write" -> deliver
        self.assertEqual(by["release_engineering"]["required"], False)
        self.assertEqual(by["release_engineering"]["target"], 1)  # familiarity -> assist
        self.assertEqual(by["ml_experimentation"]["required"], False)
        self.assertEqual(by["ml_experimentation"]["target"], None)
        self.assertEqual(sum(row["weight"] for row in rows), 100)
        self.assertTrue(all(row["locked"] is False for row in rows))
        self.assertTrue(all(row["weight"] > 0 for row in rows))
        for row in rows:
            self.assertEqual(set(row), {"skill", "target", "weight", "required", "locked"})
        # canonical order
        self.assertEqual(
            [row["skill"] for row in rows],
            sorted([row["skill"] for row in rows], key=CANONICAL_SKILLS.index),
        )
        # exact draft weights from priorities 5,5,1,3 (canonical order)
        self.assertEqual(
            {row["skill"]: row["weight"] for row in rows},
            {"debugging": 35, "sql": 35, "ml_experimentation": 8, "release_engineering": 22},
        )

    def test_negation_excludes(self):
        rows = extract("Looking for a backend engineer. Not looking for SQL expertise.")
        skills = {row["skill"] for row in rows}
        self.assertIn("backend_delivery", skills)
        self.assertNotIn("sql", skills)

    def test_deduplication_merges(self):
        rows = extract("Required: debugging. Preferred: debugging in production.")
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["skill"], "debugging")
        self.assertEqual(rows[0]["required"], True)

    def test_empty_jd(self):
        self.assertEqual(extract(""), [])
        self.assertEqual(extract("  \n "), [])

    def test_pii_in_jd_is_never_emitted(self):
        jd = "Contact hr@acme-corp.com or call +1 555 010 0203. Required: debugging."
        rows = extract(jd)
        blob = json.dumps(rows)
        self.assertNotIn("acme", blob)
        self.assertNotIn("555", blob)
        self.assertEqual([row["skill"] for row in rows], ["debugging"])

    def test_hindi_cues(self):
        rows = extract("डिबगिंग आवश्यक है।")
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["skill"], "debugging")
        self.assertEqual(rows[0]["required"], True)

    def test_ambiguous_language_tags_unresolved(self):
        parsed = parse_jd("Experience with Go and Rust. Required: debugging.")
        terms = {u["term"] for u in parsed["unresolved"]}
        self.assertEqual(terms, {"go", "rust"})
        self.assertEqual([row["skill"] for row in parsed["requirements"]], ["debugging"])

    def test_invalid_jd(self):
        for bad in (None, 42, "x" * 100_001, "bad\x00text"):
            with self.assertRaises(ScoringError) as ctx:
                extract(bad)
            self.assertEqual(ctx.exception.code, "invalid_jd")

    def test_weights_always_sum_to_100(self):
        jds = [
            "Required: debugging, SQL, algorithms, collaboration, release engineering, caching.",
            "Preferred: testing. Must have backend experience. Occasionally SQL.",
            "Lead testing efforts. Own the release pipeline. Assist with caching.",
        ]
        for jd in jds:
            rows = extract(jd)
            if rows:
                self.assertEqual(sum(r["weight"] for r in rows), 100, jd)

    def test_offsets_address_exact_input(self):
        jd = "Required: debugging skills."
        parsed = parse_jd(jd)
        clause = parsed["clauses"][0]
        self.assertEqual(jd[clause["clause_start"] : clause["clause_end"]], "Required: debugging skills")


class TestRoleFamilyAliases(unittest.TestCase):
    CASES = {
        "frontend": (
            "Frontend Engineer with React, TypeScript and CSS. You will debug browser "
            "issues, run accessibility testing, maintain our design system, and deploy "
            "with Vercel.",
            {"backend_delivery", "debugging", "automated_testing", "reproducibility", "release_engineering"},
        ),
        "mobile": (
            "Build Android and iOS apps with Kotlin and Swift. Add mobile testing with "
            "Appium and crash reporting, then manage app store releases.",
            {"backend_delivery", "automated_testing", "debugging", "release_engineering"},
        ),
        "data": (
            "Design data pipelines with Kafka and Airflow, model warehouses in Snowflake "
            "and dbt, and ensure data quality and data lineage.",
            {"backend_delivery", "sql", "debugging", "reproducibility"},
        ),
        "qa": (
            "QA Engineer responsible for manual testing, regression testing, test "
            "automation frameworks, bug triage and release validation with Cypress and JMeter.",
            {"automated_testing", "debugging", "release_engineering"},
        ),
        "security": (
            "Security Engineer to perform penetration testing, threat detection, secure "
            "coding and risk assessments. Maintain compliance with SOC 2 and manage "
            "vulnerability remediation.",
            {"automated_testing", "debugging", "backend_delivery", "reproducibility", "release_engineering"},
        ),
        "embedded": (
            "Embedded engineer to develop firmware with C++ and RTOS, debug hardware "
            "bring-up, run hardware-in-the-loop testing and manage bill of materials.",
            {"backend_delivery", "debugging", "automated_testing", "reproducibility"},
        ),
        "full_stack": (
            "Full-stack engineer with Java, Spring Boot, GraphQL, PostgreSQL, Redis, "
            "Docker, Kubernetes, CI/CD and agile teamwork.",
            {"backend_delivery", "sql", "caching", "release_engineering", "collaboration"},
        ),
        "systems": (
            "Systems Engineer to design, deploy, maintain, and optimize reliable IT "
            "infrastructure and cloud environments while collaborating with developers. "
            "Monitor systems, troubleshoot incidents, automate backups and maintain runbooks.",
            {"debugging", "reproducibility", "collaboration", "release_engineering"},
        ),
    }

    def test_role_families_map_onto_canonical_skills(self):
        for family, (jd, expected) in self.CASES.items():
            with self.subTest(family=family):
                rows = extract(jd)
                skills = {row["skill"] for row in rows}
                self.assertTrue(
                    expected <= skills,
                    f"{family}: missing {sorted(expected - skills)} in {sorted(skills)}",
                )
                self.assertTrue(skills <= set(CANONICAL_SKILLS))
                self.assertEqual(sum(row["weight"] for row in rows), 100)

    def test_every_alias_targets_a_canonical_skill(self):
        from scoring.taxonomy import ALIASES

        self.assertTrue(set(ALIASES.values()) <= set(CANONICAL_SKILLS))


class TestWeights(unittest.TestCase):
    def test_no_locks(self):
        self.assertEqual(distribute([5, 3, 1], [None, None, None]), [55, 33, 12])

    def test_partial_locks_preserved(self):
        self.assertEqual(distribute([5, 3, 1], [40, None, None]), [40, 45, 15])
        self.assertEqual(distribute([5, 3, 1], [None, 30, None]), [58, 30, 12])

    def test_all_locked_exact(self):
        self.assertEqual(distribute([5, 3, 1], [40, 35, 25]), [40, 35, 25])
        with self.assertRaises(ScoringError):
            distribute([5, 3, 1], [40, 35, 20])

    def test_impossible_locks(self):
        for locked in ([99, None, None], [101, None, None], [0, None, None], [50, 50, 1]):
            with self.assertRaises(ScoringError):
                distribute([5, 3, 1], locked)

    def test_single_skill(self):
        self.assertEqual(distribute([5], [None]), [100])
        self.assertEqual(distribute([3], [100]), [100])


def flat_row(alias, levels, cutoff=None, extra=None):
    assessment = assess(skills_of(levels), ROLE, cutoff=cutoff)
    row = {"alias": alias, **assessment}
    if extra:
        row.update(extra)
    return row


class TestPlanGrammar(unittest.TestCase):
    def test_demonstrated_skill_filter(self):
        result = plan("show candidates with demonstrated debugging and testing", ROLE)
        self.assertEqual(result["state"], "ready")
        p = result["plan"]
        self.assertEqual(p["intent"], "list")
        self.assertEqual(p["join"], "all")
        self.assertEqual(
            {(s["skill"], s["status"]) for s in p["skills"]},
            {("debugging", "demonstrated"), ("automated_testing", "demonstrated")},
        )

    def test_sort_by_skill_depth(self):
        result = plan("show candidates with demonstrated debugging, sort by testing depth", ROLE)
        self.assertEqual(result["state"], "ready")
        self.assertEqual(
            {(s["skill"], s["status"]) for s in result["plan"]["skills"]},
            {("debugging", "demonstrated"), ("automated_testing", "any")},
        )
        self.assertEqual(result["plan"]["sort"], {"skill": "automated_testing"})
        self.assertEqual(result["plan"]["direction"], "desc")

    def test_sort_by_coverage_ascending(self):
        result = plan("sort by coverage ascending", ROLE)
        self.assertEqual(result["plan"]["sort"], "coverage")
        self.assertEqual(result["plan"]["direction"], "asc")

    def test_coverage_and_cutoff(self):
        result = plan("coverage above 60 and meets cutoff", ROLE)
        self.assertEqual(result["plan"]["min_coverage"], 60)
        self.assertEqual(result["plan"]["cutoff_state"], "meets")
        result = plan("below cutoff", ROLE)
        self.assertEqual(result["plan"]["cutoff_state"], "below")

    def test_level_minimum(self):
        result = plan("level 2+ testing", ROLE)
        pred = result["plan"]["skills"][0]
        self.assertEqual(pred["skill"], "automated_testing")
        self.assertEqual(pred["min_level"], 2)
        self.assertEqual(pred["status"], "demonstrated")

    def test_join_any(self):
        result = plan("candidates with debugging or release engineering", ROLE)
        self.assertEqual(result["plan"]["join"], "any")

    def test_compare_requires_selection(self):
        self.assertEqual(plan("compare", ROLE)["state"], "clarify")
        ready = plan("compare", ROLE, selected_aliases=["a1", "a2"])
        self.assertEqual(ready["state"], "ready")
        self.assertEqual(ready["plan"]["intent"], "compare")
        self.assertEqual(ready["plan"]["aliases"], ["a1", "a2"])
        self.assertEqual(plan("compare", ROLE, selected_aliases=["a1"])["state"], "clarify")

    def test_explain_requires_one_row_and_skill(self):
        self.assertEqual(plan("why is testing incomplete", ROLE)["state"], "clarify")
        ready = plan("why is testing incomplete", ROLE, selected_aliases=["a3"])
        self.assertEqual(ready["state"], "ready")
        self.assertEqual(ready["plan"]["intent"], "explain")
        self.assertEqual(ready["plan"]["aliases"], ["a3"])
        self.assertEqual(
            [(s["skill"], s["status"]) for s in ready["plan"]["skills"]],
            [("automated_testing", "unknown")],
        )

    def test_summarize_count(self):
        result = plan("how many have confirmed release evidence?", ROLE)
        self.assertEqual(result["state"], "ready")
        self.assertEqual(result["plan"]["intent"], "summarize")
        self.assertEqual(
            [(s["skill"], s["status"]) for s in result["plan"]["skills"]],
            [("release_engineering", "demonstrated")],
        )

    def test_unknown_skill_clarifies(self):
        result = plan("show candidates with caching", ROLE)
        self.assertEqual(result["state"], "clarify")
        self.assertEqual(result["unresolved_cues"], ["caching"])
        self.assertEqual(result["explanation_key"], "clarify_unknown_skill")

    def test_best_clarifies(self):
        result = plan("who is the best engineer?", ROLE)
        self.assertEqual(result["state"], "clarify")
        self.assertEqual(result["explanation_key"], "clarify_criterion")

    def test_refusals(self):
        self.assertEqual(plan("filter by college", ROLE)["explanation_key"], "refused_disallowed_filter")
        self.assertEqual(plan("sort by github stars", ROLE)["explanation_key"], "refused_disallowed_filter")
        self.assertEqual(plan("hire the top 3", ROLE)["explanation_key"], "refused_hiring_decision")
        self.assertEqual(plan("email me at a@b.com", ROLE)["explanation_key"], "refused_pii")
        self.assertEqual(plan("", ROLE)["explanation_key"], "invalid_question")
        self.assertEqual(plan("x" * 1001, ROLE)["explanation_key"], "invalid_question")
        self.assertEqual(plan("bad\x07input", ROLE)["explanation_key"], "invalid_question")
        self.assertEqual(plan(None, ROLE)["explanation_key"], "invalid_question")

    def test_no_user_text_in_plan(self):
        result = plan("show me candidates with demonstrated debugging", ROLE)
        blob = json.dumps(result)
        self.assertNotIn("show", blob)
        self.assertNotIn("candidates", blob)
        self.assertNotIn("me", blob)

    def test_unknown_sort_clarifies(self):
        result = plan("sort by charisma", ROLE)
        self.assertEqual(result["state"], "clarify")
        self.assertEqual(result["explanation_key"], "clarify_operation")

    def test_invalid_requirements_rejected(self):
        with self.assertRaises(ScoringError):
            plan("show candidates with debugging", [{"skill": "not_a_skill"}])


class TestSearchGrammar(unittest.TestCase):
    def setUp(self):
        self.rows = [
            flat_row("a1", [3, 1, None]),   # 57.5 / 75, incomplete
            flat_row("a2", [3, 1, 2]),      # 82.5 / 100
            flat_row("a3", [None, None, None]),  # 0 / 0
            flat_row("a4", [2, 2, 2]),      # 86.7 / 100
        ]
        self.rows_cutoff = [
            flat_row("a1", [3, 1, None], cutoff=60),   # incomplete
            flat_row("a2", [3, 1, 2], cutoff=60),      # meets
            flat_row("a4", [2, 2, 2], cutoff=60),      # meets
        ]

    def test_default_order_points_then_coverage_then_alias(self):
        result = search(self.rows, {"intent": "list", "skills": [], "join": "all", "min_coverage": None, "cutoff_state": "any", "sort": None, "direction": "desc"})
        self.assertEqual([r["alias"] for r in result], ["a4", "a2", "a1", "a3"])

    def test_demonstrated_skill_filter(self):
        p = plan("show candidates with demonstrated debugging", ROLE)["plan"]
        result = search(self.rows, p)
        self.assertEqual([r["alias"] for r in result], ["a4", "a2", "a1"])

    def test_join_any(self):
        p = plan("candidates with debugging or release engineering", ROLE)["plan"]
        result = search(self.rows, p)
        self.assertEqual([r["alias"] for r in result], ["a4", "a2", "a1"])

    def test_min_coverage(self):
        p = plan("coverage above 80", ROLE)["plan"]
        result = search(self.rows, p)
        self.assertEqual([r["alias"] for r in result], ["a4", "a2"])

    def test_cutoff_states(self):
        p = plan("meets cutoff", ROLE)["plan"]
        result = search(self.rows_cutoff, p)
        self.assertEqual([r["alias"] for r in result], ["a4", "a2"])
        p = plan("below cutoff", ROLE)["plan"]
        rows = [flat_row("a2", [3, 1, 2], cutoff=90), flat_row("a4", [2, 2, 2], cutoff=90)]
        self.assertEqual([r["alias"] for r in search(rows, p)], ["a4", "a2"])

    def test_skill_sort_unknowns_last(self):
        p = plan("sort by testing depth", ROLE)["plan"]
        result = search(self.rows, p)
        self.assertEqual([r["alias"] for r in result], ["a4", "a2", "a1", "a3"])
        p = plan("sort by testing depth ascending", ROLE)["plan"]
        result = search(self.rows, p)
        self.assertEqual([r["alias"] for r in result], ["a2", "a1", "a4", "a3"])

    def test_level_minimum(self):
        p = plan("level 2+ testing", ROLE)["plan"]
        result = search(self.rows, p)
        self.assertEqual([r["alias"] for r in result], ["a4"])

    def test_coverage_sort(self):
        p = plan("sort by coverage ascending", ROLE)["plan"]
        result = search(self.rows, p)
        self.assertEqual([r["alias"] for r in result], ["a3", "a1", "a4", "a2"])

    def test_stable_alias_tiebreak(self):
        rows = [
            flat_row("z9", [3, 1, 2], extra={"coverage": 50.0, "points_low": 50.0, "points_high": 50.0, "score": None, "cutoff_state": "incomplete"}),
            flat_row("a1", [3, 1, 2], extra={"coverage": 50.0, "points_low": 50.0, "points_high": 50.0, "score": None, "cutoff_state": "incomplete"}),
        ]
        result = search(rows, {"intent": "list", "skills": [], "join": "all", "min_coverage": None, "cutoff_state": "any", "sort": None, "direction": "desc"})
        self.assertEqual([r["alias"] for r in result], ["a1", "z9"])

    def test_input_not_mutated(self):
        before = [dict(row) for row in self.rows]
        p = plan("show candidates with demonstrated debugging", ROLE)["plan"]
        search(self.rows, p)
        self.assertEqual(self.rows, before)

    def test_returns_copies(self):
        p = plan("show candidates with demonstrated debugging", ROLE)["plan"]
        result = search(self.rows, p)
        self.assertEqual([r["alias"] for r in result], ["a4", "a2", "a1"])
        self.assertIsNot(result[0], self.rows[3])
        self.assertIsNot(result[0]["rows"], self.rows[3]["rows"])

    def test_invalid_plan_rejected(self):
        base = {"intent": "list", "skills": [], "join": "all", "min_coverage": None, "cutoff_state": "any", "sort": None, "direction": "desc"}
        with self.assertRaises(ScoringError):
            search(self.rows, {**base, "extra": 1})
        with self.assertRaises(ScoringError):
            search(self.rows, {**base, "intent": "mutate"})
        with self.assertRaises(ScoringError):
            search(self.rows, {**base, "skills": [{"skill": "sql", "min_level": 9, "status": "demonstrated"}]})
        with self.assertRaises(ScoringError):
            search(self.rows, {**base, "sort": {"skill": "not_a_skill"}})

    def test_invalid_rows_rejected(self):
        p = {"intent": "list", "skills": [], "join": "all", "min_coverage": None, "cutoff_state": "any", "sort": None, "direction": "desc"}
        with self.assertRaises(ScoringError):
            search([{"alias": "x"}], p)
        with self.assertRaises(ScoringError):
            search("nope", p)


class TestImportanceAdapter(unittest.TestCase):
    JD = (
        "Required: debugging skills, must write SQL queries.\n"
        "Preferred: familiarity with CI/CD pipelines.\n"
        "Experience with machine learning.\n"
        "No need for caching."
    )

    def test_sanitized_cues_are_enums_only(self):
        result = sanitized_cues(self.JD)
        self.assertEqual(result["item_count"], 4)
        blob = json.dumps(result)
        self.assertNotIn("acme", blob)
        self.assertNotIn("Required", blob)
        for item in result["items"]:
            self.assertEqual(
                set(item), {"skill", "necessity", "frequency", "proficiency"}
            )
            self.assertIn(item["skill"], CANONICAL_SKILLS)
            self.assertIn(item["necessity"], {"required", "preferred", "unspecified"})
            self.assertIn(item["frequency"], {"primary", "recurring", "occasional", "unspecified"})
            self.assertIn(item["proficiency"], {"assist", "deliver", "own", "lead", "unspecified"})

    def test_negated_excluded_from_items(self):
        items = sanitized_cues("Required: SQL. No need for caching.")["items"]
        self.assertEqual([i["skill"] for i in items], ["sql"])

    def test_priorities_from_importance(self):
        items = sanitized_cues(self.JD)["items"]
        self.assertEqual(priorities_from_importance(items), [5, 5, 1, 3])

    def test_priority_request_shape(self):
        items = sanitized_cues(self.JD)["items"]
        payload = priority_request(items, locale="en")
        self.assertEqual(
            set(payload), {"purpose", "version", "locale", "item_count", "items"}
        )
        self.assertEqual(payload["purpose"], "jd_priority")
        self.assertEqual(payload["version"], "scoring-v1")
        self.assertEqual(payload["item_count"], 4)
        self.assertNotIn("text", json.dumps(payload))

    def test_validate_priority_response(self):
        payload = {
            "purpose": "jd_priority",
            "version": "scoring-v1",
            "items": [
                {"index": 0, "importance": "core"},
                {"index": 1, "importance": "important"},
                {"index": 2, "importance": "supporting"},
                {"index": 3, "importance": "unclear"},
            ],
        }
        self.assertEqual(validate_priority_response(payload, 4), [5, 3, 1, None])

    def test_validate_priority_response_rejections(self):
        good = {
            "purpose": "jd_priority",
            "version": "scoring-v1",
            "items": [{"index": 0, "importance": "core"}, {"index": 1, "importance": "core"}],
        }
        with self.assertRaises(ScoringError):
            validate_priority_response(good, 3)  # count mismatch
        with self.assertRaises(ScoringError):
            validate_priority_response({**good, "weights": [50, 50]}, 2)
        with self.assertRaises(ScoringError):
            validate_priority_response(
                {"purpose": "jd_priority", "version": "v", "items": [{"index": 1, "importance": "core"}, {"index": 0, "importance": "core"}]},
                2,
            )
        with self.assertRaises(ScoringError):
            validate_priority_response(
                {"purpose": "jd_priority", "version": "v", "items": [{"index": 0, "importance": "extreme"}]},
                1,
            )


if __name__ == "__main__":
    unittest.main()
