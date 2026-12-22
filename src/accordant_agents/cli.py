"""Command-line entry point for accordant-agents.

``accordant --version`` prints the version. ``accordant run <example>`` runs one of the
bundled examples and prints its event trace, then a summary. Examples run offline with
scripted replies unless ``--live`` is given. The examples live in the source repository,
not in the installed package, so run the command from a checkout's root.
"""

from __future__ import annotations

import argparse
import asyncio
import importlib
import sys
from collections.abc import Callable, Coroutine, Sequence
from pathlib import Path
from types import ModuleType
from typing import Any, Protocol, cast

from accordant_agents import __version__
from accordant_agents.events import Event, EventBus

EXAMPLES: dict[str, str] = {
    "incident_response": "examples.incident_response.demo",
    "video_production": "examples.video_production.demo",
    "travel": "examples.travel.demo",
    "home_renovation": "examples.home_renovation.demo",
}


class _DemoModule(Protocol):
    def run_demo(self, *, offline: bool, bus: EventBus) -> Coroutine[Any, Any, Any]: ...

    def summarize(self, result: Any) -> str: ...


class TraceSink:
    """Writes one line per event: kind, round, agent, constraint type, fingerprint prefix."""

    def __init__(self, write: Callable[[str], None]) -> None:
        self._write = write

    def handle(self, event: Event) -> None:
        parts = [f"{event.kind.value:<22}"]
        if event.round is not None:
            parts.append(f"round={event.round}")
        if event.agent is not None:
            parts.append(f"agent={event.agent}")
        if event.constraint_type is not None:
            parts.append(f"type={event.constraint_type}")
        if event.fingerprint is not None:
            parts.append(f"fingerprint={event.fingerprint[:8]}")
        self._write(" ".join(parts))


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
    commands = parser.add_subparsers(dest="command")
    run = commands.add_parser("run", help="run a bundled example and print its event trace")
    run.add_argument("example", help=f"one of: {', '.join(EXAMPLES)}")
    mode = run.add_mutually_exclusive_group()
    mode.add_argument(
        "--offline",
        action="store_true",
        help="use scripted replies, no API key (the default)",
    )
    mode.add_argument(
        "--live",
        action="store_true",
        help="call live models (needs the anthropic extra and EXAMPLE_MODEL)",
    )
    return parser


def _example_name(raw: str) -> str:
    """Accept ``incident_response`` or ``examples/incident_response``."""
    name = raw.strip().rstrip("/")
    if name.startswith("examples/"):
        name = name[len("examples/") :]
    return name


def _import_demo(module_name: str) -> ModuleType:
    try:
        return importlib.import_module(module_name)
    except ImportError:
        # Console scripts do not put the working directory on sys.path. Add it so a
        # command run from a checkout's root can find the examples package.
        cwd = str(Path.cwd())
        if cwd not in sys.path:
            sys.path.insert(0, cwd)
            return importlib.import_module(module_name)
        raise


def run_example(
    raw_name: str,
    *,
    live: bool,
    write: Callable[[str], None],
    err: Callable[[str], None],
) -> int:
    """Run one example, writing its trace to ``write``. Return a process exit code."""
    name = _example_name(raw_name)
    if name not in EXAMPLES:
        err(f"unknown example {raw_name!r}; choose one of: {', '.join(EXAMPLES)}")
        return 2
    try:
        module = cast(_DemoModule, _import_demo(EXAMPLES[name]))
    except ImportError:
        err("the examples are not installed; run this command from the repository root")
        return 2

    mode = "live" if live else "offline"
    write(f"running {name} ({mode})")
    bus = EventBus([TraceSink(write)])
    try:
        result: Any = asyncio.run(module.run_demo(offline=not live, bus=bus))
    except ValueError as exc:
        err(str(exc))
        return 2
    write(module.summarize(result))
    converged = bool(getattr(result, "converged", True))
    return 0 if converged else 1


def main(argv: Sequence[str] | None = None) -> int:
    """Run the ``accordant`` command and return a process exit code."""
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.command == "run":
        return run_example(
            args.example,
            live=args.live,
            write=lambda line: print(line),
            err=lambda line: print(line, file=sys.stderr),
        )
    print(f"accordant-agents {__version__}")
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
