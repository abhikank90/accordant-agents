"""Command-line entry point for accordant-agents."""

from __future__ import annotations

import argparse
from collections.abc import Sequence

from accordant_agents import __version__


def build_parser() -> argparse.ArgumentParser:
    """Build the argument parser for the ``accordant`` command."""
    parser = argparse.ArgumentParser(
        prog="accordant",
        description="Deterministic multi-agent coordination for Python.",
    )
    parser.add_argument(
        "--version",
        action="version",
        version=f"accordant-agents {__version__}",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """Run the ``accordant`` command and return a process exit code."""
    parser = build_parser()
    parser.parse_args(argv)
    print(f"accordant-agents {__version__}")
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
