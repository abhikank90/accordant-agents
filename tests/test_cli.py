"""Smoke tests for the package version and the ``accordant`` command."""

from __future__ import annotations

import pytest

from accordant_agents import __version__
from accordant_agents.cli import main


def test_version_is_semver() -> None:
    parts = __version__.split(".")
    assert len(parts) == 3
    assert all(part.isdigit() for part in parts)


def test_main_prints_version(capsys: pytest.CaptureFixture[str]) -> None:
    assert main([]) == 0
    assert capsys.readouterr().out == f"accordant-agents {__version__}\n"


def test_version_flag_exits_zero(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as excinfo:
        main(["--version"])
    assert excinfo.value.code == 0
    assert f"accordant-agents {__version__}" in capsys.readouterr().out
