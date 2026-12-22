"""Command-line entry points of the model-driven examples."""

from __future__ import annotations

import importlib

import pytest
from examples._shared import live_registry

EXAMPLES = ("incident_response", "video_production", "home_renovation")


@pytest.mark.parametrize("name", EXAMPLES)
def test_offline_run_converges_and_prints_a_summary(
    name: str, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    module = importlib.import_module(f"examples.{name}.__main__")
    monkeypatch.setattr("sys.argv", [name, "--offline"])

    assert module.main() == 0
    out = capsys.readouterr().out
    assert "converged: True" in out


@pytest.mark.parametrize("name", EXAMPLES)
def test_live_run_without_a_model_name_fails_clearly(
    name: str, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    module = importlib.import_module(f"examples.{name}.__main__")
    monkeypatch.setattr("sys.argv", [name])
    monkeypatch.delenv("EXAMPLE_MODEL", raising=False)

    assert module.main() == 2
    assert "EXAMPLE_MODEL" in capsys.readouterr().err


def test_live_registry_requires_the_model_name(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("EXAMPLE_MODEL", "   ")
    with pytest.raises(ValueError, match="EXAMPLE_MODEL"):
        live_registry(["a"])
