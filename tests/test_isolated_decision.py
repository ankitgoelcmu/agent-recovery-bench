"""Protocol checks only. The Docker smoke test runs separately on Linux."""
import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from examples import isolated_decision as bridge


class Isolation(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        (root / "candidate.py").write_text("raise AssertionError()")
        (root / "image.id").write_text("sha256:" + "1"*64)
        override = patch.object(bridge, "ROOT", root)
        override.start()
        self.addCleanup(override.stop)

    def simulate(self, output, code=0):
        view = dict(actions=["inspect_payment"])
        def run(command, **kw):
            if command[1] == "rm":
                return
            for flag in ("--network=none", "--read-only", "--pull=never", "--cap-drop=ALL"):
                self.assertIn(flag, command)
            self.assertEqual(command.count("--mount"), 1)
            self.assertTrue(command[command.index("--mount")+1].endswith("candidate.py,dst=/agent.py,readonly"))
            self.assertEqual(json.loads(kw["input"]), view)
            self.assertLessEqual(kw["timeout"], 6)
            if output is None:
                raise subprocess.TimeoutExpired(command, 6)
            kw["stdout"].write(output)
            return subprocess.CompletedProcess(command, code)
        with patch.object(subprocess, "run", side_effect=run) as mock:
            try:
                return bridge.decide(view)
            finally:
                self.assertEqual(mock.call_args.args[0][:3], ["docker", "rm", "-f"])

    def test_bridge(self):
        self.assertEqual(self.simulate(b'"inspect_payment"'), "inspect_payment")
        for output in (b"", b"{", b'"not_allowed"', b'"inspect_payment"'+b' '*4096):
            with self.assertRaises(ValueError):
                self.simulate(output)
        with self.assertRaises(ValueError):
            self.simulate(b'"inspect_payment"', 1)
        with self.assertRaises(subprocess.TimeoutExpired):
            self.simulate(None)
