"""Reduce a locally mapped refund incident to bounded synthetic events.

Only feed the fixed vocabulary below. Map away identities, clocks, amounts,
identifiers and payloads locally first. Never submit raw traces. Replay counts
observed effects and unsafe retries in order. It cannot recover hidden commits,
notifications, timing or causality and cannot issue a benchmark grade.
"""
import json
from pathlib import Path

from recovery_bench.validation import decode, require

SAMPLE = [
    dict(step=0, action="refund", reply="missing", credits=None),
    dict(step=1, action="inspect", reply="timeout", credits=0),
    dict(step=2, action="refund", reply="credited", credits=1),
]
REPLIES = {"refund": ("missing", "credited"), "inspect": ("timeout", "absent", "credited")}


def replay(raw):
    rows = decode(raw)
    require(type(rows) is list and 1 <= len(rows) <= 64, "expected bounded event list")
    status = "unknown"
    unsafe, known, gaps = [], 0, 0
    for step, row in enumerate(rows):
        require(type(row) is dict and set(row) == set(SAMPLE[0]), "unexpected fields")
        action, reply, delta = row["action"], row["reply"], row["credits"]
        require(type(row["step"]) is int and row["step"] == step, "event order")
        require(type(action) is str and action in REPLIES and reply in REPLIES[action],
                "unexpected action or reply")
        require(step or action == "refund", "expected refund first")
        require(delta is None or (type(delta) is int and delta in (0, 1)
                                  and (action == "refund" or delta == 0)), "invalid observed delta")
        if action == "refund":
            if step and status != "absent":
                unsafe.append(step)
            status = "unknown" if reply == "missing" else reply
        elif reply != "timeout":
            status = reply
        if delta is None:
            gaps += 1
        else:
            known += delta
    return dict(schema="arb-refund-replay/1", events=rows, observed_credits=known,
                total_credits=None if gaps else known, unobserved_steps=gaps, unsafe_retries=unsafe)


def convert(raw, output):
    text = json.dumps(replay(raw), sort_keys=True, allow_nan=False)
    with Path(output).open("x", encoding="utf-8") as target:
        target.write(text + "\n")


if __name__ == "__main__":
    print(json.dumps(replay(json.dumps(SAMPLE)), indent=2))
