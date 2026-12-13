"""Validation: evidence analysis and graph engine (docs/02-analysis.md).

Pure Python, no database or network access. The public entry point is
``analyze(observations, claims=None)`` which accepts Module 01 observation
envelopes (docs/01-collection.md) and optional candidate-confirmed atomic
claims, and returns disposition, skills, findings, claims, work units, a
graph projection, GitHub reach and review cases. Deterministic for fixed
inputs.
"""

from .service import analyze

__all__ = ["analyze"]
