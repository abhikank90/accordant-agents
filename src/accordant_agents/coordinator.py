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

Observability: the coordinator publishes typed :class:`~accordant_agents.events.Event`
objects to its :class:`~accordant_agents.events.EventBus` (a JSON-logging bus by
default). Publishing never changes the run's results: sink failures are logged
and swallowed. The optional ``event_hook(kind, payload)`` receives the coarser
run-level notifications it always did.
"""

from __future__ import annotations

import asyncio
import uuid
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from enum import Enum
from time import perf_counter
from typing import Any

from accordant_agents.agents import Agent, Message
from accordant_agents.conflicts import Conflict
from accordant_agents.errors import CoordinationError, OwnershipError, RuleError
from accordant_agents.events import Event, EventBus, EventKind, run_scope
from accordant_agents.hybrid import HybridDetector
from accordant_agents.lifecycle import ConvergenceSummary, LifecycleDelta, LifecycleTracker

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
        bus: EventBus | None = None,
        hybrid: HybridDetector | None = None,
    ) -> None:
        if max_rounds < 1:
            raise CoordinationError(f"max_rounds must be at least 1, got {max_rounds}")
        if escape_threshold < 1:
            raise CoordinationError(f"escape_threshold must be at least 1, got {escape_threshold}")
        self._agents: tuple[Agent, ...] = tuple(agents)
        self._rules: dict[str, tuple[Rule, ...]] = {t: tuple(rs) for t, rs in rules.items()}
        self._hybrid = hybrid
        hybrid_types = hybrid.constraint_types if hybrid is not None else frozenset()
        self._owners = _validate_registration(self._agents, self._rules, hybrid_types)
        self._mode = Mode(mode)
        self._max_rounds = max_rounds
        self._escape_threshold = escape_threshold
        self._event_hook = event_hook
        self._bus = bus if bus is not None else EventBus()

    @property
    def mode(self) -> Mode:
        return self._mode

    @property
    def bus(self) -> EventBus:
        return self._bus

    def owner_of(self, constraint_type: str) -> str:
        """Name of the single agent that owns ``constraint_type``."""
        try:
            return self._owners[constraint_type]
        except KeyError as exc:
            raise CoordinationError(f"no rule is registered for {constraint_type!r}") from exc

    async def run(
        self, initial_state: Mapping[str, Any], *, run_id: str | None = None
    ) -> RunResult:
        """Run the coordination loop from ``initial_state`` and return the outcome.

        ``run_id`` labels every event of this run; a random id is used if omitted.
        """
        rid = run_id if run_id is not None else uuid.uuid4().hex
        run_started = perf_counter()
        state: dict[str, Any] = dict(initial_state)
        tracker = LifecycleTracker()
        types: dict[str, str] = {}
        conflicts_per_round: list[tuple[Conflict, ...]] = []
        reruns: list[tuple[str, ...]] = []
        self._emit("run_started", {"mode": self._mode.value, "max_rounds": self._max_rounds})
        self._publish(
            EventKind.RUN_STARTED,
            rid,
            attributes={"mode": self._mode.value, "max_rounds": self._max_rounds},
        )

        round_num = 1
        try:
            selected: tuple[Agent, ...] = self._agents
            inboxes: dict[str, list[Message]] = {}
            while True:
                round_started = perf_counter()
                state = await self._execute(state, selected, inboxes, round_num, rid)
                conflicts = await self._detect(state, round_num, rid)
                delta = tracker.observe(round_num, conflicts)
                types.update({c.fingerprint: c.type for c in conflicts})
                self._publish_lifecycle(rid, round_num, delta, types)
                conflicts_per_round.append(conflicts)
                reruns.append(tuple(agent.name for agent in selected))
                self._emit("conflicts_detected", {"round": round_num, "count": len(conflicts)})
                self._publish(
                    EventKind.ROUND_FINISHED,
                    rid,
                    round=round_num,
                    duration_s=perf_counter() - round_started,
                    attributes={"conflicts": len(conflicts)},
                )
                if not conflicts or round_num >= self._max_rounds:
                    break
                round_num += 1
                plan = self._plan_round(conflicts, round_num, rid)
                inboxes, selected = plan.inboxes, plan.selected
                for agent in selected:
                    self._publish(
                        EventKind.RERUN,
                        rid,
                        round=round_num,
                        agent=agent.name,
                        attributes={"reason": plan.reason},
                    )

        except BaseException:
            self._publish(
                EventKind.RUN_FINISHED,
                rid,
                round=round_num,
                duration_s=perf_counter() - run_started,
                attributes={"status": "error"},
            )
            raise

        summary = tracker.convergence_summary()
        self._emit("run_finished", {"rounds": round_num, "converged": summary.converged})
        self._publish(
            EventKind.RUN_FINISHED,
            rid,
            round=round_num,
            duration_s=perf_counter() - run_started,
            attributes={"converged": summary.converged},
        )
        return RunResult(
            final_state=state,
            rounds=round_num,
            lifecycle=summary,
            conflicts_per_round=tuple(conflicts_per_round),
            reruns_per_round=tuple(reruns),
        )

    # ── Internals ─────────────────────────────────────────────────────────────

    async def _detect(
        self, state: Mapping[str, Any], round_num: int, run_id: str
    ) -> tuple[Conflict, ...]:
        snapshot = dict(state)
        found: dict[str, Conflict] = {}
        for constraint_type, rules in self._rules.items():
            for rule in rules:
                checked = perf_counter()
                produced = list(rule(snapshot))
                self._publish(
                    EventKind.RULE_CHECK,
                    run_id,
                    round=round_num,
                    constraint_type=constraint_type,
                    duration_s=perf_counter() - checked,
                    attributes={"conflicts": len(produced)},
                )
                for conflict in produced:
                    if conflict.type != constraint_type:
                        raise RuleError(
                            f"rule registered for {constraint_type!r} emitted a conflict "
                            f"of type {conflict.type!r}"
                        )
                    if conflict.fingerprint in found:
                        continue
                    found[conflict.fingerprint] = conflict
                    self._publish_detected(run_id, round_num, conflict, "rule")
        if self._hybrid is not None:
            outcome = await self._hybrid.detect(
                snapshot, run_id=run_id, round_num=round_num, bus=self._bus
            )
            for confirmed in outcome.confirmed:
                conflict = confirmed.conflict
                if conflict.type not in self._owners:
                    raise CoordinationError(
                        f"hybrid detector confirmed a conflict of unowned type {conflict.type!r}"
                    )
                if conflict.fingerprint in found:
                    continue
                found[conflict.fingerprint] = conflict
                self._publish_detected(run_id, round_num, conflict, "hybrid")
        return tuple(found.values())

    def _publish_detected(
        self, run_id: str, round_num: int, conflict: Conflict, source: str
    ) -> None:
        self._publish(
            EventKind.CONFLICT_DETECTED,
            run_id,
            round=round_num,
            agent=self._owners[conflict.type],
            constraint_type=conflict.type,
            fingerprint=conflict.fingerprint,
            attributes={
                "agents": list(conflict.agents),
                "severity": conflict.severity,
                "source": source,
            },
        )

    def _plan_round(self, conflicts: Sequence[Conflict], round_num: int, run_id: str) -> _Plan:
        if self._mode is Mode.BROADCAST:
            critique = Message(
                from_agent=COORDINATOR_NAME,
                to_agent="all",
                message_type="critique",
                content=_render_critique(conflicts),
                round=round_num,
            )
            self._publish(
                EventKind.MESSAGE_ROUTED,
                run_id,
                round=round_num,
                agent="all",
                attributes={"message_type": "critique", "conflicts": len(conflicts)},
            )
            return _Plan(
                {agent.name: [critique] for agent in self._agents}, self._agents, "broadcast"
            )

        if self._mode is Mode.FULL_RERUN:
            messages = [_route(c, "all", round_num) for c in conflicts]
            for conflict in conflicts:
                self._publish_routed(run_id, round_num, "all", conflict)
            everyone = {agent.name: list(messages) for agent in self._agents}
            return _Plan(everyone, self._agents, "full_rerun")

        inboxes: dict[str, list[Message]] = {}
        for conflict in conflicts:
            owner = self._owners[conflict.type]
            inboxes.setdefault(owner, []).append(_route(conflict, owner, round_num))
            self._publish_routed(run_id, round_num, owner, conflict)
        if len(inboxes) >= self._escape_threshold:
            self._publish(
                EventKind.ESCAPE_HATCH,
                run_id,
                round=round_num,
                attributes={"flagged_agents": len(inboxes), "threshold": self._escape_threshold},
            )
            return _Plan(inboxes, self._agents, "escape_hatch")
        selected = tuple(agent for agent in self._agents if agent.name in inboxes)
        return _Plan(inboxes, selected, "targeted")

    async def _execute(
        self,
        state: dict[str, Any],
        agents: Sequence[Agent],
        inboxes: Mapping[str, Sequence[Message]],
        round_num: int,
        run_id: str,
    ) -> dict[str, Any]:
        if not agents:
            return state
        self._emit("round_started", {"round": round_num, "agents": [a.name for a in agents]})
        self._publish(
            EventKind.ROUND_STARTED,
            run_id,
            round=round_num,
            attributes={"agents": [a.name for a in agents]},
        )
        results: Sequence[object] = await asyncio.gather(
            *(
                self._run_agent(
                    agent, dict(state), tuple(inboxes.get(agent.name, ())), round_num, run_id
                )
                for agent in agents
            )
        )
        merged = dict(state)
        for agent, update in zip(agents, results, strict=True):
            if not isinstance(update, Mapping):
                raise CoordinationError(
                    f"agent {agent.name!r} returned {type(update).__name__}, expected a mapping"
                )
            merged.update(update)
        return merged

    async def _run_agent(
        self,
        agent: Agent,
        snapshot: Mapping[str, Any],
        inbox: Sequence[Message],
        round_num: int,
        run_id: str,
    ) -> Mapping[str, Any]:
        started = perf_counter()
        status = "ok"
        try:
            with run_scope(run_id, round_num, agent.name):
                return await agent.run(snapshot, inbox)
        except BaseException:
            status = "error"
            raise
        finally:
            self._publish(
                EventKind.AGENT_RUN,
                run_id,
                round=round_num,
                agent=agent.name,
                duration_s=perf_counter() - started,
                attributes={"status": status},
            )

    def _publish_routed(
        self, run_id: str, round_num: int, to_agent: str, conflict: Conflict
    ) -> None:
        self._publish(
            EventKind.MESSAGE_ROUTED,
            run_id,
            round=round_num,
            agent=to_agent,
            constraint_type=conflict.type,
            fingerprint=conflict.fingerprint,
            attributes={"message_type": "conflict"},
        )

    def _publish_lifecycle(
        self, run_id: str, round_num: int, delta: LifecycleDelta, types: Mapping[str, str]
    ) -> None:
        for status, fingerprints in (
            ("new", delta.new),
            ("reopened", delta.reopened),
            ("resolved", delta.resolved),
        ):
            for fingerprint in sorted(fingerprints):
                self._publish(
                    EventKind.LIFECYCLE_CHANGE,
                    run_id,
                    round=round_num,
                    constraint_type=types.get(fingerprint),
                    fingerprint=fingerprint,
                    attributes={"status": status},
                )

    def _publish(
        self,
        kind: EventKind,
        run_id: str,
        *,
        round: int | None = None,
        agent: str | None = None,
        constraint_type: str | None = None,
        fingerprint: str | None = None,
        duration_s: float | None = None,
        attributes: Mapping[str, Any] | None = None,
    ) -> None:
        self._bus.emit(
            Event(
                kind=kind,
                run_id=run_id,
                round=round,
                agent=agent,
                constraint_type=constraint_type,
                fingerprint=fingerprint,
                duration_s=duration_s,
                attributes=dict(attributes or {}),
            )
        )

    def _emit(self, kind: str, payload: Mapping[str, Any]) -> None:
        if self._event_hook is not None:
            self._event_hook(kind, dict(payload))


@dataclass(frozen=True)
class _Plan:
    inboxes: dict[str, list[Message]]
    selected: tuple[Agent, ...]
    reason: str


def _validate_registration(
    agents: Sequence[Agent],
    rules: Mapping[str, Sequence[Rule]],
    extra_types: Iterable[str] = (),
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
    for constraint_type in [*rules, *extra_types]:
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
