"""Toy meeting scheduler.

Meetings sit in rooms with a start and end time (hours as floats). Two rules check
the state each round:

- ``overlap``: two meetings in one room share time.
- ``capacity``: a meeting has more attendees than its room seats.

Three agents resolve them. ``CalendarAgent`` owns ``overlap`` and moves the later
meeting to start when the earlier one ends. ``RoomsAgent`` owns ``capacity`` and
moves the meeting to the smallest room that seats it. ``CheckerAgent`` owns no
constraint; in round 1 it reports meetings that end before they start or use an
unknown room.

Agents never write the same key. Calendar changes go to ``schedule`` and room
changes go to ``assignments``, so concurrent updates in one round cannot overwrite
each other.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

from accordant_agents import Conflict, Coordinator, EventBus, Message, Mode, Rule

OVERLAP = "overlap"
CAPACITY = "capacity"


def effective_meetings(state: Mapping[str, Any]) -> dict[str, dict[str, Any]]:
    """Meetings with the calendar and room overrides applied."""
    schedule: Mapping[str, Mapping[str, Any]] = state.get("schedule", {})
    assignments: Mapping[str, str] = state.get("assignments", {})
    result: dict[str, dict[str, Any]] = {}
    for name, base in state.get("meetings", {}).items():
        record = dict(base)
        record.update(schedule.get(name, {}))
        if name in assignments:
            record["room"] = assignments[name]
        result[name] = record
    return result


def overlap_rule(state: Mapping[str, Any]) -> list[Conflict]:
    """Flags every pair of meetings that share a room and overlap in time."""
    by_room: dict[str, list[tuple[str, dict[str, Any]]]] = {}
    for name, meeting in effective_meetings(state).items():
        by_room.setdefault(meeting["room"], []).append((name, meeting))

    conflicts: list[Conflict] = []
    for room, items in sorted(by_room.items()):
        items.sort(key=lambda item: (item[1]["start"], item[0]))
        for i, (first, first_meeting) in enumerate(items):
            for second, second_meeting in items[i + 1 :]:
                if second_meeting["start"] >= first_meeting["end"]:
                    break
                conflicts.append(
                    Conflict(type=OVERLAP, agents=(first, second), evidence={"room": room})
                )
    return conflicts


def capacity_rule(state: Mapping[str, Any]) -> list[Conflict]:
    """Flags meetings with more attendees than their room seats."""
    rooms: Mapping[str, int] = state.get("rooms", {})
    conflicts: list[Conflict] = []
    for name, meeting in effective_meetings(state).items():
        capacity = rooms.get(meeting["room"])
        if capacity is not None and meeting["attendees"] > capacity:
            conflicts.append(
                Conflict(
                    type=CAPACITY,
                    agents=(name,),
                    evidence={
                        "room": meeting["room"],
                        "capacity": capacity,
                        "attendees": meeting["attendees"],
                    },
                )
            )
    return conflicts


class CalendarAgent:
    """Owns ``overlap``: pushes the later meeting to start when the earlier one ends."""

    name = "calendar"

    @property
    def owns(self) -> set[str]:
        return {OVERLAP}

    async def run(self, state: Mapping[str, Any], inbox: Sequence[Message]) -> Mapping[str, Any]:
        schedule: dict[str, dict[str, Any]] = {
            key: dict(value) for key, value in state.get("schedule", {}).items()
        }
        current = effective_meetings(state)
        changed = False
        for message in inbox:
            if message.data.get("type") != OVERLAP:
                continue  # full_rerun and broadcast deliver every conflict to every agent
            names = sorted(message.data["agents"], key=lambda n: (current[n]["start"], n))
            first, second = names[0], names[1]
            earlier, later = current[first], current[second]
            if later["start"] >= earlier["end"]:
                continue  # already resolved by an earlier message in this inbox
            duration = later["end"] - later["start"]
            moved = {"start": earlier["end"], "end": earlier["end"] + duration}
            schedule[second] = moved
            current[second] = {**later, **moved}
            changed = True
        return {"schedule": schedule} if changed else {}


class RoomsAgent:
    """Owns ``capacity``: moves the meeting to the smallest room that seats it."""

    name = "rooms"

    @property
    def owns(self) -> set[str]:
        return {CAPACITY}

    async def run(self, state: Mapping[str, Any], inbox: Sequence[Message]) -> Mapping[str, Any]:
        assignments: dict[str, str] = dict(state.get("assignments", {}))
        rooms: Mapping[str, int] = state.get("rooms", {})
        current = effective_meetings(state)
        changed = False
        for message in inbox:
            if message.data.get("type") != CAPACITY:
                continue
            name = message.data["agents"][0]
            attendees = current[name]["attendees"]
            fits = sorted(
                (capacity, room)
                for room, capacity in rooms.items()
                if capacity >= attendees and room != current[name]["room"]
            )
            if fits:
                assignments[name] = fits[0][1]
                current[name] = {**current[name], "room": fits[0][1]}
                changed = True
        return {"assignments": assignments} if changed else {}


class CheckerAgent:
    """Owns no constraint. Reports bad input in round 1 and never re-runs."""

    name = "checker"

    @property
    def owns(self) -> set[str]:
        return set()

    async def run(self, state: Mapping[str, Any], inbox: Sequence[Message]) -> Mapping[str, Any]:
        rooms: Mapping[str, int] = state.get("rooms", {})
        problems = [
            name
            for name, meeting in state.get("meetings", {}).items()
            if meeting["end"] <= meeting["start"] or meeting["room"] not in rooms
        ]
        return {"input_problems": sorted(problems)}


def build_scheduler(
    *, bus: EventBus | None = None, mode: Mode | str = Mode.TARGETED
) -> Coordinator:
    """Coordinator with the three agents and the two rules."""
    rules: dict[str, Sequence[Rule]] = {OVERLAP: [overlap_rule], CAPACITY: [capacity_rule]}
    return Coordinator(
        [CalendarAgent(), RoomsAgent(), CheckerAgent()],
        rules,
        mode=mode,
        bus=bus,
    )


DEMO_STATE: dict[str, Any] = {
    "rooms": {"blue": 4, "green": 10},
    "meetings": {
        "standup": {"room": "blue", "start": 9.0, "end": 10.0, "attendees": 3},
        "design": {"room": "blue", "start": 9.5, "end": 11.0, "attendees": 4},
        "review": {"room": "blue", "start": 11.0, "end": 12.0, "attendees": 8},
    },
}
