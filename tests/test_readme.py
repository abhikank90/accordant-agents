"""The README's usage block runs as written, with no model or key."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


def _usage_block(readme: str) -> str:
    section = readme.split("## Usage", 1)[1].split("\n## ", 1)[0]
    match = re.search(r"```python\n(.*?)```", section, re.DOTALL)
    assert match is not None, "the Usage section has no python block"
    return match.group(1)


def test_readme_usage_block_runs(capsys: pytest.CaptureFixture[str]) -> None:
    code = _usage_block((ROOT / "README.md").read_text(encoding="utf-8"))
    exec(compile(code, "README.md[usage]", "exec"), {"__name__": "__readme__"})
    out = capsys.readouterr().out
    assert out.strip() == "1000 1"
