"""The package root exposes the documented public API."""

from __future__ import annotations

import subprocess
import sys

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
    assert __version__ == "0.1.1"


def test_importing_core_loads_no_provider_sdk() -> None:
    # Run in a fresh interpreter so modules loaded by other tests cannot hide a leak.
    code = (
        "import sys, accordant_agents, accordant_agents.otel, "
        "accordant_agents.adapters.anthropic_adapter, "
        "accordant_agents.adapters.openai_adapter, accordant_agents.adapters.langchain_adapter; "
        "leaked = {'anthropic', 'openai', 'langchain_core', 'opentelemetry'} & set(sys.modules); "
        "print(sorted(leaked))"
    )
    result = subprocess.run(
        [sys.executable, "-c", code], capture_output=True, text=True, check=True
    )
    assert result.stdout.strip() == "[]"
