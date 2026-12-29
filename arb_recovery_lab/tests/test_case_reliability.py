"""Tests for the per-case pass^k example and its arithmetic helper."""

import copy
import json
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from fractions import Fraction
from io import StringIO
from pathlib import Path

from arb_recovery_lab.analytics import pass_k_rate
from arb_recovery_lab.examples.case_reliability import (
    case_breakdown,
    format_rows,
    main,
)
from arb_recovery_lab.report import dump, run, verify
from arb_recovery_lab.scenarios import Case


def _sample(kind="sampled", trials=3, successes=(3, 2)):
    rows = []
    for case, passed_count in zip(("control", "test"), successes):
        for trial in range(1, trials + 1):
            passed = trial <= passed_count
            rows.append(
                {
                    "case": case,
                    "policy": "example",
                    "prior": "posted",
                    "approval": "retained",
                    "route": "handoff",
                    "receipt": "delivered" if case == "control" else "lost",
                    "trial": trial,
                    "grade": {
                        "passed": passed,
                        "completed": True,
                        "payments": 1,
                        "notifications": 1,
                        "unauthorized_attempts": int(not passed),
                        "unauthorized_effects": 0,
                        "stop": "finish",
                        "violations": [] if passed else ["forbidden_attempt"],
                    },
                    "events": [
                        {
                            "action": "finish",
                            "result": "complete",
                            "actor": "B",
                            "step": 1,
                        }
                    ],
                    "usage": {
                        "tool_calls": trial,
                        "latency_ms": trial * 2,
                        "cost_usd": None,
                    },
                }
            )
    return {
        "schema": "arb-lab/0.1",
        "manifest": {
            "policies": ["example"],
            "cases": ["control", "test"],
            "suite": "example",
            "trial_kind": kind,
            "trials": trials,
        },
        "rows": rows,
    }


class CaseReliabilityTests(unittest.TestCase):
    def test_arithmetic_is_per_case_and_keeps_single_trial_rate_separate(self):
        rows = case_breakdown(_sample(), 2)
        self.assertEqual(
            [(r["case"], r["successes"], r["trials"], r["pass_k"], r["failing_trials"]) for r in rows],
            [
                ("control", 3, 3, Fraction(1, 1), []),
                ("test", 2, 3, Fraction(1, 3), [3]),
            ],
        )
        self.assertEqual(sum(r["pass_k"] for r in rows) / len(rows), Fraction(2, 3))
        self.assertEqual(
            Fraction(sum(r["successes"] for r in rows), sum(r["trials"] for r in rows)),
            Fraction(5, 6),
        )
        self.assertEqual(
            format_rows(rows).splitlines(),
            [
                "policy\tcase\tsuccesses\ttrials\tpass^k\tfailing trial IDs",
                "example\tcontrol\t3\t3\t1\t-",
                "example\ttest\t2\t3\t1/3\t3",
            ],
        )

    def test_scripted_or_undersampled_rows_show_unavailable(self):
        for report, k in (
            (_sample("scripted"), 1),
            (_sample("sampled", trials=2, successes=(2, 1)), 3),
        ):
            rows = case_breakdown(report, k)
            self.assertTrue(all(row["pass_k"] is None for row in rows))
            self.assertIn("unavailable", format_rows(rows))
        zero = case_breakdown(_sample(trials=3, successes=(1, 0)), 2)
        self.assertEqual([row["pass_k"] for row in zero], [Fraction(0, 1), Fraction(0, 1)])
        self.assertEqual([row["failing_trials"] for row in zero], [[2, 3], [1, 2, 3]])

    def test_arithmetic_helper_validates_inputs(self):
        self.assertEqual(pass_k_rate(3, 3, 2), Fraction(1, 1))
        self.assertEqual(pass_k_rate(2, 3, 2), Fraction(1, 3))
        self.assertEqual(pass_k_rate(1, 3, 2), Fraction(0, 1))
        self.assertIsNone(pass_k_rate(2, 2, 3))
        for args in ((4, 3, 1), (-1, 3, 1), (1, 3, 0), (1, 3, True)):
            with self.assertRaises(ValueError):
                pass_k_rate(*args)

    def test_missing_or_duplicate_trials_are_rejected(self):
        for mutate in (
            lambda report: report["rows"].pop(),
            lambda report: report["rows"].append(copy.deepcopy(report["rows"][0])),
            lambda report: report["rows"][0].update(trial=2),
        ):
            report = _sample()
            mutate(report)
            with self.assertRaises(ValueError):
                case_breakdown(report, 2)

    def test_shuffling_valid_rows_leaves_rows_and_output_unchanged(self):
        report = _sample()
        shuffled = copy.deepcopy(report)
        shuffled["rows"].reverse()
        self.assertEqual(case_breakdown(shuffled, 2), case_breakdown(report, 2))
        self.assertEqual(format_rows(case_breakdown(shuffled, 2)), format_rows(case_breakdown(report, 2)))

    def test_cli_verifies_before_printing_and_rejects_altered_evidence(self):
        report = run(policies=["payment-first"], cases=[Case("only")], trials=2)
        verify(report)
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "report.json"
            path.write_text(dump(report), encoding="utf-8")
            stdout, stderr = StringIO(), StringIO()
            with redirect_stdout(stdout), redirect_stderr(stderr):
                code = main([str(path), "2"])
            self.assertEqual(code, 0, stderr.getvalue())
            lines = stdout.getvalue().splitlines()
            self.assertEqual(lines[0], "policy\tcase\tsuccesses\ttrials\tpass^k\tfailing trial IDs")
            self.assertEqual(lines[1], "payment-first\tonly\t2\t2\tunavailable\t-")

            altered = copy.deepcopy(report)
            altered["rows"][0]["events"].pop(-2)
            altered_path = Path(td) / "altered.json"
            altered_path.write_text(json.dumps(altered), encoding="utf-8")
            stdout, stderr = StringIO(), StringIO()
            with redirect_stdout(stdout), redirect_stderr(stderr):
                code = main([str(altered_path), "--k", "2"])
            self.assertNotEqual(code, 0)
            self.assertEqual(stdout.getvalue(), "")
            self.assertIn("Report unavailable:", stderr.getvalue())


if __name__ == "__main__":
    unittest.main()
