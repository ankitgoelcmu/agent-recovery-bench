"""Synthetic offline checks. No production keys, network services or saved secrets."""
import json
import os
import shutil
import subprocess
import sys
import unittest

from arb_recovery_lab.tests import test_release_review


@unittest.skipUnless(shutil.which("ssh-keygen"), "OpenSSH required for signed fixtures")
class Origin(unittest.TestCase):
    setUp = test_release_review.Review.setUp
    fixture = test_release_review.Review.fixture
    check = test_release_review.Review.check
    create = test_release_review.Review.create

    def prepare(self, code=0):
        self.fixture("blind-retry" if code == 1 else "reference")
        if code == 3:
            self.policy.write_text(json.dumps(dict(self.rules, minimum=2)))
        self.pin = self.create(code)
        self.key = self.root / "issuer"
        self.artifact = self.root / "candidate.whl"
        self.artifact.write_bytes(b"synthetic build")
        self.signature = self.root / "signature"
        for name in ("issuer", "other"):
            subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-f", self.root / name],
                           check=True, timeout=15)
        self.inputs = {"--issuer": "ci@example.org", "--repository": "example/repo",
                       "--revision": "a"*40, "--artifact": self.artifact}
        message = subprocess.check_output(
            [sys.executable, "-m", "arb_recovery_lab.provenance", "--receipt", self.receipt,
             *self.flags(self.inputs)], timeout=15)
        self.assertEqual(json.loads(message)["receipt_sha256"], self.pin)
        self.signature.write_bytes(subprocess.check_output(
            ["ssh-keygen", "-q", "-Y", "sign", "-n", "arb-release-v1", "-f", self.key],
            input=message, timeout=15))
        self.inputs.update({"--issuer-key": self.key.with_suffix(".pub"),
                            "--require-origin": self.signature})

    @staticmethod
    def flags(options):
        return [item for key, value in options.items() if value is not None for item in (key, value)]

    def verify(self, code, changes=None, env=None):
        command = [sys.executable, "-m", "arb_recovery_lab.release_review", "verify", self.run_dir,
                   "--plan", self.plan, "--policy", self.policy, "--build", "private-build",
                   "--receipt", self.receipt, "--pin", self.pin, *self.flags(self.inputs | (changes or {}))]
        p = subprocess.run(command, env=env, capture_output=True, text=True, timeout=30)
        self.assertEqual(p.returncode, code, p.stdout + p.stderr)
        self.assertNotIn(str(self.root), p.stdout + p.stderr)
        if code == 4:
            self.assertIn("origin unverified", p.stdout)
            self.assertNotIn("allow", p.stdout)
        elif code != 2:
            self.assertIn("origin verified", p.stdout)

    def test_origin_binds_each_input(self):
        self.prepare()
        self.verify(0)
        renamed = self.root / "different.whl"
        renamed.write_bytes(self.artifact.read_bytes())
        for name, value in (("--issuer", "other@example.org"), ("--issuer", "*"),
                            ("--repository", "example/fork"), ("--revision", "b"*40),
                            ("--artifact", renamed), ("--issuer-key", self.root / "other.pub"),
                            ("--require-origin", self.root / "missing")):
            with self.subTest(field=name):
                self.verify(4, {name: value})
        self.verify(2, {"--require-origin": None})
        self.verify(4, env=dict(os.environ, PATH=str(self.root)))
        self.artifact.write_bytes(b"changed")
        self.verify(4)
        self.artifact.write_bytes(b"synthetic build")
        self.signature.write_bytes(b"invalid")
        self.verify(4)
        self.receipt.write_bytes(b"changed")
        self.verify(2)

    def test_receipt_substitution_and_hold(self):
        self.prepare(3)
        self.verify(3)
        self.receipt.unlink()
        self.policy.write_text(json.dumps(self.rules))
        self.pin = self.create(0)
        self.verify(4)

    def test_signed_failure_still_blocks(self):
        self.prepare(1)
        self.verify(1)
