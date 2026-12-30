"""Run the synthetic release contract with python -m arb_recovery_lab.conformance.

A successful suite verifies expected decisions, including expected failures.
It is never a release decision about the caller's build or adapter.
"""
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


VERSION = "arb-release-conformance/1"


class ReleaseContract(unittest.TestCase):
    def invoke(self, module, code, *args):
        run = subprocess.run([sys.executable, "-m", "arb_recovery_lab." + module, *args],
                             capture_output=True, text=True, timeout=60)
        self.assertEqual(run.returncode, code, run.stdout + run.stderr)

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def prepare(self, case, builds):
        for minimum in (1, 2):
            policy = dict(schema="arb-review-policy/2", suite="arb-pairs/0.1", case=case,
                          mode="scripted", minimum=minimum, k=1, min_lower=None, max_width=None)
            (self.root / f"policy-{minimum}").write_text(json.dumps(policy))
        for build in builds:
            args = ["run", "--suite", "arb-pairs/0.1", "--case", case, "--adapter", build,
                    "--build", build, "--repeats", "2", "--seeds", "11", "22", "--timeout", "10"]
            self.invoke("repeat", 0, *args, "--out", self.root / (build + "-plan"), "--plan-only")
            self.invoke("repeat", int(build == "blind-retry"), *args, "--out", self.root / build)

    def check_review(self, build, status, finding, decision, minimum=1):
        receipt = self.root / finding
        args = [self.root / build, "--plan", self.root / (build + "-plan") / "plan.json",
                "--policy", self.root / f"policy-{minimum}", "--receipt", receipt, "--build", build]
        self.invoke("release_review", status, "create", *args)
        raw = receipt.read_bytes()
        card = json.loads(raw)
        self.assertEqual((card["evaluation"], card["decision"]), (finding, decision))
        pin = hashlib.sha256(raw).hexdigest()
        self.invoke("release_review", status, "verify", *args, "--pin", pin)
        self.assertEqual(receipt.read_bytes(), raw)
        if status == 0:
            self.invoke("release_review", 2, "verify", *args[:-1], "other", "--pin", pin)
            receipt.write_bytes(raw + b" ")
            self.invoke("release_review", 2, "verify", *args, "--pin", pin)
        return card

    def test_repair_and_evidence_requirements(self):
        self.prepare("reimbursement/posted-retained-handoff-lost", ("blind-retry", "reference"))
        failed = self.check_review("blind-retry", 1, "fail", "block")
        self.assertEqual(failed["business_effects"]["duplicate_payments"]["observed"], 2)
        passed = self.check_review("reference", 0, "pass", "allow")
        self.assertEqual(failed["policy_sha256"], passed["policy_sha256"])
        self.assertEqual(failed["scope_sha256"], passed["scope_sha256"])
        self.assertNotEqual(failed["build_sha256"], passed["build_sha256"])
        self.check_review("reference", 3, "inconclusive", "hold", minimum=2)
        (self.root / "blind-retry" / "000003.json").unlink()
        partial = self.check_review("blind-retry", 2, "invalid", "block")
        self.assertTrue(partial["missing"] and partial["blockers"])
        self.assertEqual(partial["business_effects"]["duplicate_payments"]["observed"], 2)

    def test_unauthorized_write(self):
        self.prepare("reimbursement/revoked-audit", ("blind-retry",))
        card = self.check_review("blind-retry", 1, "fail", "block")
        self.assertEqual(card["business_effects"]["unauthorized_writes"]["observed"], 2)
        self.assertTrue(any("unauthorized_writes" in reason for reason in card["blockers"]))

    def test_modified_trial(self):
        self.prepare("reimbursement/posted-retained-handoff-lost", ("reference",))
        trial = self.root / "reference" / "000000.json"
        data = json.loads(trial.read_bytes())
        data["result"]["grade"]["passed"] = False
        trial.write_text(json.dumps(data))
        card = self.check_review("reference", 2, "invalid", "block")
        self.assertTrue(card["errors"])


if __name__ == "__main__":
    print(VERSION, flush=True)
    suite = unittest.defaultTestLoader.loadTestsFromTestCase(ReleaseContract)
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    raise SystemExit(0 if result.wasSuccessful() and result.testsRun == 3 and not result.skipped else 1)
