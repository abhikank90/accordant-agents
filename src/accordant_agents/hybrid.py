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
from itertools import count
from typing import Any, Protocol

from pydantic import BaseModel, Field, JsonValue, ValidationError

from accordant_agents.conflicts import Conflict
from accordant_agents.cost import CostTracker
from accordant_agents.errors import CoordinationError
from accordant_agents.events import Event, EventBus, EventKind
from accordant_agents.models import ChatMessage, ModelClient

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


# ── Detector ──────────────────────────────────────────────────────────────────

PromptBuilder = Callable[[Mapping[str, Any]], str]


def default_prompt(state: Mapping[str, Any]) -> str:
    """Render the state as JSON. Override this to send only the fields you choose."""
    return "Current state (JSON):\n" + json.dumps(
        dict(state), sort_keys=True, default=str, indent=2
    )


def _system_prompt(constraint_types: Iterable[str]) -> str:
    allowed = ", ".join(sorted(constraint_types)) or "(none)"
    return (
        "You look for conflicts between agents' outputs. Reply with JSON only, in the form "
        '{"candidates": [{"conflict_type": <one of the allowed types>, "agents": [<agent names>], '
        '"hypothesis": <short text>, "evidence": [<short text>], "suggested_rule": <text or null>, '
        '"confidence": <number from 0 to 1>}]}. '
        f"Allowed conflict types: {allowed}. "
        'If you find no conflicts, reply with {"candidates": []}.'
    )


@dataclass(frozen=True)
class DetectionOutcome:
    """What one detection call produced.

    ``confirmed`` conflicts are routing-eligible. ``rejected`` pairs each rejected
    candidate with its reason. ``malformed`` is true when the reply could not be
    parsed, in which case no candidates were considered.
    """

    call_id: str
    confirmed: tuple[Confirmed, ...]
    rejected: tuple[tuple[CandidateConflict, Rejected], ...]
    malformed: bool


class HybridDetector:
    """Asks a model for candidate conflicts, then confirms each one deterministically.

    Calls go through ``client``. If ``cost_tracker`` is given, usage is recorded
    under ``name`` and events carry the call's cost in that tracker's currency.
    Events are published to the ``bus`` passed to :meth:`detect`, if any. The
    model's wording is published only as the event's ``output``, so the bus
    withholds it unless content capture is on.
    """

    def __init__(
        self,
        client: ModelClient,
        validators: Sequence[Validator],
        *,
        name: str = "hybrid_detector",
        cost_tracker: CostTracker | None = None,
        system_prompt: str | None = None,
        prompt_builder: PromptBuilder = default_prompt,
    ) -> None:
        if not validators:
            raise CoordinationError("HybridDetector needs at least one validator")
        if not name.strip():
            raise CoordinationError("detector name must not be blank")
        self._validators = tuple(validators)
        self._name = name
        self._cost_tracker = cost_tracker
        self._client: ModelClient = (
            cost_tracker.track(name, client) if cost_tracker is not None else client
        )
        self._system = (
            system_prompt if system_prompt is not None else _system_prompt(self.constraint_types)
        )
        self._prompt_builder = prompt_builder
        self._calls = count(1)

    @property
    def name(self) -> str:
        return self._name

    @property
    def constraint_types(self) -> frozenset[str]:
        """Every constraint type some validator can confirm."""
        types: set[str] = set()
        for validator in self._validators:
            types |= validator.constraint_types
        return frozenset(types)

    async def detect(
        self,
        state: Mapping[str, Any],
        *,
        run_id: str | None = None,
        round_num: int | None = None,
        bus: EventBus | None = None,
    ) -> DetectionOutcome:
        """Ask the model for candidates and validate each one against ``state``."""
        call_id = f"{run_id or 'unscoped'}:{round_num or 0}:{next(self._calls)}"
        messages = [
            ChatMessage(role="system", content=self._system),
            ChatMessage(role="user", content=self._prompt_builder(state)),
        ]
        response = await self._client.complete(messages)
        usage = response.usage
        model = self._client.name
        cost = self._cost_tracker.cost_of(model, usage) if self._cost_tracker else None
        currency = self._cost_tracker.prices.currency if self._cost_tracker else None

        def publish(kind: EventKind, **fields: Any) -> None:
            if bus is None:
                return
            bus.emit(
                Event(
                    kind=kind,
                    run_id=run_id,
                    round=round_num,
                    agent=self._name,
                    model=model,
                    input_tokens=usage.input_tokens,
                    output_tokens=usage.output_tokens,
                    cost=cost,
                    currency=currency,
                    **fields,
                )
            )

        candidates = parse_candidates(response.text)
        if candidates is None:
            publish(
                EventKind.CONFLICT_REJECTED,
                attributes={"reason": "malformed_output", "call_id": call_id},
            )
            return DetectionOutcome(call_id, (), (), malformed=True)

        confirmed: list[Confirmed] = []
        rejected: list[tuple[CandidateConflict, Rejected]] = []
        for candidate in candidates:
            base: dict[str, JsonValue] = {"call_id": call_id, "confidence": candidate.confidence}
            publish(
                EventKind.CONFLICT_PROPOSED,
                constraint_type=candidate.conflict_type,
                output=candidate.hypothesis,
                attributes={**base, "batch_size": len(candidates)},
            )
            verdict = self._verdict(candidate, state)
            if isinstance(verdict, Confirmed):
                confirmed.append(verdict)
                publish(
                    EventKind.CONFLICT_CONFIRMED,
                    constraint_type=verdict.conflict.type,
                    fingerprint=verdict.conflict.fingerprint,
                    attributes=base,
                )
            else:
                rejected.append((candidate, verdict))
                publish(
                    EventKind.CONFLICT_REJECTED,
                    constraint_type=candidate.conflict_type,
                    attributes={**base, "reason": verdict.reason},
                )
        return DetectionOutcome(call_id, tuple(confirmed), tuple(rejected), malformed=False)

    def _verdict(self, candidate: CandidateConflict, state: Mapping[str, Any]) -> Verdict:
        applicable = validators_for(candidate, self._validators)
        if not applicable:
            return Rejected(reason=f"no deterministic validator for {candidate.conflict_type!r}")
        reason = "no validator confirmed the candidate"
        for validator in applicable:
            verdict = validator.validate(candidate, state)
            if isinstance(verdict, Confirmed):
                if verdict.conflict.type != candidate.conflict_type:
                    reason = "validator confirmed a different constraint type"
                    continue
                return verdict
            reason = verdict.reason
        return Rejected(reason=reason)
