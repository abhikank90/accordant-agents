"""Plan a trip: ``python -m examples.travel [--offline] ["<trip request with a budget>"]``.

``--offline`` uses scripted replies and needs no API key. A live run needs the
``anthropic`` extra and ``EXAMPLE_MODEL`` set to a model name your account can use.
Inventory comes from the bundled synthetic ``sample_inventory.json``.
"""

from __future__ import annotations

import argparse
import asyncio
import sys

from examples.travel.demo import run_demo, summarize
from examples.travel.offline import DEMO_QUERY


def main() -> int:
    parser = argparse.ArgumentParser(prog="examples.travel")
    parser.add_argument("query", nargs="?", default=DEMO_QUERY)
    parser.add_argument("--offline", action="store_true", help="use scripted replies, no API key")
    args = parser.parse_args()
    try:
        plan = asyncio.run(run_demo(offline=args.offline, query=args.query))
    except ValueError as exc:
        print(exc, file=sys.stderr)
        return 2
    print(summarize(plan))
    return 0 if plan.converged else 1


if __name__ == "__main__":
    raise SystemExit(main())
