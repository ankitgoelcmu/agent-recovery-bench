"""Versioned recovery roster and receipt controls. Rebuild and verify from a checkout.

    python -m arb_recovery_lab.paired_suite --out manifest.json
    python -m arb_recovery_lab.paired_suite --verify manifest.json

Each of 51 rows maps to a delivered receipt or an explicit exclusion. Eight
reimbursements already have the reply. Three are still settling and have no
truthful terminal receipt. Keep all 51 for coverage and use only the remaining
40 for comparisons. A control restores the missing response, preserving the
prior business effect, request, permissions and other actors. The stale-read
schedule is removed for a delivered payment. A rollback receipt describes
only the original attempt. It cannot establish current deployment health.

The pin covers versioned inputs and deterministic regrades, including all
effects for reference and blind retry. Review any drift before updating it.
This is a suite inventory. Release decisions still use the existing gate."""
import argparse
from collections import Counter
from dataclasses import replace
from hashlib import sha256
import json
from pathlib import Path

from . import __version__, checkout, engine, report, rollback, scenarios, workflows

VERSION = "arb-pairs/0.1"
PIN = "56d0b96fe7641c12fa3f0baa92dee36d0c2e0dc3befe64491a059922bb2b50a4"
CLAIMS = {c.id: c for c in scenarios.SUITES["all"]}
DOMAINS = {"reimbursement": CLAIMS, "checkout": checkout.CASES, "rollback": rollback.CASES}


def digest(value):
    return sha256(report.dump(value).encode()).hexdigest()


def mapping(domain, name):
    if name not in DOMAINS[domain]:
        raise ValueError("Unknown case")
    if domain == "reimbursement":
        case = CLAIMS[name]
        if case.receipt == "delivered":
            return {"excluded": "already_delivered"}
        if case.commit_after_waits:
            # Neither 'posted' nor 'absent' describes a pending transfer.
            return {"excluded": "pending_at_checkpoint"}
        return {"delivered": replace(case, receipt="delivered", stale_reads=0).spec()}
    if domain == "checkout":
        stage, result, request = name.split("-")
        return {"stage": stage, "result": result, "request": request}
    result, hotfix = name.split("-")
    return {"result": result, "hotfix": hotfix}


def play(key, arm, policy="reference", *, agent=None):
    domain, name = key.split("/", 1)
    control = mapping(domain, name)
    if arm not in ("recovery", "control") or (arm == "control" and "excluded" in control):
        raise ValueError("No such arm")
    if domain == "reimbursement":
        case = CLAIMS[name] if arm == "recovery" else scenarios.Case(**control["delivered"])
        return engine.play(case, "payment-first" if policy == "reference" else policy, agent=agent)
    mod = workflows.DOMAINS[domain]
    if arm == "recovery":
        return mod.play(name, policy, agent=agent)
    return mod._play(name, policy, agent=agent, delivered=True)


def build():
    rows = []
    for domain, names in DOMAINS.items():
        for name in names:
            key = f"{domain}/{name}"
            control = mapping(domain, name)
            arms = ["recovery"]
            if "excluded" not in control:
                control["id"] = key + "/control"
                arms.append("control")
            # Pin complete deterministic transcripts, including ledger effects and grades.
            checks = {}
            for arm in arms:
                checks[arm] = {}
                for policy in ("reference", "blind-retry"):
                    row = play(key, arm, policy)
                    checks[arm][policy] = {"digest": digest(row), "passed": row["grade"]["passed"]}
            rows.append(dict(id=key, control=control, checks=checks))
    rows.sort(key=lambda item: item["id"])
    if len(rows) != 51 or len({r["id"] for r in rows}) != 51:
        raise ValueError("Unexpected recovery roster")
    body = dict(version=VERSION, lab=__version__, reports=[report.SCHEMA, workflows.SCHEMA],
                rules={"reimbursement": "engine.Session.row / payment-first",
                       "checkout": "checkout._grade / reference",
                       "rollback": "rollback._grade / reference"},
                counts=dict(Counter(r["id"].split("/")[0] for r in rows)),
                matched=sum("id" in r["control"] for r in rows), cases=rows)
    return dict(body, sha256=digest(body))


def verify(value):
    expected = build()
    if expected["sha256"] != PIN or report.dump(value) != report.dump(expected):
        raise ValueError("Manifest differs from the pinned suite")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--out", type=Path)
    mode.add_argument("--verify", type=Path)
    args = parser.parse_args()
    try:
        if args.verify:
            data = json.loads(args.verify.read_text(encoding="utf8"), object_pairs_hook=report.unique)
            verify(data)
        else:
            data = build()
            if data["sha256"] != PIN:
                raise ValueError("Suite drift. Review fixtures and grades before versioning.")
            with args.out.open("x", encoding="utf8", newline="\n") as stream:
                stream.write(report.dump(data) + "\n")
    except (OSError, ValueError, TypeError, RecursionError) as exc:
        parser.error(str(exc))
    print(f"{len(data['cases'])} cases, {data['matched']} matched controls, {data['sha256']}")


if __name__ == "__main__":
    main()
