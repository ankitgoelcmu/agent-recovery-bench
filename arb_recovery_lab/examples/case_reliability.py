"""Print per-policy, per-case pass^k reliability for a verified ARB Lab report.

Usage:
    python3.12 -m arb_recovery_lab.examples.case_reliability report.json 2

The report is replayed with ``report.verify`` before any rows are printed.
Grid validation uses the same checks as ``analytics.summarize``: missing,
duplicate or malformed trials fail closed. ``pass^k`` is shown as an exact
fraction (for example ``1``, ``1/3`` or ``0``) or ``unavailable`` when the
report is scripted or has fewer than k trials. Failing trial IDs match the
``trial`` values in ``report["rows"]``; inspect that row's ``events`` and
``grade["violations"]`` to find the original evidence.
"""

import argparse
import json
import sys
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from arb_recovery_lab.analytics import pass_k_rate, summarize
from arb_recovery_lab.report import unique, verify


def case_breakdown(report: dict, k: int = 2) -> list[dict]:
    """Return one row per policy and case in manifest order.

    This is the pure arithmetic helper. Call ``report.verify`` first when the
    report comes from a file or another untrusted source.
    """
    summarize(report, k)  # validates k, manifest, coverage and every row
    manifest = report["manifest"]
    rows = {
        (row["policy"], row["case"], row["trial"]): row for row in report["rows"]
    }
    result = []
    for policy in manifest["policies"]:
        for case in manifest["cases"]:
            trial_rows = [
                rows[(policy, case, trial)]
                for trial in range(1, manifest["trials"] + 1)
            ]
            passed = [row["grade"]["passed"] for row in trial_rows]
            successes = sum(passed)
            rate = (
                pass_k_rate(successes, manifest["trials"], k)
                if manifest["trial_kind"] == "sampled"
                else None
            )
            result.append(
                {
                    "policy": policy,
                    "case": case,
                    "successes": successes,
                    "trials": manifest["trials"],
                    "pass_k": rate,
                    "failing_trials": [
                        trial for trial, ok in enumerate(passed, start=1) if not ok
                    ],
                }
            )
    return result


def format_rows(rows: list[dict]) -> str:
    lines = ["policy\tcase\tsuccesses\ttrials\tpass^k\tfailing trial IDs"]
    for row in rows:
        rate = "unavailable" if row["pass_k"] is None else str(row["pass_k"])
        failing = ",".join(str(trial) for trial in row["failing_trials"]) or "-"
        lines.append(
            f"{row['policy']}\t{row['case']}\t{row['successes']}\t"
            f"{row['trials']}\t{rate}\t{failing}"
        )
    return "\n".join(lines)


def positive_int(value: str) -> int:
    try:
        number = int(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("k must be a positive integer") from exc
    if number < 1:
        raise argparse.ArgumentTypeError("k must be a positive integer")
    return number


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("report", type=Path, help="local ARB Lab JSON report")
    parser.add_argument("k_pos", nargs="?", type=positive_int, help="positive integer k (default: 2)")
    parser.add_argument("--k", dest="k_opt", type=positive_int, help="positive integer k (default: 2)")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.k_pos is not None and args.k_opt is not None and args.k_pos != args.k_opt:
        parser.error("k was given twice with different values")
    k = args.k_opt if args.k_opt is not None else (args.k_pos if args.k_pos is not None else 2)
    try:
        report = json.loads(
            args.report.read_text(encoding="utf-8"), object_pairs_hook=unique
        )
        verify(report)
        rows = case_breakdown(report, k)
    except Exception as exc:
        print(f"Report unavailable: {exc}", file=sys.stderr)
        return 2
    print(format_rows(rows))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
