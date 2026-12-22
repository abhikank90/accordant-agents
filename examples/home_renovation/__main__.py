"""Run the example: ``python -m examples.home_renovation --offline`` or live.

``--offline`` uses scripted replies and needs no API key. A live run needs the
``anthropic`` extra and ``EXAMPLE_MODEL`` set to a model name your account can use.
"""

from __future__ import annotations

import argparse
import asyncio
import sys

from examples.home_renovation.demo import run_demo, summarize


def main() -> int:
    parser = argparse.ArgumentParser(prog="examples.home_renovation")
    parser.add_argument("--offline", action="store_true", help="use scripted replies, no API key")
    args = parser.parse_args()
    try:
        result = asyncio.run(run_demo(offline=args.offline))
    except ValueError as exc:
        print(exc, file=sys.stderr)
        return 2
    print(summarize(result))
    return 0 if result.converged else 1


if __name__ == "__main__":
    raise SystemExit(main())
