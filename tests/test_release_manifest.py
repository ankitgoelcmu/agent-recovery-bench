import json
from pathlib import Path
from tempfile import TemporaryDirectory
import subprocess
import sys
import unittest

from examples.release_manifest import review
from recovery_bench.reporting import run


class ManifestTest(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory(prefix="PRIVATE-MARKER")
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        self.data = root / "private"
        self.data.mkdir()
        self.plan = root / "reviewed.json"
        self.path = root / "record.json"
        self.raw = self.data / "report.json"
        self.job = dict(revision="a"*40, run="123456789", attempt="1", policy="reference")
        self.prepare("reference")

    def prepare(self, policy):
        self.job["policy"] = policy
        report = run([policy], workflow="refund", suite="blackout")
        cases = [r["case"] for r in report["results"][0]["rows"]]
        self.plan.write_text(json.dumps(dict(seed=report["seed"], versions=report["versions"],
                                             required_cases=cases)))
        self.raw.write_text(json.dumps(report))

    def check(self, code, pin=None):
        status, summary = review(self.data, self.job, self.plan, self.path, pin)
        self.assertEqual(status, code)
        self.assertEqual(summary["verdict"], ("pass", "fail", "invalid")[code])
        for marker in ("PRIVATE-MARKER", "123456789", "a"*40, "observations"):
            self.assertNotIn(marker, json.dumps(summary))
        return summary.get("sha256")

    def test_repeat_and_failure(self):
        for code, policy in enumerate(("reference", "blind-retry")):
            self.prepare(policy)
            seal = self.check(code)
            self.check(code, seal)
            raw = self.path.read_bytes()
            self.check(2)
            self.path.unlink()
            self.assertEqual(self.check(code), seal)
            self.assertEqual(self.path.read_bytes(), raw)
            self.path.unlink()

    def test_changed_inputs(self):
        seal = self.check(0)
        self.check(2, "0"*64)
        self.job["attempt"] = "2"
        self.check(2, seal)
        self.job["attempt"] = "1"
        plan = json.loads(self.plan.read_text())
        self.plan.write_text(json.dumps(plan | {"required_cases": plan["required_cases"][:1]}))
        self.check(2, seal)
        self.plan.write_text(json.dumps(plan))
        raw = self.path.read_bytes()
        self.path.write_bytes(raw.replace(b'"pass"', b'"fail"'))
        self.check(2, seal)
        self.path.write_bytes(raw)
        self.raw.write_bytes(self.raw.read_bytes() + b" ")
        self.check(2, seal)
        self.raw.write_text('{"PRIVATE-MARKER":1}')
        self.check(2, seal)
        self.raw.unlink()
        self.check(2, seal)

    def cli(self, *args):
        return subprocess.run([sys.executable, "-m", "examples.release_manifest", *args],
                              text=True, capture_output=True, timeout=20)

    def test_cli_rejects_ambiguous_or_private_arguments(self):
        seal = self.check(0)
        args = ["--directory", self.data, "--plan", self.plan, "--manifest", self.path,
                "--pin", seal]
        for key, value in self.job.items():
            args.extend(["--" + key, value])
        valid = self.cli("verify", *args)
        self.assertEqual(valid.returncode, 0)
        self.assertEqual(json.loads(valid.stdout)["sha256"], seal)
        for extra in (["--attempt", "2"], ["--pin=bad"], ["--plan", self.raw],
                      ["--rev", "a"*40], ["--help"], ["--unknown", self.raw]):
            with self.subTest(option=extra[0]):
                result = self.cli("verify", *extra, *args)
                self.assertEqual(result.returncode, 2)
                self.assertEqual(result.stdout, "")
                self.assertEqual(result.stderr, "Invalid manifest arguments. Use --help for usage.\n")
        self.assertEqual(self.cli("--help").returncode, 0)
        self.check(0, seal)
