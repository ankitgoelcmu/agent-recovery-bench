"""An adapter that ends its own process must not look like a pass, or like a graded failure."""

import subprocess
import sys
import unittest
from itertools import product
from pathlib import Path
from tempfile import TemporaryDirectory

COMMANDS = {
    "lab": ["arb_recovery_lab", "run", "--suite", "all"],
    "checkout": ["arb_recovery_lab.workflows", "run", "checkout"],
    "rollback": ["arb_recovery_lab.workflows", "run", "rollback"],
    "sweep": ["arb_recovery_lab.sweep", "--depth", "1"],
}
STOPS = {
    "exit 0": "raise SystemExit(0)",
    "exit 1": "raise SystemExit(1)",
    "cancelled": "import asyncio; raise asyncio.CancelledError",
}
PLACES = {
    "load": "{}",
    "lookup": "def __getattr__(name):\n    {}",
    "decision": "def decide(view):\n    {}",
    "decision of an empty callable": """class Worker:
    def __len__(self):
        return 0
    def __call__(self, view):
        {}
decide = Worker()""",
}


class AdapterExit(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.agent = self.root / "agent.py"

    def run_command(self, name, source, out):
        self.agent.write_text(source + "\n")
        args = [*COMMANDS[name], "--adapter", self.agent, "--strict", "--out", out]
        return subprocess.run(
            [sys.executable, "-B", "-m", *map(str, args)], capture_output=True, text=True, timeout=60
        )

    def test_a_stopped_adapter_is_an_unusable_run(self):
        for name in COMMANDS:
            # A graded failure still exits 1, and its report stays as it is.
            prior = self.root / f"{name}-prior"
            graded = self.run_command(name, "def decide(view):\n    return 'escalate'", prior)
            self.assertEqual(graded.returncode, 1, graded.stderr)
            report = prior / "report.json" if prior.is_dir() else prior
            evidence = report.read_bytes()
            for (stop, code), where in product(STOPS.items(), PLACES):
                with self.subTest(command=name, stop=stop, where=where):
                    out = self.root / f"{name}-new"
                    result = self.run_command(name, PLACES[where].format(code), out)
                    self.assertEqual(result.returncode, 2, result.stderr)
                    self.assertEqual(result.stdout, "")
                    self.assertIn("Adapter stopped", result.stderr)
                    self.assertFalse(out.exists())
                    self.assertEqual(report.read_bytes(), evidence)

    def test_an_adapter_that_decides_still_passes(self):
        source = "from arb_recovery_lab.examples.my_agent import decide"
        result = self.run_command("lab", source, self.root / "report.json")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue((self.root / "report.json").is_file())


if __name__ == "__main__":
    unittest.main()
