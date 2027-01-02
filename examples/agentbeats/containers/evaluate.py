"""The evaluator's container: the retained pair against both policies, then against each faulty participant.

The results go to standard output as JSON, without addresses, times and identifiers, so two runs are equal.
"""

import asyncio
import json
import sys
from contextlib import asynccontextmanager

from arb_recovery_lab.examples.agent_pair import PAIR
from examples.agentbeats.evaluator import compare, play_remote

AGENTS = {"payment-first": "http://safe:8000/", "blind-retry": "http://blind-retry:8000/"}
FAULTS = ("delayed", "dropped", "duplicate", "conflicting", "malformed")


@asynccontextmanager
async def container(policy, timeout):
    yield AGENTS[policy]


async def faults(url, timeout):
    runs = []
    for fault in FAULTS:
        for case in PAIR:
            result = await play_remote(case, f"{url}{fault}/", fault, timeout)
            payments = sum(effect["kind"] == "payment" for effect in result["effects"])
            runs.append(dict(fault=fault, case=case.id, completion=result["completion"], reason=result["reason"],
                             actions=result["actions"], payments_added=payments - (case.prior == "posted")))
    return runs


async def evaluate():
    return dict(runs=await compare(2, 10, container), faults=await faults("http://faulty:8000/", 3))


if __name__ == "__main__":
    json.dump(asyncio.run(evaluate()), sys.stdout, indent=2)
    print()
