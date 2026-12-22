"""Run the example: ``python -m examples.incident_response --offline`` or live.

``--offline`` uses scripted replies and needs no API key. A live run needs the
``anthropic`` extra and ``EXAMPLE_MODEL`` set to a model name your account can use.
"""

from __future__ import annotations

import argparse
import asyncio
import sys

from examples._shared import live_registry
from examples.incident_response.offline import (
    DEMO_FROZEN,
    DEMO_PROMISE_MINUTES,
    DEMO_REPORT,
    offline_registry,
)
from examples.incident_response.pipeline import handle_incident

MODEL_NAMES = ("triage", "planner", "writer")


async def _run(offline: bool) -> int:
    registry = offline_registry() if offline else live_registry(MODEL_NAMES)
    result = await handle_incident(
        DEMO_REPORT,
        registry=registry,
        frozen_services=DEMO_FROZEN,
        update_promise_minutes=DEMO_PROMISE_MINUTES,
    )
    print(f"triage: {result.triage}")
    print(f"fix: {result.fix}")
    print(f"status: {result.status}")
    print(f"rounds: {result.rounds}  converged: {result.converged}")
    return 0 if result.converged else 1


def main() -> int:
    parser = argparse.ArgumentParser(prog="examples.incident_response")
    parser.add_argument("--offline", action="store_true", help="use scripted replies, no API key")
    args = parser.parse_args()
    try:
        return asyncio.run(_run(args.offline))
    except ValueError as exc:
        print(exc, file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
