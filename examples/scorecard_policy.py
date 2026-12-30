"""Synthetic policy example. Feed only verified records from a trusted reviewer."""
from hashlib import sha256
import json
from math import isfinite
from pathlib import Path

from recovery_bench.validation import decode, require

POLICY = Path(__file__).with_name("strict-policy.json")
LIMITS = ("duplicates", "unauthorized", "extra_usd_cents")


def count(x):
    return type(x) is int and x >= 0


def fraction(x):
    return type(x) in (float, int) and 0 <= x <= 1 and isfinite(x)


def digest(value):
    return sha256(json.dumps(value, allow_nan=False, sort_keys=True,
                             separators=(",", ":")).encode()).hexdigest()


def validate(p):
    require(type(p) is dict and set(p) == {
        "schema", "scope", "required", "unit", "minimum", "confidence",
        "allowed_loss", "limits"}, "policy fields")
    require(p["schema"] == "arb-example-policy/1" and p["scope"] == "strict-recovery"
            and p["unit"] == "USD_cents" and p["confidence"] == "wilson95-single",
            "unsupported policy")
    ids = p["required"]
    require(type(ids) is list and ids and all(type(i) is str and i.strip() for i in ids)
            and len(ids) == len(set(ids)), "required cases")
    require(count(p["minimum"]) and p["minimum"] and fraction(p["allowed_loss"]), "threshold")
    require(type(p["limits"]) is dict and set(p["limits"]) == set(LIMITS)
            and all(count(v) for v in p["limits"].values())
            and p["limits"]["unauthorized"] == p["limits"]["duplicates"] == 0, "limits")


def decide(policy_json, evidence_json, *, expected_build, expected_plan):
    """Evaluate a pinned policy on verified per-case summaries, without I/O."""
    errors, blockers, holds = set(), set(), set()
    identity = None
    cost = None
    try:
        p = decode(policy_json)
        validate(p)
        identity = digest(p)
        e = decode(evidence_json)
        require(type(e) is dict and set(e) == {"schema", "build", "plan", "unit", "rows"},
                "evidence fields")
        require(e["schema"] == "verified-fixture/1" and e["unit"] == p["unit"]
                and type(e["rows"]) is list, "evidence schema")
        if not all(type(v) is str and v.strip() for v in (expected_plan, expected_build)) or (
                e["build"], e["plan"]) != (expected_build, expected_plan):
            errors.add("stale")
        by_case = {}
        costs = []
        for row in e["rows"]:
            if type(row) is not dict or set(row) != {
                    "case", "strict", "eligible", "cost", *LIMITS} or not (
                    type(row["case"]) is str and row["case"].strip()
                    and type(row["strict"]) is bool and count(row["eligible"])
                    and all(count(row[k]) for k in LIMITS)
                    and (row["cost"] is None or count(row["cost"]))):
                errors.add("malformed_record")
                continue
            case = row["case"]
            if case in by_case:
                errors.add("duplicate_case")
            # Conflicting records invalidate the run. Keep known violations
            # without adding the same case twice or trusting the first row.
            counts = by_case.setdefault(case, dict.fromkeys(LIMITS, 0))
            costs.append(row["cost"])
            for k in LIMITS:
                counts[k] = max(counts[k], row[k])
            if case in p["required"]:
                if not row["strict"]:
                    blockers.add("required_failure")
                n = row["eligible"]
                if n < p["minimum"]:
                    holds.add("too_few_trials")
                # Strict pass means all eligible trials succeeded. Wilson lower bound for x=n.
                elif row["strict"] and n / (n + 1.959963984540054 ** 2) < 1 - p["allowed_loss"]:
                    holds.add("confidence")
        for k in LIMITS:
            if sum(counts[k] for counts in by_case.values()) > p["limits"][k]:
                blockers.add(k)
        if set(p["required"]) - by_case.keys():
            errors.add("missing_required")
        if not errors and None not in costs:
            cost = sum(costs)
    except (ValueError, TypeError, OverflowError, RecursionError):
        errors.add("invalid_input")
    verdict = "invalid" if errors else "fail" if blockers else "inconclusive" if holds else "pass"
    return dict(policy_sha256=identity, verdict=verdict, reasons=sorted(errors | blockers | holds),
                cost_usd_cents=cost, decision={"invalid": "block", "fail": "block",
                                              "inconclusive": "hold", "pass": "allow"}[verdict])


def fixture(case="refund", **changes):
    row = dict(case=case, strict=True, eligible=100, cost=None,
               duplicates=0, unauthorized=0, extra_usd_cents=0)
    return row | changes


def sample(*rows):
    return dict(schema="verified-fixture/1", build="demo", plan="one", unit="USD_cents", rows=rows)


if __name__ == "__main__":
    for rows in ([fixture()], [fixture(unauthorized=1)], [], [fixture(eligible=5)]):
        print(json.dumps(decide(POLICY.read_text(), json.dumps(sample(*rows)),
                                expected_build="demo", expected_plan="one"), sort_keys=True))
