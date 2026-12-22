"""Toy meeting scheduler: three agents, two rules, no model calls."""

from examples.toy_scheduler.scheduler import (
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

__all__ = [
    "CAPACITY",
    "OVERLAP",
    "CalendarAgent",
    "CheckerAgent",
    "RoomsAgent",
    "build_scheduler",
    "capacity_rule",
    "effective_meetings",
    "overlap_rule",
]
