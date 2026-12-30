import contextlib
from hashlib import sha256
import io
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from arb_recovery_lab import release_review, repeat


class Review(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.plan = self.root / "trusted" / "plan.json"
        self.run_dir = self.root / "private"
        self.policy = self.root / "policy.json"
        self.receipt = self.root / "receipt.json"
        self.case = "reimbursement/posted-retained-handoff-lost"
        self.rules = dict(schema="arb-review-policy/1", suite="arb-pairs/0.1",
                          case=self.case, mode="scripted", minimum=1, k=1)
        self.policy.write_text(json.dumps(self.rules))

    def fixture(self, adapter="reference"):
        flags = ["run", "--suite", self.rules["suite"], "--build", "private-build",
                 "--adapter", adapter, "--seeds", 11, 22, "--repeats", 2, "--timeout", 5,
                 "--case", self.case, "--prompt", "private-prompt"]
        for path, extra in ((self.plan.parent, ["--plan-only"]), (self.run_dir, [])):
            with patch("sys.argv", ["repeat", *map(str, flags), "--out", str(path), *extra]), \
                    contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(repeat.main(), int(not extra and adapter == "blind-retry"))

    def check(self, expected, pin=None, build="private-build", plan=None, receipt=None, explain=False):
        mode = "create" if pin is None else "verify"
        args = [mode, self.run_dir, "--build", build, "--plan", plan or self.plan,
                "--policy", self.policy, "--receipt", receipt or self.receipt]
        if explain:
            args.append("--explain")
        if pin is not None:
            args.extend(["--pin", pin])
        stream = io.StringIO()
        with patch("sys.argv", ["review", *map(str, args)]), contextlib.redirect_stdout(stream):
            self.assertEqual(release_review.main(), expected, stream.getvalue())
        output = stream.getvalue()
        for marker in ("private-build", "private-prompt", "stdout", str(self.root)):
            self.assertNotIn(marker, output)
        return output

    def create(self, code):
        summary = self.check(code)
        raw = self.receipt.read_bytes()
        for marker in (b"private-build", b"private-prompt", b"stdout"):
            self.assertNotIn(marker, raw)
        pin = sha256(raw).hexdigest()
        self.assertIn(pin, summary)
        self.assertEqual(self.check(code, pin), summary)
        return pin

    def test_ambiguous_cli_inputs_cannot_clear_a_release(self):
        self.fixture()
        pin = self.create(0)

        def cli(module, *args):
            return subprocess.run([sys.executable, "-m", "arb_recovery_lab." + module, *args],
                                  capture_output=True, text=True, timeout=30)

        verify = ["verify", self.run_dir, "--plan", self.plan, "--policy", self.policy,
                  "--receipt", self.receipt, "--build", "private-build", "--pin", pin]
        self.assertEqual(cli("release_review", *verify).returncode, 0)
        for extra in (["--build", "stale"], ["--pin=wrong"], ["--policy", self.plan],
                      ["--help"], ["--unknown", "private-marker"]):
            with self.subTest(option=extra[0]):
                result = cli("release_review", *extra, *verify)
                self.assertEqual(result.returncode, 2)
                self.assertEqual(result.stdout, "")
                self.assertNotIn("private-marker", result.stderr)
                self.assertNotIn(str(self.root), result.stderr)

        out = self.root / "card.json"
        score = [self.run_dir, "--plan", self.plan, "--out", out]
        for extra in (["--min-trials", "2", "--min-trials=1"], ["--min-t", "1"],
                      ["--min-trials", "private-marker"], ["-h"]):
            with self.subTest(extra=extra):
                result = cli("prs", *score, *extra)
                self.assertEqual(result.returncode, 2)
                self.assertNotIn("private-marker", result.stderr)
                self.assertFalse(out.exists())
        self.assertEqual(cli("prs", *score, "--min-trials", "2").returncode, 3)
        for module in ("prs", "release_review"):
            self.assertEqual(cli(module, "--help").returncode, 0)

    def test_deterministic_allow_and_build_binding(self):
        self.fixture()
        pin = self.create(0)
        other = self.root / "other"
        self.check(0, receipt=other)
        self.assertEqual(self.receipt.read_bytes(), other.read_bytes())
        self.check(2)
        self.check(2, pin, build="stale")
        self.check(2, "0"*64)
        self.check(2, pin, plan=self.run_dir / "plan.json")
        self.check(2, receipt=self.run_dir / "output")
        self.check(0, pin)

    def test_changed_receipt_or_same_grade_different_bytes(self):
        self.fixture()
        pin = self.create(0)
        raw = self.receipt.read_bytes()
        self.receipt.write_bytes(raw.replace(b'"allow"', b'"block"'))
        self.check(2, pin)
        self.receipt.write_bytes(raw)
        path = self.run_dir / "000001.json"
        path.write_bytes(path.read_bytes() + b" ")
        self.check(2, pin)

    def test_missing_trial_preserves_other_failure(self):
        self.fixture("blind-retry")
        self.create(1)
        self.receipt.unlink()
        (self.run_dir / "000003.json").unlink()
        self.create(2)
        data = json.loads(self.receipt.read_text())
        self.assertTrue(data["failures"])
        self.assertTrue(data["errors"])
        self.assertEqual(data["decision"], "block")

    def test_inconclusive_and_policy_changes(self):
        self.fixture()
        self.policy.write_text(json.dumps(dict(self.rules, minimum=2)))
        pin = self.create(3)
        self.policy.write_text(json.dumps(self.rules))
        self.check(2, pin)
        self.receipt.unlink()
        for change in (dict(minimum=True), dict(case=None), dict(k=0), dict(mode="independent_sampled"),
                       dict(schema="v2"), dict(allow_missing=True)):
            self.policy.write_text(json.dumps(self.rules | change))
            self.check(2)
            self.assertFalse(self.receipt.exists())
        self.policy.write_text('{"k":1,' + json.dumps(self.rules)[1:])
        self.check(2)

    def test_duplicate_and_linked_trials(self):
        self.fixture()
        trial = self.run_dir / "000000.json"
        duplicate = self.run_dir / "duplicate.json"
        duplicate.write_bytes(trial.read_bytes())
        self.create(2)
        self.receipt.unlink()
        copy = self.root / "copy"
        duplicate.rename(copy)
        trial.unlink()
        try:
            trial.symlink_to(copy)
        except OSError:
            return
        self.create(2)

    def v2(self, minimum=1):
        self.policy.write_text(json.dumps(dict(self.rules, schema="arb-review-policy/2",
                                               min_lower=None, max_width=None, minimum=minimum)))

    def test_explain_uses_verified_receipt_without_changing_it(self):
        self.v2()
        self.fixture("blind-retry")
        pin = self.create(1)
        other = self.root / "explained"
        text = self.check(1, receipt=other, explain=True)
        self.assertEqual(other.read_bytes(), self.receipt.read_bytes())
        self.assertEqual(text, self.check(1, pin, explain=True))
        self.assertIn("Recovery 0/2 | Control 2/2 | Conditional recovery 0/2", text)
        self.assertIn(self.case + " recovery #1", text)
        self.assertIn("duplicate_payment", text)
        self.assertIn("17500 USD cents", text)
        self.assertIn("Cost unknown", text)
        self.assertNotIn("Recovery ", self.check(1, pin))
        refused = self.check(2, "0" * 64, explain=True)
        self.assertNotIn(self.case, refused)
        self.assertNotIn("17500", refused)

    def test_explain_keeps_verified_harm_beside_missing_evidence(self):
        self.v2()
        self.fixture("blind-retry")
        (self.run_dir / "000003.json").unlink()
        text = self.check(2, explain=True)
        self.assertIn("invalid / block", text)
        self.assertIn(self.case + " control #2", text)
        self.assertIn("missing_or_unverified", text)
        self.assertIn("duplicate_payment", text)
        self.assertIn("17500 USD cents (3/4 measured)", text)
        self.assertNotIn("Conditional recovery", text)

    def test_explain_preserves_hold_and_pass(self):
        self.fixture()
        self.v2(minimum=2)
        self.assertIn("insufficient_trials", self.check(3, explain=True))
        self.v2()
        text = self.check(0, receipt=self.root / "pass", explain=True)
        self.assertIn("Recovery 2/2 | Control 2/2 | Conditional recovery 2/2", text)
        self.assertIn("pass / allow", text)

    def test_explain_v1_preserves_default_summary(self):
        self.fixture("blind-retry")
        text = self.check(1, explain=True)
        self.assertIn(self.case + " recovery #1", text)
        self.assertNotIn("Conditional recovery", text)
        self.assertEqual(self.check(1, receipt=self.root / "copy"), text.split("Strict failure")[0])

    def test_explain_limits_examples_and_distinguishes_zero_from_unknown(self):
        self.v2()
        self.fixture("blind-retry")
        self.check(1)
        data = json.loads(self.receipt.read_bytes())
        data["failures"] *= 3
        data["metrics"]["conditional"] = dict(numerator=0, denominator=0, rate=None)
        data["diagnostics"].update(cost_usd=0.0, trials_measured=1, median_ms=2,
                                   p95_ms=3, calls_measured=2)
        text = "\n".join(release_review.explain(data))
        self.assertEqual(text.count(self.case), 3)
        self.assertIn("3 more in receipt", text)
        self.assertIn("Conditional recovery unavailable (0 eligible)", text)
        self.assertIn("Cost 0.0 USD (1/4 trials)", text)
        self.assertIn("median 2 ms, p95 3 ms", text)
