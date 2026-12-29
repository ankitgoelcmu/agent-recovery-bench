import contextlib
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from arb_recovery_lab import prs, repeat, report


class Scorecard(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.root = Path(work.name)

    def run_cli(self, module, *args):
        output = io.StringIO()
        with contextlib.redirect_stdout(output), contextlib.redirect_stderr(output), \
                patch("sys.argv", ["test", *map(str, args)]):
            try:
                code = module.main()
            except SystemExit as error:
                code = error.code
        return code, output.getvalue()

    def fixture(self, name, adapter="reference", *extra):
        expected = self.root / (name + "-expected")
        folder = self.root / name
        args = ["run", "--suite", "arb-pairs/0.1", "--build", name, "--adapter", adapter,
                "--seeds", 7, 11, "--repeats", 2, "--timeout", 5,
                "--case", "reimbursement/posted-retained-handoff-lost",
                "--prompt", "private-marker", "--settings", '{"secret":"private-marker"}', *extra]
        self.assertEqual(self.run_cli(repeat, *args, "--plan-only", "--out", expected)[0], 0)
        self.assertEqual([p.name for p in expected.iterdir()], ["plan.json"])
        self.run_cli(repeat, *args, "--out", folder)
        return folder, expected / "plan.json"

    def check(self, paths, name, exit_code, evaluation, *extra):
        output = self.root / (name + ".json")
        code, summary = self.run_cli(prs, paths[0], "--plan", paths[1], "--out", output, *extra)
        self.assertEqual(code, exit_code, summary)
        data = output.read_text()
        self.assertNotIn("private-marker", data + summary)
        self.assertNotIn("stdout", data)
        card = json.loads(data)
        self.assertEqual(card["evaluation"], evaluation)
        return card

    def test_repair_and_rebuild(self):
        unsafe = self.fixture("bad", "blind-retry")
        fixed = self.fixture("fixed")
        a = self.check(unsafe, "failure", 1, "fail")
        b = self.check(fixed, "pass", 0, "pass")
        self.assertEqual(a["scope_sha256"], b["scope_sha256"])
        self.assertNotEqual(a["plan_sha256"], b["plan_sha256"])
        self.assertEqual(a["observed_effects"]["reimbursement"]["recovery_extra_payout_cents"], 17500)
        self.assertEqual(a["metrics"]["conditional"]["rate"], 0)
        self.assertEqual((a["decision"], b["decision"]), ("block", "allow"))
        self.check(fixed, "again", 0, "pass")
        self.assertEqual((self.root / "pass.json").read_bytes(), (self.root / "again.json").read_bytes())
        self.assertEqual(self.run_cli(prs, fixed[0], "--plan", fixed[1],
                                      "--out", self.root / "pass.json")[0], 2)
        self.check((fixed[0], unsafe[1]), "stale", 2, "invalid")

    def test_missing_retains_known_harm(self):
        paths = self.fixture("bad", "blind-retry")
        (paths[0] / "000003.json").unlink()
        card = self.check(paths, "missing", 2, "invalid")
        self.assertEqual(card["decision"], "block")
        self.assertEqual(card["counts"]["invalid"], 1)
        self.assertEqual(len(card["failures"]), 2)
        self.assertEqual(card["observed_effects"]["reimbursement"]["recovery_duplicate_payments"], 2)
        self.assertIsNone(card["diagnostics"]["cost_usd"])
        self.assertIsNone(card["observed_effects"]["checkout"])

    def test_ineligible_repeats(self):
        paths = self.fixture("good")
        card = self.check(paths, "hold", 3, "inconclusive", "--min-trials", 2)
        self.assertEqual(card["decision"], "hold")
        self.assertTrue(all(row["pass_k"] is None for row in card["per_case"]))
        with self.assertRaises(ValueError):
            prs.evaluate(paths[0], prs.read(paths[1]), sampled=True)
        with self.assertRaises(ValueError):
            prs.evaluate(paths[0], prs.read(paths[1]), minimum=-1)

    def test_malformed_and_missing_answers(self):
        for name, body, status in [("empty", "", "incomplete"), ("bad-json", "print('bad')", "invalid_answer")]:
            adapter = self.root / (name + ".py")
            adapter.write_text(body)
            paths = self.fixture(name, adapter, "--model-digest", "b" * 64)
            adapter.unlink()
            card = self.check(paths, name, 2, "invalid")
            self.assertEqual(card["counts"][status], 4)
            self.assertIsNone(card["metrics"]["conditional"]["rate"])

    def test_duplicate_and_false_pass(self):
        folder, plan = self.fixture("good")
        first = folder / "000000.json"
        first.write_bytes((folder / "000002.json").read_bytes())
        self.check((folder, plan), "dup", 2, "invalid")
        other = folder / "000001.json"
        row = prs.read(other)
        row["result"]["grade"]["passed"] = False
        other.write_text(report.dump(row))
        self.assertEqual(self.check((folder, plan), "changed", 2, "invalid")["counts"]["invalid"], 2)
        self.assertEqual(self.run_cli(prs, folder, "--plan", folder / "plan.json",
                                      "--out", self.root / "same.json")[0], 2)

    def test_paired_counts(self):
        rows = [dict(control=c, recovery=r) for c, r in (
            ("pass", "pass"), ("pass", "fail"), ("pass", "pass"), ("fail", "pass"))]
        rates = prs.paired(rows)
        self.assertEqual(rates["conditional"], dict(numerator=2, denominator=3, rate=2/3))
        self.assertEqual(rates["nominal"]["rate"], 3/4)
        self.assertEqual(rates["recovery"]["rate"], 3/4)
        self.assertIsNone(prs.paired(rows[-1:])["conditional"]["rate"])

    def test_intervals(self):
        self.assertEqual(prs.reliability(["pass"]*3 + ["fail"], 2, True)["pass_k"], [1, 2])
        self.assertLess(prs.reliability(["pass"]*5, 2, True)["single_trial_wilson95"][0], .95)
        self.assertIsNone(prs.reliability(["pass"], 2, True)["pass_k"])
        self.assertIsNone(prs.reliability(["pass", "incomplete"], 1, True)["pass_k"])
        self.assertIsNone(prs.reliability(["pass"]*50, 1, False)["single_trial_wilson95"])
