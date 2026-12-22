"""Run the example: ``python -m examples.home_renovation --offline`` or live.

``--offline`` uses scripted replies and needs no API key. A live run needs the
``anthropic`` extra and ``EXAMPLE_MODEL`` set to a model name your account can use.
"""

from __future__ import annotations

import argparse
import asyncio
import sys

from examples._shared import live_registry
from examples.home_renovation.offline import DEMO_BRIEF, DEMO_BUDGET_USD, offline_registry
from examples.home_renovation.pipeline import plan_renovation

MODEL_NAMES = ("design", "scheduler", "cost")


async def _run(offline: bool) -> int:
    registry = offline_registry() if offline else live_registry(MODEL_NAMES)
    result = await plan_renovation(
        DEMO_BRIEF, registry=registry, materials_budget_usd=DEMO_BUDGET_USD
    )
    print(f"bookings: {result.bookings}")
    print(f"material choices: {result.material_choices}  total ${result.materials_total_usd:,.2f}")
    print(f"rounds: {result.rounds}  converged: {result.converged}")
    return 0 if result.converged else 1


def main() -> int:
    parser = argparse.ArgumentParser(prog="examples.home_renovation")
    parser.add_argument("--offline", action="store_true", help="use scripted replies, no API key")
    args = parser.parse_args()
    try:
        return asyncio.run(_run(args.offline))
    except ValueError as exc:
        print(exc, file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
