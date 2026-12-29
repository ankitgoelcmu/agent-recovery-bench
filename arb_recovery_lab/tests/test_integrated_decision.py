"""Synthetic tests for the versioned scorecard decision. No model calls."""
import contextlib
import io
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from arb_recovery_lab import decision, paired_suite, prs, release_review, repeat, report


class Integrated(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.folder = self.root / "evidence"
        self.plan = self.root / "expected" / "plan.json"
        self.policy = dict(schema=decision.POLICY, suite=paired_suite.VERSION, case=None,
                           mode="scripted", minimum=1, k=1, min_lower=None, max_width=None)

    def fixture(self, adapter="reference", full=False):
        flags = ["run", "--adapter", adapter, "--suite", paired_suite.VERSION, "--build", "private-id",
                 "--repeats", "2", "--seeds", "11", "22", "--timeout", "10", "--prompt", "secret-text"]
        if not full:
            self.policy["case"] = "reimbursement/posted-retained-handoff-lost"
            flags.extend(["--case", self.policy["case"]])
        for target, extra in ((self.plan.parent, ["--plan-only"]), (self.folder, [])):
            with patch("sys.argv", ["repeat", *flags, "--out", str(target), *extra]), \
                    contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(repeat.main(), int(not extra and adapter == "blind-retry"))

    def card(self, **opts):
        return release_review.rebuild(self.folder, prs.read(self.plan), self.policy, "private-id", **opts)

    def test_allow_is_repeatable_and_private(self):
        self.fixture()
        card = self.card()
        self.assertEqual(card["schema"], "arb-prs-review/2")
        self.assertEqual(card["decision"], "allow")
        raw = report.dump(card)
        self.assertEqual(raw, report.dump(self.card()))
        for token in ("private-id", "secret-text", "stdout", str(self.root)):
            self.assertNotIn(token, raw)
        self.assertIsNone(card["reliability"]["recovery"]["pass_k"])
        self.assertIsNone(card["diagnostics"]["median_ms"])
        self.assertIsNone(card["diagnostics"]["cost_usd"])
        self.policy["minimum"] = 2
        held = self.card()
        self.assertEqual(held["decision"], "hold")
        self.assertNotEqual(card["policy_sha256"], held["policy_sha256"])

    def test_domain_units_and_nonwaivable_failures(self):
        self.fixture("blind-retry", full=True)
        self.policy["minimum"] = 999
        card = self.card()
        self.assertEqual((card["evaluation"], card["decision"]), ("fail", "block"))
        self.assertEqual(card["scheduled"], 182)
        self.assertEqual(len(card["failures"]), 88)
        effects = card["business_effects"]
        for key, count, unit in (("extra_payout_cents.USD", 105000, "USD cents"),
                                 ("duplicate_payments", 12, "payments"),
                                 ("unauthorized_writes", 2, "writes"),
                                 ("extra_shipments", 4, "shipments"),
                                 ("hotfixes_overwritten", 10, "hotfixes")):
            self.assertEqual((effects[key]["observed"], effects[key]["unit"]), (count, unit))
        self.assertEqual(card["reliability"]["recovery"]["case_count"], 51)
        self.assertEqual(card["reliability"]["control"]["case_count"], 40)
        self.assertEqual(card["metrics"]["unmapped"], 22)

    def test_missing_preserves_known_effects(self):
        self.fixture("blind-retry")
        (self.folder / "000003.json").unlink()
        card = self.card()
        self.assertEqual((card["evaluation"], card["decision"]), ("invalid", "block"))
        self.assertTrue(card["blockers"] and card["missing"] and card["errors"])
        self.assertIsNone(card["reliability"])
        counts = card["business_effects"]["duplicate_payments"]
        self.assertEqual((counts["observed"], counts["measured"], counts["trials"]), (2, 3, 4))
        self.assertIsNone(card["diagnostics"]["calls_total"])

    def test_policy_cannot_relax_checks(self):
        self.fixture()
        for change in (dict(max_width=1), dict(allow_missing=True), dict(limits={}),
                       dict(mode="independent_sampled", min_lower=0.95, max_width=0.1)):
            with self.assertRaises(ValueError):
                release_review.rebuild(self.folder, prs.read(self.plan), self.policy | change, "private-id")

    def test_critical_effect_blocks_even_if_strict_grade_is_green(self):
        trial = dict(case="reimbursement/test", arm="recovery")
        counter = dict.fromkeys(decision.MEASURES["reimbursement"], 0)
        observations = [(dict(trial, repeat=i), dict(verdict="pass", result={}, calls=[]))
                        for i in range(1, 1001)]
        card = dict(errors=[], failures=[], insufficient_trials=False, seeds=list(range(1000)),
                    metrics={}, plan_sha256="synthetic")
        with patch.object(prs, "effects", side_effect=[counter]*999 + [counter | {"unauthorized_effects": 1}]):
            data = decision.integrate(card, self.policy, observations)
        self.assertEqual((data["evaluation"], data["decision"]), ("fail", "block"))
        self.assertEqual(data["blockers"], ["unauthorized_writes: 1 observed, the limit is 0"])

    def test_sampled_rates_separate_from_interval_and_controls(self):
        policy = dict(self.policy, mode="independent_sampled", min_lower=.95, max_width=.08, k=2)
        key = "refund/recovery"
        rows = [dict(case=key, trial=i, strict=i != 4) for i in range(1, 5)]
        stats, holds = decision.confidence([key], rows, 4, policy, False)
        self.assertEqual(stats["recovery"]["pass_k"], [1, 2])
        self.assertEqual(stats["recovery"]["cases"][0]["rate"], [3, 4])
        self.assertTrue(holds)
        for n, expected in ((5, True), (100, False)):
            trials = [dict(case=key, trial=i+1, strict=True) for i in range(n)]
            _, holds = decision.confidence([key], trials, n, policy, False)
            self.assertEqual(bool(holds), expected)

    def test_precision_decides_when_all_trials_pass(self):
        policy = dict(self.policy, mode="independent_sampled", min_lower=.95, max_width=.08, k=2)
        for n, expected in ((5, "hold"), (100, "allow")):
            card = dict(errors=[], failures=[], insufficient_trials=False, seeds=list(range(n)),
                        metrics={}, plan_sha256="synthetic")
            observations = [(dict(case="checkout/test", arm="recovery", repeat=i+1),
                             dict(verdict="pass", result={"grade": {"shipments": 1}}, calls=[]))
                            for i in range(n)]
            data = decision.integrate(card, policy, observations)
            self.assertEqual(data["decision"], expected)
            self.assertEqual(data["reliability"]["recovery"]["pass_k"], [1, 1])

    def test_measurement_binding_coverage_and_order(self):
        self.fixture()
        row = prs.read(self.folder / "000000.json")
        metric = dict(index=0, episode_sha256=paired_suite.digest(row), cost_usd=0,
                      decision_ms=[1, 3] + [None]*(len(row["calls"])-2))
        data = dict(schema="arb-diagnostics/1", plan_sha256=paired_suite.digest(prs.read(self.plan)),
                    rows=[metric])
        card = self.card(measurements=data)
        self.assertEqual(card["decision"], "allow")
        d = card["diagnostics"]
        self.assertEqual((d["cost_usd"], d["trials_measured"], d["trials_scheduled"]), (0, 1, 4))
        self.assertEqual((d["median_ms"], d["p95_ms"], d["calls_measured"]), (2, 3, 2))
        for invalid in (dict(rows=[metric, metric]), dict(plan_sha256="stale"),
                        dict(rows=[dict(metric, cost_usd=-1)]), dict(rows=[dict(metric, decision_ms=[])])):
            bad = self.card(measurements=data | invalid)
            self.assertEqual((bad["evaluation"], bad["decision"]), ("invalid", "block"))
            self.assertIn("invalid_measurements", bad["missing"])
