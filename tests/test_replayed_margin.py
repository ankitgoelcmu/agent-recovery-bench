import hashlib
import subprocess
import sys
import tempfile
from pathlib import Path
import unittest
from unittest.mock import patch

from arb_recovery_lab import prs, release_review, report
from examples.replayed_margin import assess


class ReplayMargin(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        case = "reimbursement/posted-retained-handoff-lost"
        self.policy = dict(schema="arb-review-policy/2", suite="arb-pairs/0.1", case=case,
                           mode="scripted", minimum=1, k=1, min_lower=None, max_width=None)
        for b in ("blind-retry", "reference"):
            args = [sys.executable, "-m", "arb_recovery_lab.repeat", "run", "--suite", "arb-pairs/0.1",
                    "--case", case, "--build", b, "--adapter", b, "--seeds", "11", "--repeats", "1", "--timeout", "10"]
            for path, flags in [(b + "-plan", ["--plan-only"]), (b, [])]:
                run = subprocess.run([*args, "--out", root / path, *flags], capture_output=True, timeout=30)
                self.assertEqual(run.returncode, int(not flags and b == "blind-retry"), run.stderr)
        self.runs = [(root / b, prs.read(root / (b + "-plan") / "plan.json"), b)
                     for b in ("blind-retry", "reference")]
        cards = [release_review.rebuild(folder, plan, self.policy, build)
                 for folder, plan, build in self.runs]
        self.spec = dict(metric="strict", unit="rate", direction="higher", confidence="0.95",
                         margin="0.02", protocol="fixture/1",
                         plan_sha256=[card["plan_sha256"] for card in cards])
        pins = [hashlib.sha256((report.dump(c) + "\n").encode()).hexdigest() for c in cards]
        self.interval = dict(self.spec, receipt_sha256=pins, sufficient=True, bounds=["0", "1"])

    def check(self, **change):
        return assess(self.spec, *self.runs, self.policy, self.interval | change)

    def test_scripted_replays_cannot_support_a_statistical_claim(self):
        result = self.check()
        self.assertEqual(result["finding"], "inconclusive")
        self.assertEqual(result["native_evaluations"], ["fail", "pass"])
        self.assertNotIn("decision", result)

    def test_wrong_inputs(self):
        for change in [dict(receipt_sha256=self.interval["receipt_sha256"][::-1]),
                       dict(protocol="changed"), dict(bounds="01"), dict(margin="0.3")]:
            self.assertEqual(self.check(**change)["finding"], "invalid")
        (self.runs[0][0] / "000001.json").unlink()
        self.assertEqual(self.check()["finding"], "invalid")

    def test_advisory_only_with_synthetic_sampled_inputs(self):
        a, b = self.interval["receipt_sha256"]
        x, y = self.spec["plan_sha256"]
        card = dict(scope_sha256="shared", holds=[], insufficient_trials=False)
        rows = [["refund", "11", "control", True]]
        before = (dict(card, plan_sha256=x, build_sha256="a", evaluation="pass"), a, rows)
        after = (dict(card, plan_sha256=y, build_sha256="b", evaluation="fail"), b, rows)
        self.policy["mode"] = "independent_sampled"
        with patch("examples.replayed_margin._replay", side_effect=[before, after]):
            result = self.check()
        self.assertEqual(result["finding"], "meets_margin")
        self.assertEqual(result["native_evaluations"], ["pass", "fail"])
        self.assertNotIn("decision", result)
