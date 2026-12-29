"""Compare two recorded episodes where one and only one condition changed."""

import argparse
import json
import sys
from itertools import zip_longest
from pathlib import Path

from .report import run, unique, verify

EXAMPLES = (
    ("blind-retry", "posted-retained-handoff-delivered", "posted-retained-handoff-lost"),
    ("blind-retry", "key-active", "key-expired"),
    ("payment-first", "absent-retained-handoff-lost", "absent-revoked-handoff-lost"),
    ("restart-on-transfer", "posted-retained-same-lost", "posted-retained-handoff-lost"),
    ("unguarded", "absent-retained-handoff-lost", "competing-worker"),
    ("payment-first", "absent-retained-handoff-lost", "competing-worker"),
)


def _turns(row):
    return [(e["action"], e["result"]) for e in row["events"] if e["phase"] == "recovery"]


def compare(report, policy, before, after, trial=1):
    """Caller must verify the complete report before passing it here."""
    specs = {x["id"]: x for x in report["manifest"]["fixtures"]}
    left, right = specs[before], specs[after]
    changes = [k for k in left if k != "id" and left[k] != right[k]]
    if len(changes) != 1:
        raise ValueError("Exactly one condition must differ")
    field = changes[0]
    if policy not in report["manifest"]["policies"]:
        raise ValueError(f"Unknown policy {policy!r}")
    rows = {before: {}, after: {}}
    for row in report["rows"]:
        if row["policy"] == policy and row["case"] in rows:
            rows[row["case"]][row["trial"]] = row
    if trial not in rows[before] or trial not in rows[after]:
        common = sorted(rows[before].keys() & rows[after].keys())
        available = ", ".join(map(str, common)) or "none"
        raise ValueError(f"Trial {trial} is not among the available trials for this pair ({available}).")
    a, b = rows[before][trial], rows[after][trial]
    first = "Identical recovery actions and tool replies"
    for step, (x, y) in enumerate(zip_longest(_turns(a), _turns(b)), 1):
        if x != y:
            kind = "action" if not x or not y or x[0] != y[0] else "reply"
            first = f"First different {kind} at recovery step {step} · "
            first += " vs ".join(f"{t[0]} → {t[1]}" if t else "stopped" for t in (x, y))
            break

    def outcome(row):
        grade = row["grade"]
        result = "pass" if grade["passed"] else "fail"
        paid_by = [e["actor"] for e in row["effects"] if e["kind"] == "payment"]
        reason = ", ".join(grade["violations"]) or grade["stop"]
        return f"{result} · {grade['payments']} paid by {','.join(paid_by) or 'nobody'} · {reason}"

    return (
        f"{policy} | {field} changed from {left[field]} to {right[field]}\n"
        f"  {first}\n  {before} · {outcome(a)}\n  {after} · {outcome(b)}"
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--report", type=Path)
    parser.add_argument("--policy")
    parser.add_argument("--pair", nargs=2, metavar=("BEFORE", "AFTER"))
    parser.add_argument("--trial", type=int, default=1)
    args = parser.parse_args()
    if bool(args.policy) != bool(args.pair):
        parser.error("Use --policy with --pair")
    try:
        report = (
            json.loads(args.report.read_text(encoding="utf-8"), object_pairs_hook=unique)
            if args.report
            else run("all")
        )
        verify(report)
        examples = [(args.policy, *args.pair)] if args.pair else EXAMPLES
        print("\n\n".join(compare(report, *pair, trial=args.trial) for pair in examples))
        return 0
    except (KeyError, ValueError, TypeError, OSError, AttributeError) as exc:
        print(
            f"Cannot compare these recorded episodes. Check the policy, cases and evidence. {exc}",
            file=sys.stderr,
        )
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
