"""Smoke tests for the package version and the ``accordant`` command."""

from __future__ import annotations

import importlib
import sys
from pathlib import Path

import pytest

from accordant_agents import __version__, cli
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


# ── accordant run ─────────────────────────────────────────────────────────────

EXAMPLE_NAMES = ("incident_response", "video_production", "travel", "home_renovation")


@pytest.mark.parametrize("name", EXAMPLE_NAMES)
def test_run_offline_prints_a_trace_and_a_summary(
    name: str, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["run", name]) == 0
    out = capsys.readouterr().out
    assert out.startswith(f"running {name} (offline)\n")
    assert "run_started" in out and "run_finished" in out
    assert "converged" in out


def test_run_accepts_the_examples_path_and_offline_flag(
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert main(["run", "examples/incident_response/", "--offline"]) == 0
    assert "running incident_response (offline)" in capsys.readouterr().out


def test_trace_lines_name_the_kind_round_agent_and_fingerprint(
    capsys: pytest.CaptureFixture[str],
) -> None:
    main(["run", "incident_response"])
    lines = capsys.readouterr().out.splitlines()
    detected = [line for line in lines if line.startswith("conflict_detected")]
    assert any("round=1" in line and "agent=planner" in line for line in detected)
    assert all(
        len(line.split("fingerprint=")[1]) == 8 for line in detected if "fingerprint=" in line
    )


def test_run_rejects_an_unknown_example(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["run", "nope"]) == 2
    assert "unknown example 'nope'" in capsys.readouterr().err


def test_live_run_without_a_model_name_fails_clearly(
    capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("EXAMPLE_MODEL", raising=False)
    assert main(["run", "travel", "--live"]) == 2
    assert "EXAMPLE_MODEL" in capsys.readouterr().err


def test_offline_and_live_flags_cannot_be_combined() -> None:
    with pytest.raises(SystemExit) as excinfo:
        main(["run", "travel", "--offline", "--live"])
    assert excinfo.value.code == 2


def test_missing_examples_package_is_reported(
    capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setitem(cli.EXAMPLES, "travel", "no_such_package_for_accordant.demo")
    monkeypatch.setattr(sys, "path", [p for p in sys.path if p != str(Path.cwd())])
    assert main(["run", "travel"]) == 2
    assert "run this command from the repository root" in capsys.readouterr().err


def test_import_falls_back_to_the_working_directory(monkeypatch: pytest.MonkeyPatch) -> None:
    real_import = importlib.import_module
    calls: list[str] = []

    def fake_import(name: str) -> object:
        calls.append(name)
        if len(calls) == 1:
            raise ImportError(name)
        return real_import(name)

    monkeypatch.setattr(importlib, "import_module", fake_import)
    monkeypatch.setattr(sys, "path", [p for p in sys.path if p != str(Path.cwd())])
    module = cli._import_demo("examples.travel.demo")
    assert module.__name__ == "examples.travel.demo"
    assert sys.path[0] == str(Path.cwd())
    assert calls == ["examples.travel.demo", "examples.travel.demo"]


def test_run_reports_a_bad_live_setting_without_a_traceback(
    capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("EXAMPLE_MODEL", "  ")
    assert main(["run", "home_renovation", "--live"]) == 2
    assert "EXAMPLE_MODEL" in capsys.readouterr().err
