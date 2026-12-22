"""Run the example: ``python -m examples.video_production --offline`` or live.

``--offline`` uses scripted replies and needs no API key. A live run needs the
``anthropic`` extra and ``EXAMPLE_MODEL`` set to a model name your account can use.
"""

from __future__ import annotations

import argparse
import asyncio
import sys

from examples._shared import live_registry
from examples.video_production.offline import (
    DEMO_ALLOWANCE_USD,
    DEMO_BRIEF,
    DEMO_FEES_USD,
    offline_registry,
)
from examples.video_production.pipeline import plan_production

MODEL_NAMES = ("script", "budget", "shots")


async def _run(offline: bool) -> int:
    registry = offline_registry() if offline else live_registry(MODEL_NAMES)
    result = await plan_production(
        DEMO_BRIEF,
        registry=registry,
        location_fees_usd=DEMO_FEES_USD,
        location_allowance_usd=DEMO_ALLOWANCE_USD,
    )
    print(f"scenes: {[s['id'] for s in result.script['scenes']]}")
    print(f"location overrides: {result.location_overrides}")
    for shot in result.shots:
        print(
            f"  {shot['scene_id']:<8} day {shot['day']}  {shot['minutes']} min  "
            f"script revision {shot['based_on_revision']}"
        )
    print(f"rounds: {result.rounds}  converged: {result.converged}")
    return 0 if result.converged else 1


def main() -> int:
    parser = argparse.ArgumentParser(prog="examples.video_production")
    parser.add_argument("--offline", action="store_true", help="use scripted replies, no API key")
    args = parser.parse_args()
    try:
        return asyncio.run(_run(args.offline))
    except ValueError as exc:
        print(exc, file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
