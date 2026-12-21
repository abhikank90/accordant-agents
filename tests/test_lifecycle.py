"""Tests for the conflict lifecycle tracker and convergence summary."""

from __future__ import annotations

import pytest

from accordant_agents.conflicts import Conflict
from accordant_agents.lifecycle import LifecycleTracker


def _c(name: str, *, kind: str = "location") -> Conflict:
    return Conflict(type=kind, agents=("hotel", "experience"), evidence={"id": name})


def _observe(tracker: LifecycleTracker, rounds: list[list[str]]) -> None:
    for index, names in enumerate(rounds, start=1):
        tracker.observe(index, [_c(name) for name in names])


def test_first_round_marks_everything_new() -> None:
    tracker = LifecycleTracker()
    delta = tracker.observe(1, [_c("A"), _c("B")])
    assert delta.round == 1
    assert len(delta.new) == 2
    assert delta.persisting == frozenset()
    assert delta.resolved == frozenset()
    assert delta.reopened == frozenset()


def test_full_cycle_new_persisting_resolved_reopened() -> None:
    tracker = LifecycleTracker()
    rounds = [["A"], ["A"], [], ["A"]]
    deltas = []
    for index, names in enumerate(rounds, start=1):
        deltas.append(tracker.observe(index, [_c(name) for name in names]))

    fingerprint = _c("A").fingerprint
    assert fingerprint in deltas[0].new
    assert fingerprint in deltas[1].persisting
    assert fingerprint in deltas[2].resolved
    assert fingerprint in deltas[3].reopened
    assert tracker.status(fingerprint) == "reopened"

    (record,) = tracker.records()
    assert record.type == "location"
    assert record.first_seen_round == 1
    assert record.last_seen_round == 4
    assert record.times_resolved == 1


def test_resolved_conflict_reports_status_resolved() -> None:
    tracker = LifecycleTracker()
    _observe(tracker, [["A"], []])
    assert tracker.status(_c("A").fingerprint) == "resolved"


def test_status_of_unknown_fingerprint_is_none() -> None:
    tracker = LifecycleTracker()
    _observe(tracker, [["A"]])
    assert tracker.status("0" * 64) is None


def test_duplicate_conflicts_in_one_round_collapse() -> None:
    tracker = LifecycleTracker()
    delta = tracker.observe(1, [_c("A"), _c("A")])
    assert len(delta.new) == 1
    assert tracker.convergence_summary().initial_open == 1


def test_conflicts_with_identical_fingerprint_keep_first_type() -> None:
    tracker = LifecycleTracker()
    first = Conflict(type="location", agents=("a",), evidence={"id": "x"})
    second = Conflict(type="location", agents=("a",), evidence={"id": "x"}, severity="high")
    tracker.observe(1, [first, second])
    (record,) = tracker.records()
    assert record.type == "location"


def test_rounds_must_be_observed_in_order() -> None:
    tracker = LifecycleTracker()
    with pytest.raises(ValueError, match="expected 1, got 2"):
        tracker.observe(2, [_c("A")])
    tracker.observe(1, [_c("A")])
    with pytest.raises(ValueError, match="expected 2, got 1"):
        tracker.observe(1, [_c("A")])


def test_rounds_property_counts_observed_rounds() -> None:
    tracker = LifecycleTracker()
    assert tracker.rounds == 0
    _observe(tracker, [["A"], ["A"]])
    assert tracker.rounds == 2


def test_summary_requires_an_observed_round() -> None:
    with pytest.raises(ValueError, match="no rounds observed"):
        LifecycleTracker().convergence_summary()


def test_records_are_copies() -> None:
    tracker = LifecycleTracker()
    _observe(tracker, [["A"]])
    tracker.records()[0].status = "resolved"
    assert tracker.status(_c("A").fingerprint) == "new"


def test_summary_converges_when_conflicts_clear() -> None:
    tracker = LifecycleTracker()
    _observe(tracker, [["A", "B"], ["B"], []])
    summary = tracker.convergence_summary()
    assert summary.rounds == 3
    assert summary.open_per_round == (2, 1, 0)
    assert summary.initial_open == 2
    assert summary.final_open == 0
    assert summary.introduced == 0
    assert summary.resolved_transitions == 2
    assert summary.reopened_transitions == 0
    assert summary.converged is True
    assert summary.converged_round == 3


def test_summary_converges_in_round_one_with_no_conflicts() -> None:
    tracker = LifecycleTracker()
    _observe(tracker, [[]])
    summary = tracker.convergence_summary()
    assert summary.converged is True
    assert summary.converged_round == 1
    assert summary.open_per_round == (0,)


def test_summary_converged_round_is_first_clear_round() -> None:
    tracker = LifecycleTracker()
    _observe(tracker, [["A"], []])
    summary = tracker.convergence_summary()
    assert summary.converged_round == 2


def test_summary_does_not_converge_when_final_round_is_open() -> None:
    tracker = LifecycleTracker()
    _observe(tracker, [["A"], [], ["A"]])
    summary = tracker.convergence_summary()
    assert summary.converged is False
    assert summary.converged_round is None
    assert summary.reopened_transitions == 1


def test_summary_counts_conflicts_introduced_after_round_one() -> None:
    tracker = LifecycleTracker()
    _observe(tracker, [["A"], ["A", "B"], ["A", "B"]])
    summary = tracker.convergence_summary()
    assert summary.introduced == 1
    assert summary.converged is False
    assert summary.converged_round is None
