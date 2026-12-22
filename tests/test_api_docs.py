"""The committed API reference matches what the generator produces from the docstrings."""

from __future__ import annotations

import importlib.util
from pathlib import Path
from types import ModuleType

ROOT = Path(__file__).resolve().parents[1]


def _load_generator() -> ModuleType:
    path = ROOT / "scripts" / "build_api_docs.py"
    spec = importlib.util.spec_from_file_location("build_api_docs", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_api_reference_matches_docstrings() -> None:
    generator = _load_generator()
    committed = (ROOT / "docs" / "api.md").read_text(encoding="utf-8")
    assert committed == generator.render(), (
        "docs/api.md is out of date; run `python scripts/build_api_docs.py`"
    )
