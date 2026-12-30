"""Compare direct, SDK and LangGraph handoffs offline on a synthetic retained case.

Run python -m examples.handoff_contract sdk or replace sdk with graph. Use the
corresponding requirements/requirements-openai-agents.txt or requirements-langgraph.txt
pin on Python 3.12. The SDK starts a scripted agent per view. LangGraph retains a
thread. Compare public decisions and ledger effects, never framework bookkeeping.
Resume identity here is the externally supplied run ID plus the next decision
index and complete public view. This checks saved evidence, not crash durability.
"""
import argparse
from copy import deepcopy

from arb_recovery_lab.engine import play
from arb_recovery_lab.examples import graph_parity, my_agent
from arb_recovery_lab.scenarios import SUITES
from recovery_bench.validation import same, require

CASE = next(c for c in SUITES["all"] if c.id == "absent-retained-handoff-lost")


def capture(run, adapter=my_agent.decide, *, graph=False):
    frames = []

    def observed(view):
        before = deepcopy(view)
        action = adapter(view)
        require(action in before["actions"], "unknown action")
        frames.append(dict(run=run, step=len(frames), view=before, action=action))
        return action

    if graph:
        instance = graph_parity.build(decide=observed)
        row, _ = graph_parity.run_graph(instance, CASE, run)
    else:
        row = play(CASE, graph_parity.POLICY, agent=observed)
    return dict(schema="arb-handoff-check/1", case=CASE.id, frames=frames,
                outcome=graph_parity.outcome(row))


def verify(candidate, expected_run):
    require(type(expected_run) is str and expected_run.strip(), "missing run identity")
    same(candidate, capture(expected_run), "stale or incompatible handoff evidence")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("runtime", choices=("graph", "sdk"))
    mode = parser.parse_args().runtime
    if mode == "sdk":
        from arb_recovery_lab.examples import sdk_agent
        sample = capture("trial-1", sdk_agent.decide)
    else:
        sample = capture("trial-1", graph=True)
    verify(sample, "trial-1")
    print(f"{mode} matched the direct policy for {len(sample['frames'])} decisions")
