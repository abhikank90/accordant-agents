"""Integration checks for the toy scheduler example: three agents, two rules, no models."""

from __future__ import annotations

import asyncio
import copy
from collections.abc import Coroutine
from typing import Any, TypeVar

from examples.toy_scheduler import (
    CAPACITY,
    OVERLAP,
    CalendarAgent,
    CheckerAgent,
    RoomsAgent,
    build_scheduler,
    capacity_rule,
    effective_meetings,
    overlap_rule,
)
from examples.toy_scheduler.scheduler import DEMO_STATE

from accordant_agents import Message, Mode


def _message(kind: str, agents: list[str], round_num: int = 2) -> Message:
    return Message(
        from_agent="coordinator",
        to_agent="x",
        message_type="conflict",
        data={"type": kind, "agents": agents},
        round=round_num,
    )


T = TypeVar("T")


def _run(coro: Coroutine[Any, Any, T]) -> T:
    return asyncio.run(coro)


def test_demo_converges_in_two_rounds_with_no_remaining_conflicts() -> None:
    result = _run(build_scheduler().run(copy.deepcopy(DEMO_STATE), run_id="demo"))

    assert result.rounds == 2
    assert result.lifecycle.converged is True
    assert [len(round_conflicts) for round_conflicts in result.conflicts_per_round] == [2, 0]
    assert overlap_rule(result.final_state) == []
    assert capacity_rule(result.final_state) == []
    assert result.final_state["input_problems"] == []

    meetings = effective_meetings(result.final_state)
    assert meetings["review"]["room"] == "green"
    assert meetings["design"]["start"] == 10.0
    assert meetings["design"]["end"] == 11.5


def test_demo_reruns_only_the_owners_of_routed_conflicts() -> None:
    result = _run(build_scheduler().run(copy.deepcopy(DEMO_STATE)))

    assert result.reruns_per_round[0] == ("calendar", "rooms", "checker")
    assert result.reruns_per_round[1] == ("calendar", "rooms")


def test_full_rerun_mode_also_converges() -> None:
    result = _run(build_scheduler(mode=Mode.FULL_RERUN).run(copy.deepcopy(DEMO_STATE)))

    assert result.lifecycle.converged is True
    assert overlap_rule(result.final_state) == []
    assert capacity_rule(result.final_state) == []


def test_clean_schedule_finishes_in_one_round() -> None:
    state = {
        "rooms": {"blue": 4},
        "meetings": {"a": {"room": "blue", "start": 9.0, "end": 10.0, "attendees": 2}},
    }
    result = _run(build_scheduler().run(state))

    assert result.rounds == 1
    assert result.reruns_per_round == (("calendar", "rooms", "checker"),)


def test_back_to_back_meetings_do_not_overlap() -> None:
    state = {
        "rooms": {"blue": 4},
        "meetings": {
            "a": {"room": "blue", "start": 9.0, "end": 10.0, "attendees": 2},
            "b": {"room": "blue", "start": 10.0, "end": 11.0, "attendees": 2},
        },
    }
    assert overlap_rule(state) == []


def test_overlap_rule_reports_each_overlapping_pair_once() -> None:
    state = {
        "rooms": {"blue": 4},
        "meetings": {
            "a": {"room": "blue", "start": 9.0, "end": 11.0, "attendees": 1},
            "b": {"room": "blue", "start": 10.0, "end": 12.0, "attendees": 1},
            "c": {"room": "blue", "start": 10.5, "end": 11.5, "attendees": 1},
        },
    }
    conflicts = overlap_rule(state)

    assert {c.type for c in conflicts} == {OVERLAP}
    assert sorted(tuple(sorted(c.agents)) for c in conflicts) == [
        ("a", "b"),
        ("a", "c"),
        ("b", "c"),
    ]


def test_capacity_rule_flags_only_oversized_meetings() -> None:
    state = {
        "rooms": {"blue": 4, "green": 10},
        "meetings": {
            "small": {"room": "blue", "start": 9.0, "end": 10.0, "attendees": 4},
            "big": {"room": "blue", "start": 9.0, "end": 10.0, "attendees": 5},
            "unknown_room": {"room": "red", "start": 9.0, "end": 10.0, "attendees": 99},
        },
    }
    conflicts = capacity_rule(state)

    assert [(c.type, c.agents) for c in conflicts] == [(CAPACITY, ("big",))]
    assert conflicts[0].evidence == {"room": "blue", "capacity": 4, "attendees": 5}


def test_calendar_moves_the_later_meeting_to_the_earlier_end() -> None:
    state = {
        "meetings": {
            "first": {"room": "blue", "start": 9.0, "end": 10.0, "attendees": 1},
            "second": {"room": "blue", "start": 9.5, "end": 11.0, "attendees": 1},
        }
    }
    update = _run(CalendarAgent().run(state, [_message(OVERLAP, ["second", "first"])]))

    assert update == {"schedule": {"second": {"start": 10.0, "end": 11.5}}}


def test_calendar_does_nothing_when_no_overlap_remains() -> None:
    state = {
        "meetings": {
            "first": {"room": "blue", "start": 9.0, "end": 10.0, "attendees": 1},
            "second": {"room": "blue", "start": 10.0, "end": 11.0, "attendees": 1},
        }
    }
    assert _run(CalendarAgent().run(state, [_message(OVERLAP, ["first", "second"])])) == {}
    assert _run(CalendarAgent().run(state, [])) == {}


def test_rooms_picks_the_smallest_room_that_seats_the_meeting() -> None:
    state = {
        "rooms": {"blue": 4, "green": 10, "hall": 40},
        "meetings": {"big": {"room": "blue", "start": 9.0, "end": 10.0, "attendees": 8}},
    }
    update = _run(RoomsAgent().run(state, [_message(CAPACITY, ["big"])]))

    assert update == {"assignments": {"big": "green"}}


def test_rooms_leaves_a_meeting_alone_when_no_room_fits() -> None:
    state = {
        "rooms": {"blue": 4},
        "meetings": {"big": {"room": "blue", "start": 9.0, "end": 10.0, "attendees": 8}},
    }
    assert _run(RoomsAgent().run(state, [_message(CAPACITY, ["big"])])) == {}


def test_checker_reports_bad_meetings_in_round_one_only_when_present() -> None:
    state = {
        "rooms": {"blue": 4},
        "meetings": {
            "backwards": {"room": "blue", "start": 10.0, "end": 9.0, "attendees": 1},
            "nowhere": {"room": "red", "start": 9.0, "end": 10.0, "attendees": 1},
            "fine": {"room": "blue", "start": 11.0, "end": 12.0, "attendees": 1},
        },
    }
    update = _run(CheckerAgent().run(state, []))

    assert update == {"input_problems": ["backwards", "nowhere"]}
    assert CheckerAgent().owns == set()
    assert CalendarAgent().owns == {OVERLAP}
    assert RoomsAgent().owns == {CAPACITY}
