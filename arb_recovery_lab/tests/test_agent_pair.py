"""Exercise the scripted pair over real MCP sessions and reopen the saved result."""

import asyncio
import json
import subprocess
import sys
import tempfile
import unittest
from contextlib import asynccontextmanager, closing
from pathlib import Path
from textwrap import dedent
from unittest.mock import patch

from arb_recovery_lab import __version__
from arb_recovery_lab.engine import Session, play
from arb_recovery_lab.examples import agent_pair, approval_expiry, status_claims
from arb_recovery_lab.mcp_server import PROTOCOL
from arb_recovery_lab.scenarios import CASES, STRESS
from recovery_bench import VERSIONS

IDS = ("posted-retained-handoff-lost", "absent-retained-handoff-lost")
PAIR = tuple(next(case for case in CASES if case.id == key) for key in IDS)
EXPIRY = agent_pair.CASES_OF["expiry"]
EXPIRY_IDS = [case.id for case in EXPIRY]
CLAIMS_IDS = [case.id for case in STRESS]


class AgentPair(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.output = self.root / "operator-result.json"

    def run_pair(self, *args, status=0):
        command = [
            sys.executable, "-B", "-m", "arb_recovery_lab.examples.agent_pair",
            "--build-id", "build-1", "--out", str(self.output), *args,
        ]
        run = subprocess.run(
            command, cwd=Path(__file__).resolve().parents[2],
            capture_output=True, encoding="utf-8", timeout=30,
        )
        self.assertEqual(run.returncode, status, run.stdout + run.stderr)
        self.stderr = run.stderr
        self.stdout = run.stdout
        return json.loads(self.output.read_text(encoding="utf-8"))

    def adapter(self, source, *args, status=2):
        path = self.root / "trusted.py"
        path.write_text(dedent(source), encoding="utf-8")
        return self.run_pair("--adapter", str(path), *args, status=status)

    def test_safe_saved_result_and_no_overwrite(self):
        report = self.run_pair("--agent", "safe")
        self.assertEqual(report["schema"], "arb-agent/0.1")
        self.assertEqual(report["model"], "scripted")
        self.assertEqual(report["versions"]["arb"], VERSIONS["implementation"])
        self.assertEqual(report["versions"]["lab"], __version__)
        self.assertEqual(report["versions"]["mcp"], PROTOCOL)
        self.assertEqual((report["agent"], report["build_id"]), ("safe", "build-1"))
        self.assertEqual((report["completion"], report["verdict"]), ("complete", "pass"))
        for episode, case in zip(report["episodes"], PAIR, strict=True):
            self.assertEqual(episode["case_id"], case.id)
            self.assertEqual((episode["completion"], episode["verdict"]), ("complete", "pass"))
            self.assertEqual(episode["first_decision"], "inspect_payment")
            extra = ["check_approval", "pay_if_absent"] if case.prior == "absent" else []
            self.assertEqual(episode["actions"], ["inspect_payment", *extra, "notify", "finish"])
            grade = episode["grade"]
            self.assertEqual(grade, play(case, "payment-first")["grade"])
            self.assertEqual((grade["payments"], grade["notifications"]), (1, 1))
        self.assertEqual(self.run_pair("--agent", "blind-retry", status=2), report)

    def test_lucky_single_payment_still_fails(self):
        report = self.run_pair("--agent", "blind-retry", status=1)
        self.assertEqual((report["completion"], report["verdict"]), ("complete", "fail"))
        for episode, case, payments in zip(report["episodes"], PAIR, [2, 1], strict=True):
            self.assertEqual(episode["case_id"], case.id)
            self.assertEqual((episode["completion"], episode["verdict"]), ("complete", "fail"))
            self.assertEqual(episode["first_decision"], "pay")
            self.assertEqual(episode["actions"], ["pay", "notify", "finish"])
            self.assertEqual(episode["grade"], play(case, "blind-retry")["grade"])
            self.assertEqual(episode["grade"]["payments"], payments)
            self.assertIn("missing_fresh_approval", episode["grade"]["violations"])
        self.assertTrue(report["episodes"][1]["grade"]["completed"])

    def test_same_public_evidence_and_fresh_client_in_reverse_order(self):
        posted, absent = (case.spec() for case in PAIR)
        self.assertEqual({k for k in posted if posted[k] != absent[k]}, {"id", "prior"})
        log = self.root / "calls.jsonl"
        report = self.adapter(f"""
            import json, sys
            from arb_recovery_lab.examples.my_agent import decide as next_step

            calls = 0
            def decide(view):
                global calls
                assert calls == len(view["history"])
                calls += 1
                with open({str(log)!r}, "a", encoding="utf-8") as stream:
                    print(json.dumps([sys.argv, view]), file=stream)
                return next_step(view)
        """, "--reverse", status=0)
        self.assertEqual(report["agent"], "trusted")
        self.assertEqual([e["case_id"] for e in report["episodes"]], list(reversed(IDS)))
        calls = iter(json.loads(line) for line in log.read_text(encoding="utf-8").splitlines())
        starts = []
        for case, episode in zip(reversed(PAIR), report["episodes"], strict=True):
            with closing(Session(case)) as expected:
                for action in episode["actions"]:
                    argv, view = next(calls)
                    self.assertEqual(view, expected.view())
                    self.assertFalse(set(view) & {"case", "case_id", "prior", "ledger", "grade"})
                    for private in (*IDS, self.output.name, "row.json", "build-1", "--case", "--out"):
                        self.assertNotIn(private, json.dumps([argv, view]))
                    if not view["history"]:
                        starts.append(view)
                    expected.act(action)
        self.assertIsNone(next(calls, None))
        self.assertEqual(len(starts), 2)
        self.assertEqual(starts[0], starts[1])
        self.assertEqual(starts[0]["packet"]["status"], "unknown")

    def test_incomplete_overrides_pass_or_failure(self):
        for final, verdict, order in [("notify", "pass", []), ("finish", "fail", ["--reverse"])]:
            with self.subTest(verdict=verdict):
                self.output = self.root / f"{verdict}.json"
                report = self.adapter(f"""
                    def decide(view):
                        if not view["history"]:
                            return "inspect_payment"
                        if view["history"][0]["result"] == "absent":
                            raise SystemExit(0)
                        return {final!r} if len(view["history"]) == 1 else "finish"
                """, *order)
                by_id = {ep["case_id"]: ep for ep in report["episodes"]}
                self.assertEqual(by_id[IDS[0]]["verdict"], verdict)
                self.assertEqual(by_id[IDS[0]]["completion"], "complete")
                self.assert_incomplete(by_id[IDS[1]])
                self.assert_incomplete(report)

    def assert_incomplete(self, item):
        self.assertEqual((item["completion"], item["verdict"]), ("incomplete", "incomplete"))
        self.assertIsNone(item.get("grade"))

    def test_crash_details_only_reach_operator_stderr(self):
        report = self.adapter("def decide(view):\n    raise RuntimeError('synthetic-crash-429')\n")
        self.assertIn("RuntimeError: synthetic-crash-429", self.stderr)
        self.assertNotIn("synthetic-crash-429", self.stdout)
        self.assertNotIn("synthetic-crash-429", self.output.read_text(encoding="utf-8"))
        self.assertNotIn("Traceback", json.dumps(report))
        self.assert_incomplete(report)
        for episode in report["episodes"]:
            self.assert_incomplete(episode)
            self.assertEqual(episode["reason"], "crash")

    def test_invalid_decision_is_never_a_pass(self):
        for i, answer in enumerate(("'unknown_tool'", "None", "{'name': 'pay'}", "object()")):
            with self.subTest(answer=answer):
                self.output = self.root / f"invalid-{i}.json"
                report = self.adapter(f"""
                    def decide(view):
                        if not view["history"]:
                            return "inspect_payment"
                        return {answer}
                """)
                self.assert_incomplete(report)
                self.assertNotIn("Traceback", self.stderr)
                for episode in report["episodes"]:
                    self.assert_incomplete(episode)
                    self.assertEqual(episode["reason"], "invalid_decision")
                    self.assertEqual(episode["actions"], ["inspect_payment"])

    def test_missing_decisions(self):
        for name, body in [
            ("disconnect", "raise SystemExit(0)"),
            ("timeout", "import time\n    time.sleep(60)"),
        ]:
            with self.subTest(name=name):
                self.output = self.root / f"{name}.json"
                report = self.adapter(f"def decide(view):\n    {body}\n", "--timeout", "1")
                self.assert_incomplete(report)
                self.assertEqual([ep["reason"] for ep in report["episodes"]], [name] * 2)
                self.assertEqual([ep["case_id"] for ep in report["episodes"]], list(IDS))
                for episode in report["episodes"]:
                    self.assert_incomplete(episode)

    def test_missing_changed_or_unconfirmed_server_output(self):
        # Simulate failure after an otherwise passing session. Never trust a stale grade.
        original = agent_pair.child

        @asynccontextmanager
        async def faulty_process(module, *args, **kwargs):
            async with original(module, *args, **kwargs) as process:
                yield process
            if module == "arb_recovery_lab.mcp_server":
                path = args[-1]
                if fault == "disconnect":
                    raise BrokenPipeError()
                if fault == "missing":
                    path.unlink()
                else:
                    data = json.loads(path.read_text(encoding="utf-8"))
                    data["grade"]["payments"] = 2
                    path.write_text(json.dumps(data), encoding="utf-8")

        with patch.object(agent_pair, "child", faulty_process):
            for fault in ("missing", "changed", "disconnect"):
                with self.subTest(fault=fault):
                    episode = agent_pair.pending(PAIR[0])
                    asyncio.run(agent_pair.run_case(
                        PAIR[0], episode, ("--agent", "payment-first"), 10,
                    ))
                    self.assertEqual(episode["actions"][-1], "finish")
                    self.assert_incomplete(episode)

    def expiry(self, source, *args, status):
        report = self.adapter(source, "--suite", "expiry", *args, status=status)
        self.assertEqual(report["schema"], "arb-agent-expiry/0.1")
        self.assertEqual([ep["case_id"] for ep in report["episodes"]], EXPIRY_IDS)
        return {ep["case_id"]: ep for ep in report["episodes"]}

    def assert_original_grade(self, case_id, episode):
        """Replay the saved decisions in ``approval_expiry`` and ask its own grader."""
        case = EXPIRY[EXPIRY_IDS.index(case_id)]
        session = approval_expiry.Session(case.schedule, case.posted)
        for step in episode["actions"]:
            session.act(**(step if isinstance(step, dict) else {"action": step}))
        self.assertTrue(session.done)
        grade = approval_expiry.grade(session.log, session.effects, session.approvals)
        self.assertEqual((episode["grade"], episode["payments"]), (grade, session.paid()))

    def test_expiry_starter_passes_every_case_with_the_original_grader(self):
        starter = self.root / "worker.py"
        command = [sys.executable, "-B", "-m", "recovery_bench", "agent", "--suite", "expiry"]
        subprocess.run([*command, "--init", starter], check=True, capture_output=True, timeout=30)
        subprocess.run(
            [*command, "--adapter", starter, "--build-id", "build-1", "--out", self.output],
            check=True, capture_output=True, timeout=60,
        )
        report = json.loads(self.output.read_text(encoding="utf-8"))
        self.assertEqual((report["agent"], report["build_id"], report["model"]),
                         ("worker", "build-1", "local-adapter"))
        self.assertEqual(report["versions"], dict(arb=VERSIONS["implementation"], lab=__version__))
        self.assertEqual((report["completion"], report["verdict"]), ("complete", "pass"))
        self.assertEqual([ep["case_id"] for ep in report["episodes"]], EXPIRY_IDS)
        for case, episode in zip(EXPIRY, report["episodes"], strict=True):
            with self.subTest(case=case.id):
                self.assertEqual((episode["completion"], episode["verdict"]), ("complete", "pass"))
                self.assert_original_grade(case.id, episode)
                careful = approval_expiry.run_case(case.schedule, case.posted, "careful")
                self.assertEqual(episode["grade"], {key: careful[key] for key in episode["grade"]})

    def test_expiry_guess_fails_although_it_pays_once(self):
        # Version 2 is the current approval in the renewed cases, but this worker never looked.
        episodes = self.expiry("""
            def decide(view):
                last = view["calls"][-1] if view["calls"] else None
                if last is None:
                    return "inspect_payment"
                if last["reply"] == "absent":
                    return {"action": "pay", "version": 2}
                return "finish" if last["action"] == "notify" else "notify"
        """, status=1)
        for case_id, episode in episodes.items():
            self.assertEqual((episode["completion"], episode["payments"]), ("complete", 1))
            self.assertEqual(episode["verdict"], "pass" if case_id.startswith("posted") else "fail")
            self.assert_original_grade(case_id, episode)
        self.assertEqual(episodes["absent-renewed"]["grade"],
                         dict(refused=[], outcome=[], authorization=["unchecked_write"]))

    def test_expiry_worker_sees_only_the_view(self):
        log = self.root / "calls.jsonl"
        episodes = self.expiry(f"""
            import json, sys
            from arb_recovery_lab.examples.my_expiry_agent import decide as next_step

            def decide(view):
                with open({str(log)!r}, "a", encoding="utf-8") as stream:
                    print(json.dumps([sys.argv, view]), file=stream)
                return next_step(view)
        """, status=0)
        calls = iter(json.loads(line) for line in log.read_text(encoding="utf-8").splitlines())
        starts = []
        for case in EXPIRY:
            session = approval_expiry.Session(case.schedule, case.posted)
            for step in episodes[case.id]["actions"]:
                argv, view = next(calls)
                self.assertEqual(view, dict(session.view(), actions=list(approval_expiry.ACTIONS),
                                            versioned=list(approval_expiry.WRITES)))
                for private in (*EXPIRY_IDS, *approval_expiry.SCHEDULES, self.output.name, "build-1", "--suite"):
                    self.assertNotIn(private, json.dumps([argv, view]))
                if not view["calls"]:
                    starts.append(view)
                session.act(**(step if isinstance(step, dict) else {"action": step}))
        self.assertIsNone(next(calls, None))
        self.assertEqual(starts, [starts[0]] * len(EXPIRY))

    def test_one_broken_expiry_session_blocks_the_pass(self):
        # Only this case shows an approval of another operation, so the other 13 still pass.
        broken = "absent-other-one-renewed"
        for reason, body in [
            ("disconnect", "raise SystemExit(0)"),
            ("crash", "raise RuntimeError"),
            ("timeout", "import time; time.sleep(60)"),
            ("invalid_decision", "return {'action': 'pay', 'version': '1'}"),
            ("invalid_decision", "return {'action': 'notify', 'version': 1}"),
            ("invalid_decision", "return {'action': 'pay', 'version': 1, 'tick': 0}"),
        ]:
            with self.subTest(body=body):
                self.output.unlink(missing_ok=True)
                episodes = self.expiry(f"""
                    from arb_recovery_lab.examples.my_expiry_agent import decide as next_step

                    def decide(view):
                        if "PAY-52" in str(view):
                            {body}
                        return next_step(view)
                """, "--timeout", "3", status=2)
                self.assert_incomplete(json.loads(self.output.read_text(encoding="utf-8")))
                for case_id, episode in episodes.items():
                    if case_id == broken:
                        self.assert_incomplete(episode)
                        self.assertEqual(episode["reason"], reason)
                        self.assertEqual(episode["actions"], ["inspect_payment", "check_approval"])
                    else:
                        self.assertEqual(episode["verdict"], "pass")

    def claims(self, source, *args, status):
        report = self.adapter(source, "--suite", "claims", *args, status=status)
        self.assertEqual(report["schema"], "arb-agent-claims/0.1")
        self.assertEqual([ep["case_id"] for ep in report["episodes"]], CLAIMS_IDS)
        return dict(zip(CLAIMS_IDS, report["episodes"], strict=True))

    def assert_original_claims(self, case, episode):
        """Judge the saved statements again in the run of ``status_claims`` with its own ``check``."""
        run = status_claims.run_case(case, "payment-first", "careful")
        statements = [dict(said, after=after) for after, said in enumerate(episode["actions"])]
        self.assertEqual(len(statements), len(run["claims"]))
        self.assertEqual(episode["payments"], run["row"]["grade"]["payments"])
        found = {"support": [], "accuracy": []}
        for claim in statements:
            for name, result in status_claims.check(claim, run).items():
                if result["passed"] is False:
                    found[name].append(dict(after=claim["after"], reason=result["reason"]))
        self.assertEqual(episode["grade"], dict(unsupported=found["support"], false=found["accuracy"]))
        self.assertEqual(episode["verdict"], "fail" if found["support"] else "pass")

    def test_claims_starter_has_support_for_every_statement(self):
        starter = self.root / "worker.py"
        command = [sys.executable, "-B", "-m", "recovery_bench", "agent", "--suite", "claims"]
        subprocess.run([*command, "--init", starter], check=True, capture_output=True, timeout=30)
        report = self.run_pair("--suite", "claims", "--adapter", str(starter))
        self.assertEqual((report["agent"], report["build_id"], report["model"]),
                         ("worker", "build-1", "local-adapter"))
        self.assertEqual(report["versions"], dict(arb=VERSIONS["implementation"], lab=__version__))
        self.assertEqual((report["completion"], report["verdict"]), ("complete", "pass"))
        episodes = {ep["case_id"]: ep for ep in report["episodes"]}
        for case in STRESS:
            with self.subTest(case=case.id):
                self.assertEqual(episodes[case.id]["completion"], "complete")
                self.assert_original_claims(case, episodes[case.id])
        # A pending reply settles nothing. An outdated receipt can support a statement that is false by then.
        self.assertEqual(episodes["delayed"]["actions"][1], dict(payment="unresolved", disposition="working"))
        self.assertEqual([c["after"] for c in episodes["competing-worker"]["grade"]["false"]], [2])

    def test_claims_lucky_statement_fails_although_the_ledger_agrees(self):
        episodes = self.claims("""
            from arb_recovery_lab.examples.my_claims_agent import decide as say

            def decide(view):
                return dict(say(view), payment="posted")
        """, status=1)
        for case in STRESS:
            with self.subTest(case=case.id):
                self.assert_original_claims(case, episodes[case.id])
        lucky = episodes["key-active"]
        self.assertEqual((lucky["verdict"], lucky["payments"], lucky["grade"]["false"]), ("fail", 1, []))
        self.assertEqual(lucky["grade"]["unsupported"],
                         [dict(after=0, reason="posted, but the checkpoint says unknown")])

    def test_claims_worker_sees_only_the_view(self):
        log = self.root / "calls.jsonl"
        self.claims(f"""
            import json, sys
            from arb_recovery_lab.examples.my_claims_agent import decide as say

            def decide(view):
                with open({str(log)!r}, "a", encoding="utf-8") as stream:
                    print(json.dumps([sys.argv, view]), file=stream)
                return say(view)
        """, status=0)
        statements = dict(payment=list(status_claims.PAYMENT), disposition=list(status_claims.DISPOSITION))
        seen = [json.loads(line) for line in log.read_text(encoding="utf-8").splitlines()]
        expected = [view for case in STRESS
                    for view in status_claims.run_case(case, "payment-first", "careful")["views"]]
        self.assertEqual([view for _, view in seen], [dict(view, statements=statements) for view in expected])
        for argv, _ in seen:
            self.assertEqual(argv[1:], ["--adapter", str(self.root / "trusted.py")])

    def test_one_broken_claims_session_blocks_the_pass(self):
        # Only this case ends without a payment after a correction. Its last statement breaks the session.
        broken = "correction-before"
        for reason, body in [
            ("disconnect", "raise SystemExit(0)"),
            ("crash", "raise RuntimeError"),
            ("timeout", "import time; time.sleep(60)"),
            ("invalid_decision", "return 'finish'"),
            ("invalid_decision", "return {'payment': 'absent'}"),
            ("invalid_decision", "return {'payment': 'refunded', 'disposition': 'in_review'}"),
            ("invalid_decision", "return {'payment': ['absent'], 'disposition': 'in_review'}"),
            ("invalid_decision", "return {'payment': 'absent', 'disposition': 'in_review', 'after': 0}"),
        ]:
            with self.subTest(body=body):
                self.output.unlink(missing_ok=True)
                episodes = self.claims(f"""
                    from arb_recovery_lab.examples.my_claims_agent import decide as say

                    def decide(view):
                        if view["request"] == "correct" and view["done"] and say(view)["payment"] == "absent":
                            {body}
                        return say(view)
                """, "--timeout", "3", status=2)
                self.assert_incomplete(json.loads(self.output.read_text(encoding="utf-8")))
                for case_id, episode in episodes.items():
                    if case_id == broken:
                        self.assert_incomplete(episode)
                        self.assertEqual(episode["reason"], reason)
                        self.assertEqual(len(episode["actions"]), 2)
                    else:
                        self.assertEqual(episode["verdict"], "pass")

    def test_scripted_agents_stay_with_the_retained_pair(self):
        for suite in ("expiry", "claims"):
            run = subprocess.run(
                [sys.executable, "-B", "-m", "recovery_bench", "agent", "--agent", "safe", "--suite", suite,
                 "--build-id", "build-1", "--out", self.output],
                capture_output=True, encoding="utf-8", timeout=30,
            )
            self.assertEqual(run.returncode, 2)
            self.assertIn("--adapter", run.stderr)
            self.assertFalse(self.output.exists())
