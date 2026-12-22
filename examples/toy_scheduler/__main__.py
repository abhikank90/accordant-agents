"""Run the toy scheduler on its demo meetings: ``python -m examples.toy_scheduler``."""

from __future__ import annotations

import asyncio
import copy

from examples.toy_scheduler.scheduler import DEMO_STATE, build_scheduler, effective_meetings


async def main() -> None:
    result = await build_scheduler().run(copy.deepcopy(DEMO_STATE), run_id="demo")
    print(f"rounds: {result.rounds}  converged: {result.lifecycle.converged}")
    for name, meeting in sorted(effective_meetings(result.final_state).items()):
        print(
            f"{name:<8} room={meeting['room']:<6} "
            f"{meeting['start']:>5.2f}-{meeting['end']:<5.2f} attendees={meeting['attendees']}"
        )


if __name__ == "__main__":
    asyncio.run(main())
