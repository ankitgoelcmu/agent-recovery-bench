"""Check a trusted adapter against a scripted retained-pair policy over real MCP."""
import argparse
from contextlib import redirect_stdout
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from arb_recovery_lab.examples import agent_pair, my_agent


def observe(*options):
    """Record the public views at the worker boundary and reopen the operator report."""
    views = []
    ask = agent_pair.ask_agent

    async def record(worker, view):
        if view is not None:
            views.append(view)
        return await ask(worker, view)

    parser = argparse.ArgumentParser()
    agent_pair.configure(parser)
    with TemporaryDirectory() as folder:
        path = Path(folder) / "operator-result.json"
        args = parser.parse_args([*options, "--build-id", "conformance", "--out", str(path)])
        with patch.object(agent_pair, "ask_agent", record), redirect_stdout(StringIO()):
            code = agent_pair.execute(args, parser)
        report = json.loads(path.read_text(encoding="utf-8"))
    # The adapter name and model label identify the implementation, not its behavior.
    return code, views, report["completion"], report["verdict"], report["episodes"]


def check_adapter(adapter, script="safe"):
    """Require parity, including the expected failure of a blind-retry adapter."""
    check = unittest.TestCase()
    _, expected_views, _, _, expected_episodes = observe("--agent", script)
    actual = observe("--adapter", str(adapter))
    code, views, completion, verdict, episodes = actual
    check.assertEqual((code, completion, verdict),
                      (0, "complete", "pass") if script == "safe" else (1, "complete", "fail"))
    check.assertEqual([e["case_id"] for e in episodes], [c.id for c in agent_pair.PAIR])
    check.assertEqual([e["grade"]["payments"] for e in episodes],
                      [1, 1] if script == "safe" else [2, 1])
    check.assertEqual([e["grade"]["notifications"] for e in episodes], [1, 1])
    starts = [view for view in views if not view["history"]]
    check.assertEqual(len(starts), 2)
    check.assertEqual(starts[0], starts[1])
    check.assertEqual(starts[0]["packet"]["status"], "unknown")
    for view in views:
        check.assertEqual(set(view), {"worker", "packet", "request", "message",
                                      "history", "actions", "remaining", "done"})
    check.assertEqual(views, expected_views, "public evidence differs")
    check.assertEqual(episodes, expected_episodes, "decisions or grades differ")


class RetainedConformance(unittest.TestCase):
    def test_starter(self):
        check_adapter(my_agent.__file__)

    def test_extra_inspection_breaks_parity_even_when_both_cases_pass(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / "extra.py"
            path.write_text(
                'from arb_recovery_lab.examples.my_agent import decide as starter\n'
                'def decide(view):\n'
                '    return "inspect_payment" if len(view["history"]) == 1 else starter(view)\n',
                encoding="utf-8",
            )
            with self.assertRaisesRegex(AssertionError, "public evidence differs"):
                check_adapter(path)

    def test_blind_retry_is_a_completed_failure(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / "blind.py"
            path.write_text('from arb_recovery_lab.policies import builtin\n'
                            'decide = builtin("blind-retry")\n', encoding="utf-8")
            check_adapter(path, "blind-retry")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("adapter", type=Path)
    parser.add_argument("--script", choices=agent_pair.SCRIPTS, default="safe")
    args = parser.parse_args()
    check_adapter(args.adapter, args.script)
    print(f"Both retained cases match {args.script}.")
