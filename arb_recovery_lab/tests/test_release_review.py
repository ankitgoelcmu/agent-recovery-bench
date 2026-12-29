import contextlib
from hashlib import sha256
import io
import json
from pathlib import Path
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

    def check(self, expected, pin=None, build="private-build", plan=None, receipt=None):
        mode = "create" if pin is None else "verify"
        args = [mode, self.run_dir, "--build", build, "--plan", plan or self.plan,
                "--policy", self.policy, "--receipt", receipt or self.receipt]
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
