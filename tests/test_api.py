"""The package root exposes the documented public API."""

from __future__ import annotations

import accordant_agents
from accordant_agents import (
    Agent,
    Conflict,
    Coordinator,
    LifecycleTracker,
    Mode,
    RunResult,
    __version__,
)


def test_public_names_are_importable_from_root() -> None:
    for name in accordant_agents.__all__:
        assert hasattr(accordant_agents, name), name


def test_root_exports_match_submodules() -> None:
    from accordant_agents.coordinator import Coordinator as InnerCoordinator

    assert Coordinator is InnerCoordinator
    assert Conflict.__module__ == "accordant_agents.conflicts"
    assert Agent.__module__ == "accordant_agents.agents"
    assert Mode.TARGETED.value == "targeted"
    assert RunResult.__module__ == "accordant_agents.coordinator"
    assert LifecycleTracker.__module__ == "accordant_agents.lifecycle"


def test_version_is_exported() -> None:
    assert __version__ == "0.1.0"
