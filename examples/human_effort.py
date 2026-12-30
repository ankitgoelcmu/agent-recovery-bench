"""Separate observed human effort from agent latency in a synthetic handoff.

Run with python -m examples.human_effort. All timestamps are elapsed seconds
from a common synthetic origin. JSON null means unknown, not zero. A decision
to escalate does not prove a human ever picked up or completed the request.
Cost is an independently measured USD amount, never inferred from durations.
Rows describe distinct handoffs, not cumulative totals: overlapping intervals
may concern different reviewers and must not be summed to infer elapsed time.
This offline diagnostic neither changes benchmark grading nor calls a provider.
"""

from dataclasses import dataclass
import json
from math import isfinite


@dataclass(frozen=True)
class Handoff:
    handoff_id: str
    queued_at_s: float | None = None
    picked_up_at_s: float | None = None
    finished_at_s: float | None = None
    agent_latency_s: float | None = None
    measured_cost_usd: float | None = None


def _measurement(value, name):
    if value is not None and (
        type(value) not in (int, float) or value < 0
        or (type(value) is float and not isfinite(value))
    ):
        raise ValueError(f'{name} must be a finite nonnegative number or None')


def _interval(start, end):
    return None if start is None or end is None else end - start


def describe_handoffs(handoffs):
    """Keep one evidence row per unique handoff, independently of other rows."""
    rows = []
    seen = set()
    for handoff in handoffs:
        if not isinstance(handoff.handoff_id, str) or not handoff.handoff_id.strip():
            raise ValueError('handoff_id must be a nonempty string')
        if handoff.handoff_id in seen:
            raise ValueError('duplicate handoff_id')
        seen.add(handoff.handoff_id)
        for name in ('queued_at_s', 'picked_up_at_s', 'finished_at_s',
                     'agent_latency_s', 'measured_cost_usd'):
            _measurement(getattr(handoff, name), name)
        known = [time for time in (handoff.queued_at_s, handoff.picked_up_at_s,
                                   handoff.finished_at_s) if time is not None]
        if known != sorted(known):
            raise ValueError('handoff timestamps must be in chronological order')
        rows.append({
            'handoff_id': handoff.handoff_id,
            'queue_wait_s': _interval(handoff.queued_at_s, handoff.picked_up_at_s),
            'human_handling_s': _interval(handoff.picked_up_at_s, handoff.finished_at_s),
            'agent_latency_s': handoff.agent_latency_s,
            'measured_cost_usd': handoff.measured_cost_usd,
        })
    return rows


def main():
    rows = describe_handoffs([
        Handoff('review-1', queued_at_s=0, picked_up_at_s=12,
                finished_at_s=32, agent_latency_s=5),
        Handoff('review-2', queued_at_s=32, picked_up_at_s=40,
                agent_latency_s=3),
    ])
    print(json.dumps(rows, indent=2, allow_nan=False))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
