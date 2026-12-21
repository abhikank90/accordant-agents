"""Deterministic coordination loop: run agents, detect conflicts, route, repeat.

Round 1 runs every agent against the initial state. Each later round routes the
detected conflicts to the agent that owns each conflict's constraint type, then
re-runs agents according to the mode:

- ``targeted`` (default): only owners of flagged conflicts re-run, each with the
  conflicts routed to it. If at least ``escape_threshold`` distinct agents are
  flagged, every agent re-runs instead (the escape hatch).
- ``full_rerun``: every conflict is sent to every agent, and every agent re-runs.
- ``broadcast``: all conflicts are sent to every agent as one prose message with
  no structured evidence, and every agent re-runs.

``max_rounds`` counts round 1, so the default of 3 allows two refinement passes.
Conflicts are detected once per round over a snapshot of the state, and agents
in a round run concurrently against that same snapshot. Their updates are merged
in registration order, so for a key written by several agents the last one in
registration order wins.

Event hook: the coordinator calls ``event_hook(kind, payload)`` at run start,
at the start of each round, after detection, and at run end. The hook is the
seam for the event bus that will be added later; without it nothing is emitted.
"""

from __future__ import annotations

import asyncio
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from enum import Enum
from typing import Any

from accordant_agents.agents import Agent, Message
from accordant_agents.conflicts import Conflict
from accordant_agents.errors import CoordinationError, OwnershipError, RuleError
from accordant_agents.lifecycle import ConvergenceSummary, LifecycleTracker

COORDINATOR_NAME = "coordinator"
DEFAULT_MAX_ROUNDS = 3
DEFAULT_ESCAPE_THRESHOLD = 3

Rule = Callable[[Mapping[str, Any]], Sequence[Conflict]]
EventHook = Callable[[str, Mapping[str, Any]], None]


class Mode(str, Enum):
    """How conflicts are delivered and which agents re-run."""

    TARGETED = "targeted"
    FULL_RERUN = "full_rerun"
    BROADCAST = "broadcast"


@dataclass(frozen=True)
class RunResult:
    """Outcome of one coordinated run."""

    final_state: dict[str, Any]
    rounds: int
    lifecycle: ConvergenceSummary
    conflicts_per_round: tuple[tuple[Conflict, ...], ...]
    reruns_per_round: tuple[tuple[str, ...], ...]


class Coordinator:
    """Runs agents against shared state until conflicts clear or rounds run out.

    Registration is validated in the constructor. Each constraint type that has
    a rule must have exactly one owner, and no constraint type may have several.
    """

    def __init__(
        self,
        agents: Sequence[Agent],
        rules: Mapping[str, Sequence[Rule]],
        *,
        mode: Mode | str = Mode.TARGETED,
        max_rounds: int = DEFAULT_MAX_ROUNDS,
        escape_threshold: int = DEFAULT_ESCAPE_THRESHOLD,
        event_hook: EventHook | None = None,
    ) -> None:
        if max_rounds < 1:
            raise CoordinationError(f"max_rounds must be at least 1, got {max_rounds}")
        if escape_threshold < 1:
            raise CoordinationError(f"escape_threshold must be at least 1, got {escape_threshold}")
        self._agents: tuple[Agent, ...] = tuple(agents)
        self._rules: dict[str, tuple[Rule, ...]] = {t: tuple(rs) for t, rs in rules.items()}
        self._owners = _validate_registration(self._agents, self._rules)
        self._mode = Mode(mode)
        self._max_rounds = max_rounds
        self._escape_threshold = escape_threshold
        self._event_hook = event_hook

    @property
    def mode(self) -> Mode:
        return self._mode

    def owner_of(self, constraint_type: str) -> str:
        """Name of the single agent that owns ``constraint_type``."""
        try:
            return self._owners[constraint_type]
        except KeyError as exc:
            raise CoordinationError(f"no rule is registered for {constraint_type!r}") from exc

    async def run(self, initial_state: Mapping[str, Any]) -> RunResult:
        """Run the coordination loop from ``initial_state`` and return the outcome."""
        state: dict[str, Any] = dict(initial_state)
        tracker = LifecycleTracker()
        conflicts_per_round: list[tuple[Conflict, ...]] = []
        reruns: list[tuple[str, ...]] = []
        self._emit("run_started", {"mode": self._mode.value, "max_rounds": self._max_rounds})

        round_num = 1
        selected: tuple[Agent, ...] = self._agents
        inboxes: dict[str, list[Message]] = {}
        while True:
            state = await self._execute(state, selected, inboxes, round_num)
            conflicts = self._detect(state)
            tracker.observe(round_num, conflicts)
            conflicts_per_round.append(conflicts)
            reruns.append(tuple(agent.name for agent in selected))
            self._emit("conflicts_detected", {"round": round_num, "count": len(conflicts)})
            if not conflicts or round_num >= self._max_rounds:
                break
            round_num += 1
            inboxes, selected = self._plan_round(conflicts, round_num)

        summary = tracker.convergence_summary()
        self._emit("run_finished", {"rounds": round_num, "converged": summary.converged})
        return RunResult(
            final_state=state,
            rounds=round_num,
            lifecycle=summary,
            conflicts_per_round=tuple(conflicts_per_round),
            reruns_per_round=tuple(reruns),
        )

    # ── Internals ─────────────────────────────────────────────────────────────

    def _detect(self, state: Mapping[str, Any]) -> tuple[Conflict, ...]:
        snapshot = dict(state)
        found: dict[str, Conflict] = {}
        for constraint_type, rules in self._rules.items():
            for rule in rules:
                for conflict in rule(snapshot):
                    if conflict.type != constraint_type:
                        raise RuleError(
                            f"rule registered for {constraint_type!r} emitted a conflict "
                            f"of type {conflict.type!r}"
                        )
                    found.setdefault(conflict.fingerprint, conflict)
        return tuple(found.values())

    def _plan_round(
        self, conflicts: Sequence[Conflict], round_num: int
    ) -> tuple[dict[str, list[Message]], tuple[Agent, ...]]:
        if self._mode is Mode.BROADCAST:
            critique = Message(
                from_agent=COORDINATOR_NAME,
                to_agent="all",
                message_type="critique",
                content=_render_critique(conflicts),
                round=round_num,
            )
            return {agent.name: [critique] for agent in self._agents}, self._agents

        if self._mode is Mode.FULL_RERUN:
            messages = [_route(c, "all", round_num) for c in conflicts]
            return {agent.name: list(messages) for agent in self._agents}, self._agents

        inboxes: dict[str, list[Message]] = {}
        for conflict in conflicts:
            owner = self._owners[conflict.type]
            inboxes.setdefault(owner, []).append(_route(conflict, owner, round_num))
        if len(inboxes) >= self._escape_threshold:
            return inboxes, self._agents
        return inboxes, tuple(agent for agent in self._agents if agent.name in inboxes)

    async def _execute(
        self,
        state: dict[str, Any],
        agents: Sequence[Agent],
        inboxes: Mapping[str, Sequence[Message]],
        round_num: int,
    ) -> dict[str, Any]:
        if not agents:
            return state
        self._emit("round_started", {"round": round_num, "agents": [a.name for a in agents]})
        results: Sequence[object] = await asyncio.gather(
            *(agent.run(dict(state), tuple(inboxes.get(agent.name, ()))) for agent in agents)
        )
        merged = dict(state)
        for agent, update in zip(agents, results, strict=True):
            if not isinstance(update, Mapping):
                raise CoordinationError(
                    f"agent {agent.name!r} returned {type(update).__name__}, expected a mapping"
                )
            merged.update(update)
        return merged

    def _emit(self, kind: str, payload: Mapping[str, Any]) -> None:
        if self._event_hook is not None:
            self._event_hook(kind, dict(payload))


def _validate_registration(
    agents: Sequence[Agent], rules: Mapping[str, Sequence[Rule]]
) -> dict[str, str]:
    names: set[str] = set()
    claims: dict[str, list[str]] = {}
    for agent in agents:
        name = agent.name
        if not name or name == COORDINATOR_NAME:
            raise CoordinationError(f"invalid agent name {name!r}")
        if name in names:
            raise CoordinationError(f"duplicate agent name {name!r}")
        names.add(name)
        for constraint_type in agent.owns:
            claims.setdefault(constraint_type, []).append(name)

    for constraint_type, owners in claims.items():
        if len(owners) > 1:
            raise OwnershipError(
                f"constraint type {constraint_type!r} has several owners: {sorted(owners)}"
            )

    owners_by_type: dict[str, str] = {}
    for constraint_type in rules:
        owners = claims.get(constraint_type, [])
        if not owners:
            raise OwnershipError(f"constraint type {constraint_type!r} has no owner")
        owners_by_type[constraint_type] = owners[0]
    return owners_by_type


def _route(conflict: Conflict, to_agent: str, round_num: int) -> Message:
    return Message(
        from_agent=COORDINATOR_NAME,
        to_agent=to_agent,
        message_type="conflict",
        content=f"Resolve {conflict.type} conflict involving {', '.join(conflict.agents)}",
        data={
            "fingerprint": conflict.fingerprint,
            "type": conflict.type,
            "agents": list(conflict.agents),
            "evidence": dict(conflict.evidence),
        },
        round=round_num,
    )


def _render_critique(conflicts: Sequence[Conflict]) -> str:
    ordered = sorted(conflicts, key=lambda c: c.fingerprint)
    parts = [f"{c.type} involving {', '.join(c.agents)}" for c in ordered]
    return "Unresolved conflicts: " + "; ".join(parts)
