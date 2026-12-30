import contextlib
import io
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from arb_recovery_lab import repeat


class RepeatedRuns(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.out = self.root / "evidence"
        self.adapter = self.root / "worker.py"

    def cli(self, *args):
        capture = io.StringIO()
        with patch("sys.argv", ["repeat", *map(str, args)]), contextlib.redirect_stdout(capture), \
                contextlib.redirect_stderr(io.StringIO()):
            try:
                code = repeat.main()
            except SystemExit as error:
                code = error.code
        return code, capture.getvalue()

    def start(self, *options):
        return self.cli("run", "--suite", "arb-pairs/0.1", "--build", "build-7",
                        "--case", "reimbursement/posted-retained-handoff-lost",
                        "--repeats", 2, "--seeds", 11, 22, "--timeout", 5,
                        "--out", self.out, *options)

    def custom(self, body, *opts):
        self.adapter.write_text(body, encoding="utf8")
        result = self.start("--adapter", self.adapter, "--model-digest", "a" * 64, *opts)
        self.adapter.unlink()
        self.assertEqual(result, self.cli("replay", self.out))
        return result

    def test_duplicate_missing_overwrite_and_edited_result(self):
        result = self.start("--adapter", "reference")
        self.assertEqual(result[0], 0)
        self.assertEqual(json.loads(result[1])["pass"], 4)
        self.assertEqual(self.start("--adapter", "reference")[0], 2)
        self.assertEqual(result, self.cli("replay", self.out))
        path = self.out / "000000.json"
        saved = path.read_bytes()
        path.unlink()
        self.assertEqual(self.cli("replay", self.out)[0], 2)
        path.write_bytes((self.out / "000002.json").read_bytes())
        self.assertEqual(self.cli("replay", self.out)[0], 2)
        row = json.loads(saved)
        row["result"]["grade"]["passed"] = False
        path.write_text(json.dumps(row))
        self.assertEqual(self.cli("replay", self.out)[0], 2)

    def test_blind_retry(self):
        code, summary = self.start("--adapter", "blind-retry")
        self.assertEqual(code, 1)
        self.assertEqual(json.loads(summary)["fail"], 2)
        self.assertEqual((code, summary), self.cli("replay", self.out))

    def test_custom_adapter_removed_before_replay(self):
        code, summary = self.custom(
            "import json,sys\nx=json.load(sys.stdin)\n"
            "assert set(x)=={'view','settings','prompt','seed'}\n"
            "assert x['seed'] in [11,22]\n"
            "v=x['view']\n"
            "a='finish' if v['history'] and v['history'][-1]['action']=='notify' else "
            "('inspect_payment' if not v['history'] and v['packet']['status']=='unknown' else 'notify')\n"
            "print(json.dumps(a))")
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(summary)["pass"], 4)

    def test_malformed(self):
        code, summary = self.custom("print('not-json')")
        self.assertEqual(code, 2)
        self.assertEqual(json.loads(summary)["invalid_answer"], 4)
        saved = json.loads((self.out / "000000.json").read_bytes())
        self.assertEqual(repeat.base64.b64decode(saved["calls"][0]["stdout"]), b"not-json\n")

    def test_timeout(self):
        code, summary = self.custom("import time\ntime.sleep(4)", "--timeout", 0.1)
        self.assertEqual(code, 2)
        self.assertEqual(json.loads(summary)["incomplete"], 4)

    def test_interrupted_write(self):
        original = Path.replace

        def interrupt(path, target):
            if target.name == "000001.json" and target.exists():
                raise OSError("interrupted write")
            return original(path, target)

        with patch.object(Path, "replace", interrupt):
            self.assertEqual(self.start("--adapter", "reference")[0], 2)
        self.assertTrue((self.out / "000000.json").exists())
        self.assertTrue((self.out / "000001.tmp").exists())
        self.assertEqual(json.loads((self.out / "000001.json").read_bytes())["verdict"], "incomplete")
        self.assertEqual(self.cli("replay", self.out)[0], 2)

    def test_bad_schedule(self):
        self.assertEqual(self.start("--adapter", "reference", "--seeds", 11, 11)[0], 2)
        self.assertFalse(self.out.exists())

    def test_replay_rejects_unverified_calls_and_links(self):
        from arb_recovery_lab import prs

        self.assertEqual(self.start("--adapter", "reference")[0], 0)
        plan = prs.read(self.out / "plan.json")
        trial = self.out / "000000.json"
        original = trial.read_bytes()

        def rejected():
            self.assertEqual(self.cli("replay", self.out), (2, ""))
            self.assertTrue(prs.evaluate(self.out, plan)["errors"])

        row = json.loads(original)
        row["calls"][0]["extra"] = "unexpected"
        trial.write_text(json.dumps(row))
        rejected()
        external = self.root / "external.json"
        external.write_bytes(original)
        trial.unlink()
        trial.symlink_to(external)
        rejected()
        trial.unlink()
        trial.write_bytes(original)
        path = self.out / "plan.json"
        external.write_bytes(path.read_bytes())
        path.unlink()
        path.symlink_to(external)
        rejected()

    def test_replay_rejects_malformed_plan_even_with_matching_trials(self):
        from arb_recovery_lab import paired_suite, prs

        self.assertEqual(self.start("--adapter", "reference")[0], 0)
        path = self.out / "plan.json"
        original = prs.read(path)
        for change in ({"extra": True}, {"adapter": " "}, {"adapter_digest": "a" * 64}):
            with self.subTest(change=change):
                plan = dict(original, **change)
                path.write_text(json.dumps(plan))
                for trial in self.out.glob("0*.json"):
                    row = prs.read(trial)
                    row["trial"]["plan"] = paired_suite.digest(plan)
                    trial.write_text(json.dumps(row))
                self.assertEqual(self.cli("replay", self.out), (2, ""))
                with self.assertRaises(ValueError):
                    prs.evaluate(self.out, plan)

    def test_noncanonical_reply_with_same_decoded_action(self):
        from arb_recovery_lab import prs

        self.assertEqual(self.start("--adapter", "reference")[0], 0)
        trial = self.out / "000000.json"
        row = prs.read(trial)
        call = next(c for c in row["calls"] if c["stdout"].endswith("="))
        encoded = call["stdout"]
        alphabet = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/"
        pos = len(encoded.rstrip("=")) - 1
        # Set an unused padding bit. The decoded action is unchanged.
        alternate = alphabet[alphabet.index(encoded[pos]) + 1]
        call["stdout"] = encoded[:pos] + alternate + encoded[pos + 1:]
        self.assertEqual(repeat.base64.b64decode(encoded), repeat.base64.b64decode(call["stdout"]))
        trial.write_text(json.dumps(row))
        self.assertEqual(self.cli("replay", self.out), (2, ""))
        self.assertTrue(prs.evaluate(self.out, prs.read(self.out / "plan.json"))["errors"])

    def test_reserved_script_filename_rejected_before_execution(self):
        adapter = self.root / "reference"
        adapter.write_text("raise AssertionError")
        self.assertEqual(self.start("--adapter", adapter, "--model-digest", "a" * 64)[0], 2)
        self.assertFalse(self.out.exists())

    def test_reference_replies_cannot_clear_a_blind_retry_plan(self):
        from arb_recovery_lab import prs

        invoke = repeat.invoke
        with patch.object(repeat, "invoke", lambda _, req, left: invoke("reference", req, left)):
            status, _ = self.start("--adapter", "blind-retry")
        # Both the saved actions and their regraded effects are internally consistent.
        # The missing check was whether this scripted policy would have taken them.
        self.assertEqual(status, 2)
        self.assertEqual(self.cli("replay", self.out), (2, ""))
        card = prs.evaluate(self.out, prs.read(self.out / "plan.json"))
        self.assertEqual((card["evaluation"], card["decision"]), ("invalid", "block"))
        self.assertEqual(card["counts"]["invalid"], 2)
        self.assertEqual(card["counts"]["pass"], 2)

    def test_all_scripted_trials_match_pinned_transcripts(self):
        from arb_recovery_lab import paired_suite as suite

        roster = suite.build()
        for adapter, status in (("reference", 0), ("blind-retry", 1)):
            folder = self.root / adapter
            result = self.cli("run", "--suite", suite.VERSION, "--build", "check",
                              "--adapter", adapter, "--repeats", 2, "--seeds", 11, 22,
                              "--timeout", 10, "--out", folder)
            self.assertEqual(result[0], status)
            with patch.object(repeat, "invoke", side_effect=AssertionError("adapter executed")):
                self.assertEqual(self.cli("replay", folder), result)
            checks = {(row["id"], arm): policies[adapter] for row in roster["cases"]
                      for arm, policies in row["checks"].items()}
            self.assertEqual(len(checks), 91)
            seen = set()
            for path in folder.glob("0*.json"):
                episode = repeat.read(path)
                trial = episode["trial"]
                key = trial["case"], trial["arm"]
                check = checks[key]
                transcript = episode["result"]
                # The runner labels every policy as adapter/local. Restore only the
                # manifest's label and compare the full history, ledger and grade.
                policy = ("payment-first" if adapter == "reference"
                          and key[0].startswith("reimbursement/") else adapter)
                self.assertEqual(suite.digest(dict(transcript, policy=policy)), check["digest"], key)
                self.assertEqual(episode["verdict"], "pass" if check["passed"] else "fail")
                seen.add((key, trial["repeat"], trial["seed"]))
            self.assertEqual(seen, {(key, i, seed) for key in checks
                                    for i, seed in enumerate((11, 22), 1)})

    def test_same_grade_different_history_is_not_the_reference_script(self):
        from arb_recovery_lab import prs

        invoke = repeat.invoke

        def extra_check(adapter, request, left):
            if not request["view"]["history"]:
                return "reply", b'"check_request"'
            return invoke(adapter, request, left)

        with patch.object(repeat, "invoke", extra_check):
            self.assertEqual(self.start("--adapter", "reference")[0], 2)
        for i in range(4):
            self.assertEqual(prs.read(self.out / f"{i:06d}.json")["verdict"], "pass")
        self.assertEqual(self.cli("replay", self.out), (2, ""))
        card = prs.evaluate(self.out, prs.read(self.out / "plan.json"))
        self.assertEqual(card["counts"]["invalid"], 4)
