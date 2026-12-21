"""Per-fingerprint conflict lifecycle across refinement rounds.

Each round, the coordinator reports the conflicts it detected. The tracker
compares that set with the previous round's and classifies every fingerprint:

- ``new``        first time the fingerprint has ever been seen;
- ``persisting`` open in this round and in the previous one;
- ``resolved``   open in the previous round, absent in this one;
- ``reopened``   absent in the previous round, but seen in an earlier round.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, replace
from typing import Literal

from accordant_agents.conflicts import Conflict

Status = Literal["new", "persisting", "resolved", "reopened"]


@dataclass(frozen=True)
class LifecycleDelta:
    """Fingerprints that changed status in one observed round."""

    round: int
    new: frozenset[str]
    persisting: frozenset[str]
    resolved: frozenset[str]
    reopened: frozenset[str]


@dataclass
class LifecycleRecord:
    """History of one fingerprint across the observed rounds."""

    fingerprint: str
    type: str
    first_seen_round: int
    last_seen_round: int
    status: Status
    times_resolved: int = 0


@dataclass(frozen=True)
class ConvergenceSummary:
    """Round-by-round churn and whether the run converged.

    ``converged_round`` is the first round after which no conflict is open, or
    ``None`` if the final observed round still has an open conflict. A run with
    no conflicts at all converges in round 1.
    """

    rounds: int
    open_per_round: tuple[int, ...]
    initial_open: int
    final_open: int
    introduced: int
    resolved_transitions: int
    reopened_transitions: int
    converged: bool
    converged_round: int | None


class LifecycleTracker:
    """Tracks conflict status across rounds. Rounds must be observed in order."""

    def __init__(self) -> None:
        self._records: dict[str, LifecycleRecord] = {}
        self._open_history: list[frozenset[str]] = []
        self._resolved_transitions = 0
        self._reopened_transitions = 0

    @property
    def rounds(self) -> int:
        """Number of rounds observed so far."""
        return len(self._open_history)

    def observe(self, round_num: int, conflicts: Iterable[Conflict]) -> LifecycleDelta:
        """Record the conflicts detected in ``round_num`` and classify their change."""
        expected = len(self._open_history) + 1
        if round_num != expected:
            raise ValueError(
                f"rounds must be observed in order: expected {expected}, got {round_num}"
            )

        types: dict[str, str] = {}
        for conflict in conflicts:
            types.setdefault(conflict.fingerprint, conflict.type)
        current = frozenset(types)
        previous = self._open_history[-1] if self._open_history else frozenset()

        new: set[str] = set()
        persisting: set[str] = set()
        reopened: set[str] = set()
        for fingerprint in current:
            record = self._records.get(fingerprint)
            if record is None:
                self._records[fingerprint] = LifecycleRecord(
                    fingerprint=fingerprint,
                    type=types[fingerprint],
                    first_seen_round=round_num,
                    last_seen_round=round_num,
                    status="new",
                )
                new.add(fingerprint)
                continue
            record.last_seen_round = round_num
            if fingerprint in previous:
                record.status = "persisting"
                persisting.add(fingerprint)
            else:
                record.status = "reopened"
                reopened.add(fingerprint)
                self._reopened_transitions += 1

        resolved = set(previous - current)
        for fingerprint in resolved:
            record = self._records[fingerprint]
            record.status = "resolved"
            record.times_resolved += 1
        self._resolved_transitions += len(resolved)

        self._open_history.append(current)
        return LifecycleDelta(
            round=round_num,
            new=frozenset(new),
            persisting=frozenset(persisting),
            resolved=frozenset(resolved),
            reopened=frozenset(reopened),
        )

    def status(self, fingerprint: str) -> Status | None:
        """Status of ``fingerprint`` as of the latest observed round, if ever seen."""
        record = self._records.get(fingerprint)
        return record.status if record is not None else None

    def records(self) -> tuple[LifecycleRecord, ...]:
        """Copies of all lifecycle records, ordered by first appearance."""
        ordered = sorted(self._records.values(), key=lambda r: (r.first_seen_round, r.fingerprint))
        return tuple(replace(record) for record in ordered)

    def convergence_summary(self) -> ConvergenceSummary:
        """Summarise churn and convergence. Requires at least one observed round."""
        if not self._open_history:
            raise ValueError("no rounds observed; nothing to summarise")

        open_per_round = tuple(len(open_set) for open_set in self._open_history)
        final_open = open_per_round[-1]
        last_open_round = max(
            (index for index, count in enumerate(open_per_round, start=1) if count),
            default=0,
        )
        if last_open_round == len(open_per_round):
            converged_round: int | None = None
        else:
            converged_round = last_open_round + 1

        return ConvergenceSummary(
            rounds=len(open_per_round),
            open_per_round=open_per_round,
            initial_open=open_per_round[0],
            final_open=final_open,
            introduced=sum(1 for record in self._records.values() if record.first_seen_round > 1),
            resolved_transitions=self._resolved_transitions,
            reopened_transitions=self._reopened_transitions,
            converged=final_open == 0,
            converged_round=converged_round,
        )
