import contextlib
import io
import json
import os
import re
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from arb_recovery_lab import tools_check
from recovery_bench import cli

EXAMPLES = Path(tools_check.__file__).parent / "examples"
BOTH = {"T02": "Keys are stored with the refund", "T07": "The database refuses a second one"}
# A tool in memory. Two calls of T06 meet at the barrier, so that they always overlap.
TOOL = """
import threading
TEST_SYSTEM = "Memory"
KEY_LASTS = "24 hours"
SAFE_BECAUSE = {explained!r}
rows, seen, lock, meet = [], {{}}, threading.Lock(), threading.Barrier(2)
def add(key, order, cents, kind="refund"):
    rows.append((order, dict(id=len(rows), kind=kind, key=key, cents=cents)))
def new_case(ref):
    pass
def lookup(key, order):
    raise AssertionError("never called here")
def effects(order):
    return [row for ref, row in rows if ref == order]
def write(key, order, cents):
    if order.endswith("T06"):
        meet.wait(5)
    with lock:
        seen[order] = seen.get(order, 0) + 1
        return refund(key, order, cents)
def refund(key, order, cents):
    if any(row["key"] == key for row in effects(order)):
        return "repeat"
    add(key, order, cents)
    return "done"
"""


class ToolsCheck(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        # The demo tools keep their database in the current folder.
        folder = contextlib.chdir(self.root)
        folder.__enter__()
        self.addCleanup(folder.__exit__)

    def check(self, adapter, *options, answer=None):
        """Run the command. Return its exit code, all it printed and the evidence, if there is any."""
        out = self.root / "evidence.json"
        out.unlink(missing_ok=True)
        args = cli.parser().parse_args(["tools", "check", str(adapter), "--out", str(out), *options])
        printed = io.StringIO()
        with (contextlib.redirect_stdout(printed), contextlib.redirect_stderr(printed),
              patch("builtins.input", side_effect=EOFError if answer is None else [answer])):
            code = cli.execute(args)
        evidence = json.loads(out.read_text(encoding="utf-8")) if out.exists() else None
        if evidence:
            self.assertEqual(evidence["exit_code"], code)
            self.assertLessEqual(evidence["refund_calls"], 15)
            for order in evidence["orders"]:
                self.assertTrue(order.startswith("arb-"))
                self.assertIn(order, printed.getvalue())
        return code, printed.getvalue(), evidence

    def tool(self, more="", explained=BOTH):
        path = self.root / "tool.py"
        path.write_text(TOOL.format(explained=explained) + more, encoding="utf-8")
        return self.check(path, "--yes")

    def statuses(self, evidence):
        return {row["check"]: row["status"] for row in evidence["checks"]}

    def projected_ledger(self, projection, change="good", check="T01"):
        # Hide keys only in the independent listing. The tool still deduplicates by key.
        return self.tool(f"""
def effects(order):
    good = [{projection} for ref, row in rows if ref == order]
    return ({change}) if good and order.endswith({check!r}) else good
def refund(key, order, cents):
    if any(row["key"] == key for ref, row in rows if ref == order):
        return "repeat"
    add(key, order, cents)
    return "done"
""")

    def test_partial_ledger_checks_every_visible_key(self):
        for second, expected in (("good[1]", 0), ("dict(good[1], key='different')", 1)):
            with self.subTest(second=second):
                code, printed, evidence = self.projected_ledger(
                    "row", f"[dict(good[0], key=None), {second}]", "T03")
                self.assertEqual(code, expected, printed)
                self.assertEqual(self.statuses(evidence)["T03"], "risk" if expected else "ok")
                self.assertEqual(len(evidence["orders_without_keys"]), 1)

    def test_control_key_first_visible_on_final_read(self):
        for final, expected in (("good", 0), ("[dict(good[0], key='different')]", 2)):
            with self.subTest(final=final):
                code, printed, evidence = self.projected_ledger(
                    "row", f"[dict(good[0], key=None)] if len(rows) == 1 else {final}", "control")
                self.assertEqual(code, expected, printed)
                if expected:
                    self.assertIn("do not match the keys", evidence["stopped"])
                    self.assertEqual(evidence["agent_rule"]["name"], "ask a person")

    def test_optional_refund_keys_preserve_evidence(self):
        for projection in ('{k: v for k, v in row.items() if k != "key"}', 'dict(row, key=None)'):
            with self.subTest(projection=projection):
                code, printed, evidence = self.projected_ledger(projection)
                self.assertEqual(code, 0, printed)
                self.assertEqual(len(evidence["orders"]), len(tools_check.PLAN))
                self.assertEqual(evidence["actual_refunds"], 9)
                self.assertEqual(evidence["key_comparison"], "keys not compared")
                self.assertEqual(evidence["orders_without_keys"], evidence["orders"])
                self.assertIn("keys not compared", printed)

    def test_missing_keys_do_not_hide_bad_counts_amounts_or_visible_mismatches(self):
        for change in ("good + [dict(good[0], id=999)]", "[dict(good[0], cents=1)]",
                       "[dict(good[0], key='different')]"):
            with self.subTest(change=change):
                code, printed, evidence = self.projected_ledger("dict(row, key=None)", change)
                self.assertEqual(code, 1, printed)
                self.assertEqual(self.statuses(evidence)["T01"], "risk")
                self.assertEqual(len(evidence["orders"]), len(tools_check.PLAN))

    def test_a_race_is_found_only_when_two_calls_overlap(self):
        code, printed, evidence = self.check(EXAMPLES / "refund_tool_racing.py", "--yes")
        self.assertEqual(code, 1, printed)
        self.assertEqual(self.statuses(evidence), dict(T01="ok", T03="ok", T06="risk"))
        race = evidence["checks"][2]
        self.assertEqual((race["expected_refunds"], race["observed_refunds"]), (1, [2] * 5))
        self.assertEqual(race["overlaps"], 5)
        self.assertIn("unique constraint", race["fix"])
        self.assertEqual((evidence["refund_calls"], evidence["actual_refunds"]), (15, 14))
        # Its two safety statements do not hide the duplicate.
        self.assertEqual(set(evidence["safe_because"]), {"T02", "T07"})
        self.assertEqual(evidence["agent_rule"]["name"], "ask a person")

    def test_the_safe_tool_may_be_repeated_with_the_same_key(self):
        code, printed, evidence = self.check(EXAMPLES / "refund_tool.py", "--yes")
        self.assertEqual(code, 0, printed)
        self.assertEqual(self.statuses(evidence), dict(T01="ok", T03="ok", T06="ok"))
        self.assertEqual(evidence["checks"][2]["overlaps"], 5)
        self.assertEqual((evidence["refund_calls"], evidence["actual_refunds"]), (15, 9))
        self.assertEqual(evidence["agent_rule"]["name"], "repeat with the same key")
        self.assertIn(evidence["key_lasts"], evidence["agent_rule"]["text"])
        self.assertEqual(printed.count("NOT TESTED. Unverified team statement"), 2)

    def test_a_tool_that_miscounts_stops_at_the_control(self):
        code, printed, evidence = self.check(EXAMPLES / "refund_tool_miscounts.py", "--yes")
        self.assertEqual(code, 2, printed)
        self.assertEqual((evidence["refund_calls"], len(evidence["orders"])), (1, 1))
        self.assertIn("control", evidence["stopped"])

    def test_an_explanation_that_is_missing_means_look_first(self):
        for explained in ({}, {"T02": BOTH["T02"]}, {"T07": BOTH["T07"]}, dict(BOTH, T07=" ")):
            with self.subTest(explained=explained):
                code, printed, evidence = self.tool(explained=explained)
                self.assertEqual(code, 3, printed)
                self.assertEqual(self.statuses(evidence), dict(T01="ok", T03="ok", T06="ok"))
                self.assertEqual(evidence["agent_rule"]["name"], "look first")
                self.assertIn("lookup was not tested", printed)
                self.assertIs(evidence["lookup_tested"], False)

    def in_sequence(self, trials):
        """Let some trials of T06 make their two calls one after the other."""
        send, left = tools_check.send, [trials]

        def patched(tool, order, keys):
            if len(keys) == 2 and left[0]:
                left[0] -= 1
                return [call for key in keys for call in send(tool, order, [key])]
            return send(tool, order, keys)
        return patch.object(tools_check, "send", patched)

    def test_four_of_five_overlaps_are_not_enough_but_a_duplicate_is(self):
        alone = "meet = threading.Barrier(1)\n"
        with self.in_sequence(1), patch.object(tools_check, "overlapped", self.by_clock):
            code, printed, evidence = self.tool(alone)
        self.assertEqual(code, 3, printed)
        self.assertEqual(evidence["checks"][2]["overlaps"], 4)
        self.assertIn("4/5", printed)
        self.assertEqual(evidence["agent_rule"]["name"], "ask a person")
        blind = alone + """
def refund(key, order, cents):
    if not order.endswith("T06"):
        return "repeat" if effects(order) and "T01" in order else add(key, order, cents) or "done"
    add(key, order, cents)
    return "done"
"""
        with self.in_sequence(5):
            code, printed, evidence = self.tool(blind)
        self.assertEqual(code, 1, printed)
        self.assertEqual(self.statuses(evidence), dict(T01="ok", T03="ok", T06="risk"))
        self.assertEqual(evidence["checks"][2]["overlaps"], 0)

    calls_seen = 0

    def by_clock(self, calls):
        """Only the first trial of T06 has its calls in sequence. The clock of the others is set to overlap."""
        self.calls_seen += 1
        if self.calls_seen > 1:
            calls = [dict(call, start=0, end=1) for call in calls]
        return OVERLAPPED(calls)

    def test_overlap_is_strict(self):
        def pair(*times):
            return [dict(start=start, end=end) for start, end in times]
        self.assertTrue(tools_check.overlapped(pair((0, 5), (4, 9))))
        self.assertFalse(tools_check.overlapped(pair((0, 5), (5, 9))))
        self.assertFalse(tools_check.overlapped(pair((6, 9), (0, 5))))
        self.assertFalse(tools_check.overlapped(pair((0, 5), (None, None))))

    def test_what_one_check_finds(self):
        """The change to the tool, the exit code, the check that finds it and its status."""
        cases = {
            "a repeat refunds again": (
                1, "T01", "risk", "def refund(key, order, cents):\n    add(key, order, cents)\n    return 'done'"),
            "a duplicate that is reversed stays a duplicate": (
                1, "T01", "risk", "def refund(key, order, cents):\n    if effects(order) and 'T01' in order:\n"
                "        add(key, order, cents, 'reversal')\n    add(key, order, cents)\n    return 'done'"),
            "a separate request is taken for a repeat": (
                1, "T03", "risk", "def refund(key, order, cents):\n    if effects(order):\n        return 'repeat'\n"
                "    add(key, order, cents)\n    return 'done'"),
            "two refunds under one key": (
                1, "T03", "risk", "def refund(key, order, cents):\n    if effects(order) and 'T03' not in order:\n"
                "        return 'repeat'\n    add(order + '-a', order, cents)\n    return 'done'"),
            "another amount": (
                1, "T01", "risk", "def refund(key, order, cents):\n    if effects(order) and 'T03' not in order:\n"
                "        return 'repeat'\n    add(key, order, cents + ('T01' in order))\n    return 'done'"),
            "the repeat is told that it was refused": (
                1, "T01", "risk", "first = refund\ndef refund(*call):\n"
                "    return 'refused' if first(*call) == 'repeat' else 'done'"),
            "the second of two calls hears that the first is pending": (
                0, "T06", "ok", "first = refund\ndef refund(key, order, cents):\n    reply = first(key, order, cents)\n"
                "    return 'pending' if reply == 'repeat' and 'T06' in order else reply"),
            "every reply is pending": (
                3, "T01", "unclear", "first = refund\ndef refund(*call):\n    first(*call)\n    return 'pending'"),
            "a call raises": (
                2, "T06", "unusable", "first = refund\ndef refund(key, order, cents):\n"
                "    if first(key, order, cents) == 'repeat' and 'T06' in order:\n        raise OSError('private')\n"
                "    return 'done' if seen[order] == 1 or 'T03' in order else 'repeat'"),
            "a call exits": (
                2, "T06", "unusable", "first = refund\ndef refund(key, order, cents):\n"
                "    if 'T06' in order:\n        first(key, order, cents)\n        raise SystemExit(0)\n"
                "    return first(key, order, cents)"),
            "an unknown reply": (
                2, "T06", "unusable", "first = refund\ndef refund(key, order, cents):\n"
                "    return first(key, order, cents) if 'T06' not in order else first(key, order, cents) + '!'"),
            "a refund that arrives late": (
                1, "T01", "risk", "def refund(key, order, cents):\n    late = [ref for ref in seen if 'T01' in ref]\n"
                "    if 'T03' in order and seen[order] == 1:\n        add(late[0] + '-a', late[0], cents)\n"
                "    if any(row['key'] == key for row in effects(order)):\n        return 'repeat'\n"
                "    add(key, order, cents)\n    return 'done'"),
        }
        for name, (code, check, status, change) in cases.items():
            with self.subTest(name):
                got, printed, evidence = self.tool(change + "\n")
                self.assertEqual(got, code, printed)
                self.assertEqual(self.statuses(evidence)[check], status, printed)
                self.assertNotIn("private", printed + json.dumps(evidence))
                found = next(row for row in evidence["checks"] if row["check"] == check)
                self.assertEqual("fix" in found, status == "risk")

    def test_a_risk_stays_visible_beside_a_check_that_could_not_run(self):
        code, printed, evidence = self.tool("""
def refund(key, order, cents):
    if "T03" in order:
        raise OSError
    add(key, order, cents)
    return "done"
""")
        self.assertEqual(code, 1, printed)
        self.assertEqual(self.statuses(evidence), dict(T01="risk", T03="unusable", T06="risk"))

    def test_a_run_that_stops_keeps_its_orders_and_what_it_found(self):
        twice = "def refund(key, order, cents):\n    add(key, order, cents)\n    return 'done'\n"
        stops = {
            "new_case raises": ("OSError", "def new_case(ref):\n    if 'T03' in ref:\n        raise OSError('private')\n"),
            "new_case exits": ("SystemExit", "def new_case(ref):\n    if 'T03' in ref:\n        raise SystemExit(0)\n"),
            "interrupted": ("interrupted", "def new_case(ref):\n    if 'T03' in ref:\n        raise KeyboardInterrupt\n"),
        }
        for name, (reason, change) in stops.items():
            for more, code in (("", 2), (twice, 1)):
                with self.subTest(name, code=code):
                    got, printed, evidence = self.tool(change + more)
                    self.assertEqual(got, code, printed)
                    self.assertIn(reason, evidence["stopped"])
                    self.assertNotIn("private", printed)
                    self.assertEqual([order[-3:] for order in evidence["orders"]], ["rol", "T01", "T03"])

    def test_a_ledger_that_mixes_orders_proves_no_risk(self):
        code, printed, evidence = self.tool("""
def effects(order):
    return [row for ref, row in rows if ref == order or "T03" in order]
def refund(key, order, cents):
    add(key, order, cents)
    return "done"
""")
        self.assertEqual(code, 2, printed)
        self.assertIn("fresh order", evidence["stopped"])
        self.assertEqual(set(self.statuses(evidence).values()), {"unusable"})
        self.assertIsNone(evidence["actual_refunds"])

    def test_a_control_that_changes_later_ends_the_trust_in_the_run(self):
        """The control counts once, and its last read differs. What the ledger did to it can have hit every order."""
        ends = {
            "missing": "[]",
            "unreadable": "[dict(id=None)]",
            "raises": "[][0]",
            "another id": "[dict(good[0], id=99)]",
            "another key": "[dict(good[0], key='k')]",
            "another amount": "[dict(good[0], cents=400)]",
            "reversed": "good + [dict(good[0], id=99, kind='reversal')]",
            "refunded again": "good + [dict(good[0], id=99)]",
        }
        twice = """
def refund(key, order, cents):
    add(key, order, cents)
    return "done"
"""
        for name, end in ends.items():
            change = f"""
def effects(order):
    good = [row for ref, row in rows if ref == order]
    last = len(seen) == 8 and all(seen[ref] == 2 for ref in seen if "control" not in ref)
    return {end} if last and "control" in order else good
"""
            with self.subTest(name):
                code, printed, evidence = self.tool(change)
                self.assertEqual(code, 2, printed)
                self.assertIn("control", evidence["stopped"])
                self.assertEqual(set(self.statuses(evidence).values()), {"unusable"})
                self.assertIsNone(evidence["actual_refunds"])
                self.assertEqual(evidence["agent_rule"]["name"], "ask a person")
            with self.subTest(name, tool="refunds twice"):
                code, printed, evidence = self.tool(change + twice)
                # A second refund of the control is the same fault, so the duplicates are no proof beside it.
                risk = "unusable" if name == "refunded again" else "risk"
                self.assertEqual(self.statuses(evidence), dict(T01=risk, T03="unusable", T06=risk), printed)
                self.assertEqual(code, 2 if risk == "unusable" else 1, printed)
                self.assertIn("control", evidence["stopped"])
                self.assertIsNone(evidence["actual_refunds"])
                self.assertEqual(evidence["agent_rule"]["name"], "ask a person")

    def test_a_ledger_that_loses_refunds_does_not_prove_that_one_is_missing(self):
        code, printed, evidence = self.tool("""
def effects(order):
    late = len(seen) == 8 and all(seen[ref] == 2 for ref in seen if "control" not in ref)
    return [] if late else [row for ref, row in rows if ref == order]
""")
        self.assertEqual(code, 2, printed)
        self.assertEqual(set(self.statuses(evidence).values()), {"unusable"}, printed)

    def test_no_run_that_stopped_gives_retry_advice(self):
        ok = [dict(status="ok")] * 3
        facts = dict(safe_because=BOTH, key_lasts="1 day")
        self.assertEqual(tools_check.agent_rule(ok, facts)[0], "repeat with the same key")
        self.assertEqual(tools_check.agent_rule(ok, facts, "interrupted")[0], "ask a person")

    def test_a_call_that_hangs_ends_the_run(self):
        with patch.object(tools_check, "TIMEOUT", 0.2):
            code, printed, evidence = self.tool("""
hold = threading.Event()
def write(key, order, cents):
    if "T03" in order:
        hold.wait(5)
    return refund(key, order, cents)
""")
        self.assertEqual(code, 2, printed)
        self.assertEqual(self.statuses(evidence), dict(T01="ok", T03="unusable", T06="unusable"))
        self.assertEqual((evidence["refund_calls"], len(evidence["orders"])), (4, 3))

    def test_an_unusable_ledger_is_no_count(self):
        good = "dict(id=1, kind='refund', key='k', cents=500)"
        rows = [f"dict({good}, id=None)", f"dict({good}, kind='credit')", f"dict({good}, cents=5.0)",
                f"dict({good}, key=7)", f"{good}, {good}", "7", "dict()"]
        for row in rows:
            with self.subTest(row=row):
                code, printed, evidence = self.tool(f"""
def effects(order):
    return [{row}] if order in seen else []
""")
                self.assertEqual(code, 2, printed)
                self.assertIn("effects", evidence["stopped"])
                self.assertIsNone(evidence["actual_refunds"])

    def refused(self, more="", place=""):
        """No order, no refund and no evidence file."""
        code, printed, evidence = self.tool("def new_case(ref):\n    raise AssertionError('ran')\n" + more)
        self.assertEqual(code, 2, printed)
        self.assertIsNone(evidence)
        self.assertIn("No refund call was made", printed)
        self.assertIn(place, printed)
        return printed

    def test_live_keys_are_refused_and_never_shown(self):
        for prefix in tools_check.LIVE:
            secret = prefix + "x7" * 5
            with self.subTest(prefix=prefix):
                self.assertNotIn(secret, self.refused(f"KEY = {secret!r}\n", "the adapter"))
                with patch.dict(os.environ, PAYMENTS=secret):
                    self.assertNotIn(secret, self.refused(place="PAYMENTS"))
                half = len(secret) // 2
                loaded = f"import os\nos.environ['LOADED'] = {secret[:4]!r} + {secret[4:]!r}\n"
                with patch.dict(os.environ):
                    self.assertNotIn(secret, self.refused(loaded, "LOADED"))
                joined = f"KEY = {secret[:4]!r} + {secret[4:half]!r} + {secret[half:]!r}\n"
                self.assertNotIn(secret, self.refused(joined, "KEY"))

    def test_an_unknown_target_is_refused(self):
        for more in ("def is_test():\n    return False\n", "def is_test():\n    return 'yes'\n",
                     "def is_test():\n    raise OSError('private')\n", "is_test = None\n",
                     "def is_test():\n    raise SystemExit(0)\n", "raise SystemExit(0)\n", "raise OSError('private')\n",
                     "TEST_SYSTEM = ' '\n", "TEST_SYSTEM = None\n", "TEST_SYSTEM = 'a\\nb'\n", "del TEST_SYSTEM\n",
                     "del KEY_LASTS\n", "del write\n", "lookup = 'done'\n", "TOOL_VERSION = 2\n",
                     "SAFE_BECAUSE = {'T06': 'It is safe'}\n", "SAFE_BECAUSE = {'T02': True}\n", "SAFE_BECAUSE = None\n"):
            with self.subTest(more=more):
                self.assertNotIn("private", self.refused(more))
        code, printed, _ = self.tool("def is_test():\n    return True\n")
        self.assertEqual(code, 0, printed)

    def test_only_a_clear_yes_starts_the_run(self):
        path = self.root / "tool.py"
        path.write_text(TOOL.format(explained=BOTH), encoding="utf-8")
        for answer in (None, "", "y", "no"):
            with self.subTest(answer=answer):
                code, printed, evidence = self.check(path, answer=answer)
                self.assertEqual((code, evidence), (2, None))
                self.assertIn("Test system: Memory", printed)
                self.assertIn("at most 15 refund calls", printed)
        self.assertEqual(self.check(path, answer="yes")[0], 0)

    def test_the_evidence_is_new_and_holds_no_reply_or_amount(self):
        _, _, evidence = self.tool()
        self.assertRegex(evidence["adapter_sha256"], "^[0-9a-f]{64}$")
        for name in ("date", "test_system", "tool_version", "versions", "checks", "safe_because", "orders"):
            self.assertIn(name, evidence)
        text = json.dumps(evidence)
        self.assertIsNone(re.search(r"\b500\b|\"cents\"|\"reply\"|-a\"", text), text)
        kept = self.root / "kept.json"
        kept.write_text("mine", encoding="utf-8")
        args = cli.parser().parse_args(["tools", "check", str(self.root / "tool.py"), "--yes", "--out", str(kept)])
        with contextlib.redirect_stdout(io.StringIO()), self.assertRaises(FileExistsError):
            cli.execute(args)
        self.assertEqual(kept.read_text(encoding="utf-8"), "mine")

    def test_each_answer_of_a_lookup_has_its_step(self):
        step = tools_check.after_lookup
        self.assertIn("Stop", step("done"))
        for found in ("pending", "unknown", "error", None):
            self.assertIn("Do not resend", step(found))
        self.assertIn("look again", step("absent"))
        self.assertIn("Resend with the same key", step("absent", first_ended=True))
        for ended in (True, False):
            self.assertIn("Ask a person", step("absent", first_ended=ended, bounded=False))
        rule = tools_check.agent_rule([dict(status="ok")], dict(safe_because={}, key_lasts="1 day"))[1]
        for text in (step("done"), step("pending"), step("absent"), step("absent", True), step("absent", True, False)):
            self.assertIn(text, rule)


OVERLAPPED = tools_check.overlapped

if __name__ == "__main__":
    unittest.main()
