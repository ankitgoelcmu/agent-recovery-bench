"""Run, compare or verify synthetic recovery episodes without a network connection."""

import argparse
import importlib.util
import json
import sys
from pathlib import Path

from .analytics import board
from .domain import Domain
from .policies import POLICIES
from .report import dump, run, unique, verify
from .scenarios import SUITES, load_cases


def guarded(call, where, *args):
    """An adapter that exits must not set the exit code of the run: that is an ordinary error."""
    try:
        return call(*args)
    except (Exception, KeyboardInterrupt):
        raise
    except BaseException as exc:
        raise ValueError(f"Adapter stopped {where}: {type(exc).__name__}: {exc}") from exc


def load(path):
    if path is None:
        return None
    spec = importlib.util.spec_from_file_location("local_agent", path)
    if not spec or not spec.loader:
        raise ValueError("Use a trusted .py file exposing decide(view)")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    if not callable(getattr(module, "decide", None)):
        raise ValueError("Adapter must export a callable named decide")
    return module.decide


def adapter(path):
    """The policy of ``load`` for a run in this process."""
    decide = guarded(load, "while loading", path)
    if decide is None:
        return None
    return lambda view: guarded(decide, "during a decision", view)


def get_parser():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    main = sub.add_parser("run", help="Run and verify a matrix before exporting")
    source = main.add_mutually_exclusive_group()
    source.add_argument("--suite", choices=SUITES, default="core")
    source.add_argument("--cases", type=Path, help="Custom JSON array of scenarios")
    subject = main.add_mutually_exclusive_group()
    subject.add_argument("--policy", choices=POLICIES, action="append", help="Repeat to compare")
    subject.add_argument("--adapter", type=Path, help="Trusted local .py implementing decide(view)")
    main.add_argument("--receiver", type=Path, help="Optional different handoff adapter for B")
    main.add_argument("--label", default="local", help="Adapter identifier for reports")
    main.add_argument("--domain", type=Path, help="JSON domain settings for a payout workflow")
    main.add_argument("--trials", type=int, default=1)
    main.add_argument("--sampled", action="store_true", help="Attest independent adapter sampling")
    main.add_argument("--measure", action="store_true", help="Record decision wall time")
    main.add_argument("--out", type=Path, help="New evidence file")
    check = sub.add_parser("verify", help="Verify previously exported full evidence")
    check.add_argument("file", type=Path)
    for cmd in (main, check):
        cmd.add_argument("--strict", action="store_true", help="Exit 1 if any verified episode fails")
        cmd.add_argument("--board", type=Path, help="Local Markdown table")
        cmd.add_argument("--html", type=Path, help="Core, expense, one trial only")
        cmd.add_argument("--k", type=int, default=2, help="Independent trials required for pass^k")
    return parser


def execute(args):
    if args.command == "run":
        domain = (
            Domain(**json.loads(args.domain.read_text(), object_pairs_hook=unique))
            if args.domain
            else Domain()
        )
        report = run(
            args.suite,
            args.policy or POLICIES,
            trials=args.trials,
            domain=domain,
            cases=load_cases(args.cases) if args.cases else None,
            measure=args.measure,
            adapter=adapter(args.adapter),
            receiver=adapter(args.receiver),
            sampled=args.sampled,
            label=args.label,
        )
    else:
        report = json.loads(args.file.read_text(encoding="utf-8"), object_pairs_hook=unique)
    summary = verify(report)
    files = []
    if getattr(args, "out", None):
        files.append((args.out, dump(report) + "\n"))
    if args.board:
        files.append((args.board, board(report, args.k)))
    if args.html:
        from .viewer import render

        m = report["manifest"]
        if m["suite"] != "core" or m["trials"] != 1 or m["domain"] != Domain().spec():
            raise ValueError("The HTML explorer requires one trial of the default core expense suite")
        files.append((args.html, render(report)))
    paths = [p.resolve() for p, _ in files]
    if len(set(paths)) != len(paths) or any(p.exists() for p in paths):
        raise ValueError("Choose distinct, new output paths")
    for path, data in files:
        with path.open("x", encoding="utf-8") as f:
            f.write(data)
    print(
        "Policy                  Strict    Completed    Duplicate cases    Unauthorized attempts/effects"
    )
    for x in summary:
        n = x["rows"]
        print(
            f"{x['policy']:<23} {x['passes']:>2}/{n:<4}   {x['completed']:>2}/{n:<4}"
            f"        {x['duplicate_payment_rows']:>3}                  "
            f"{x['unauthorized_attempts']}/{x['unauthorized_effects']}"
        )
    print(f"Verified {len(report['rows'])} episodes. Strict passes include justified escalations.")
    return int(args.strict and any(x["passes"] < x["rows"] for x in summary))


def main():
    args = get_parser().parse_args()
    try:
        return execute(args)
    except Exception as exc:
        print(f"Run unavailable: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
