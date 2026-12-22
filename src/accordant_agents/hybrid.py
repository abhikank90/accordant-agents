"""Hybrid detection: an LLM proposes candidate conflicts; deterministic validators decide.

The rule-based detectors remain the authoritative source of conflicts. This
module lets a model propose conflicts the rules do not enumerate, but a
candidate only becomes a :class:`~accordant_agents.conflicts.Conflict` when a
deterministic validator confirms it::

    candidate -> validator -> conflict -> routing     (allowed)
    candidate -> routing                              (never)

Confirmed conflicts are built by the validator from state, not from the model's
text, so their fingerprints do not depend on how the model phrased its proposal.
Rejected and malformed proposals never route and never reach an agent.
"""

from __future__ import annotations

import json
import re
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Protocol

from pydantic import BaseModel, Field, ValidationError

from accordant_agents.conflicts import Conflict
from accordant_agents.errors import CoordinationError

RuleFn = Callable[[Mapping[str, Any]], Sequence[Conflict]]

_FENCE = re.compile(r"^```[A-Za-z0-9_-]*\s*(.*?)\s*```$", re.DOTALL)


# ── Strict proposal schema ────────────────────────────────────────────────────


class CandidateConflict(BaseModel):
    """One conflict the model proposes. It is a suggestion, not a conflict."""

    conflict_type: str = Field(min_length=1)
    agents: list[str] = Field(min_length=1)
    hypothesis: str
    evidence: list[str] = Field(default_factory=list)
    suggested_rule: str | None = None
    confidence: float = Field(ge=0.0, le=1.0)


class LLMProposal(BaseModel):
    """The whole model reply. If any candidate is invalid, the reply is rejected."""

    candidates: list[CandidateConflict]


def parse_candidates(text: str) -> list[CandidateConflict] | None:
    """Parse a model reply into candidates, or return ``None`` if it is malformed.

    Accepts a JSON object with a ``candidates`` list, or a bare JSON list. A
    single Markdown code fence around the JSON is removed first. Any candidate
    that fails the schema makes the whole reply malformed.
    """
    stripped = text.strip()
    fenced = _FENCE.match(stripped)
    if fenced is not None:
        stripped = fenced.group(1)
    try:
        data = json.loads(stripped)
    except json.JSONDecodeError:
        return None
    if isinstance(data, list):
        data = {"candidates": data}
    if not isinstance(data, dict):
        return None
    try:
        return LLMProposal.model_validate(data).candidates
    except ValidationError:
        return None


# ── Verdicts and validators ───────────────────────────────────────────────────


@dataclass(frozen=True)
class Confirmed:
    """A validator confirmed the candidate. ``conflict`` is routing-eligible."""

    conflict: Conflict


@dataclass(frozen=True)
class Rejected:
    """No validator could confirm the candidate. ``reason`` says why."""

    reason: str


Verdict = Confirmed | Rejected


class Validator(Protocol):
    """Decides whether a candidate holds in the current state, deterministically."""

    @property
    def constraint_types(self) -> frozenset[str]:
        """Constraint types this validator can confirm."""
        ...

    def validate(self, candidate: CandidateConflict, state: Mapping[str, Any]) -> Verdict:
        """Return a :class:`Confirmed` conflict or a :class:`Rejected` reason."""
        ...


class RuleBackedValidator:
    """Confirms a candidate only if the rules for its type fire on the current state.

    The rules must be the same ones the coordinator runs. The confirmed conflict
    is the rule's own conflict, so its fingerprint matches the rule-detected one.
    """

    def __init__(self, rules: Mapping[str, Sequence[RuleFn]]) -> None:
        self._rules = {constraint: tuple(fns) for constraint, fns in rules.items()}

    @property
    def constraint_types(self) -> frozenset[str]:
        return frozenset(self._rules)

    def validate(self, candidate: CandidateConflict, state: Mapping[str, Any]) -> Verdict:
        snapshot = dict(state)
        try:
            detected = [
                c for rule in self._rules.get(candidate.conflict_type, ()) for c in rule(snapshot)
            ]
        except Exception as exc:
            return Rejected(reason=f"validator error: {exc}")
        for conflict in detected:
            if conflict.type == candidate.conflict_type:
                return Confirmed(conflict=conflict)
        return Rejected(
            reason=f"rule for {candidate.conflict_type!r} did not fire on the current state"
        )


class SumLimitValidator:
    """Confirms ``constraint_type`` when the named state terms sum above a named limit.

    Example: terms ``["cost_a", "cost_b"]`` against limit ``"budget"`` confirms a
    conflict whenever ``cost_a + cost_b > budget``. If any value is missing or
    not a number, the candidate is rejected: the violation cannot be derived, so
    it is never confirmed on the model's word alone.
    """

    def __init__(
        self,
        constraint_type: str,
        *,
        terms: Sequence[str],
        limit: str,
        agents: Sequence[str],
    ) -> None:
        if not constraint_type.strip():
            raise CoordinationError("constraint_type must not be blank")
        if not terms:
            raise CoordinationError("terms must name at least one state key")
        if not agents:
            raise CoordinationError("agents must name at least one agent")
        self._constraint_type = constraint_type
        self._terms = tuple(terms)
        self._limit = limit
        self._agents = tuple(agents)

    @property
    def constraint_types(self) -> frozenset[str]:
        return frozenset({self._constraint_type})

    def validate(self, candidate: CandidateConflict, state: Mapping[str, Any]) -> Verdict:
        limit = _number(state.get(self._limit))
        values = [_number(state.get(term)) for term in self._terms]
        if limit is None or any(v is None for v in values):
            return Rejected(reason="inputs missing or non-numeric; violation not derivable")
        total = sum(v for v in values if v is not None)
        if total <= limit:
            return Rejected(reason=f"total {total} within limit {limit}")
        conflict = Conflict(
            type=self._constraint_type,
            agents=self._agents,
            evidence={"limit": limit, "total": total},
        )
        return Confirmed(conflict=conflict)


def _number(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, int | float):
        return None
    return float(value)


def validators_for(
    candidate: CandidateConflict, validators: Iterable[Validator]
) -> list[Validator]:
    """Validators that can confirm the candidate's constraint type, in order."""
    return [v for v in validators if candidate.conflict_type in v.constraint_types]
